"""Twitch login and Channel Points redemptions.

Everything here waits for the network, so it has to run outside the UI thread.
The app only asks for permission to read redemptions; it cannot change anything on Twitch.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass
from http.client import HTTPException
from threading import Event
from typing import Any

from websockets.exceptions import ConnectionClosed, WebSocketException
from websockets.sync.client import ClientConnection, connect

SCOPE = "channel:read:redemptions"
REDEMPTION = "channel.channel_points_custom_reward_redemption.add"
TIMEOUT = 10  # seconds for one request
KEEPALIVE = 30  # Twitch sends at least one message in this many seconds
CHECK_LOGIN = 3600  # Twitch requires apps to validate the login every hour
MAX_RETRY = 60


class TwitchError(Exception):
    """A problem the user has to solve; trying again would not help."""


class LoginExpired(TwitchError):
    pass


@dataclass(frozen=True)
class Servers:
    auth: str = "https://id.twitch.tv/oauth2"
    api: str = "https://api.twitch.tv/helix"
    events: str = "wss://eventsub.wss.twitch.tv/ws"


@dataclass(frozen=True)
class Login:
    access_token: str
    refresh_token: str

    def to_json(self) -> dict[str, str]:
        return asdict(self)

    @classmethod
    def from_json(cls, raw: Any) -> Login:
        return cls(str(raw["access_token"]), str(raw["refresh_token"]))


@dataclass(frozen=True)
class Reward:
    id: str
    title: str
    asks_text: bool = True  # the viewer has to type something

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, raw: Any) -> Reward:
        return cls(str(raw["id"]), str(raw["title"]), bool(raw["asks_text"]))


@dataclass(frozen=True)
class TwitchSettings:
    client_id: str = ""
    killer_reward: Reward | None = None
    random_reward: Reward | None = None

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, raw: Any) -> TwitchSettings:
        killer, random = raw["killer_reward"], raw["random_reward"]
        return cls(
            client_id=str(raw["client_id"]),
            killer_reward=Reward.from_json(killer) if killer else None,
            random_reward=Reward.from_json(random) if random else None,
        )


@dataclass(frozen=True)
class Redemption:
    user: str
    reward_id: str
    text: str


@dataclass(frozen=True)
class Callbacks:
    """Called from the thread that runs `Twitch.run`."""

    code: Callable[[str, str], None]  # the code to confirm and the page to do it on
    login: Callable[[Login], None]  # new tokens; the old ones no longer work
    connecting: Callable[[], None]
    connected: Callable[[str], None]  # channel name
    lost: Callable[[], None]  # the connection failed, it will be tried again
    rewards: Callable[[list[Reward]], None]
    redeemed: Callable[[Redemption], None]


class Twitch:
    def __init__(
        self, client_id: str, login: Login | None, on: Callbacks, servers: Servers = Servers()
    ):
        self.stopped = Event()
        self.reload_rewards = Event()
        self._client_id, self._login = client_id, login
        self._on, self._servers = on, servers
        self._retry = 1
        self._seen: deque[str] = deque(maxlen=100)  # Twitch may send a message twice

    def run(self) -> None:
        """Log in if needed and report redemptions until stopped. Raises TwitchError."""
        while not self.stopped.is_set():
            try:
                if self._login is None:
                    self._log_in()
                else:
                    self._on.connecting()
                    self._listen()
            except (OSError, HTTPException, WebSocketException):
                if not self.stopped.is_set():
                    self._on.lost()
                    self.stopped.wait(self._retry)
                    self._retry = min(self._retry * 2, MAX_RETRY)

    # --- login ---

    def _log_in(self) -> None:
        """The user confirms a code in the browser, so the app never sees the password."""
        client = {"client_id": self._client_id, "scopes": SCOPE}
        status, code = self._auth("device", client)
        if status != 200:
            raise TwitchError("Twitch did not accept this Client ID. Check that it is complete.")
        self._on.code(code["user_code"], code["verification_uri"])
        form = client | {
            "device_code": code["device_code"],
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
        }
        expires = time.monotonic() + code["expires_in"]
        while time.monotonic() < expires:
            if self.stopped.wait(code["interval"]):
                return
            try:
                status, answer = self._auth("token", form)
            except (OSError, HTTPException):
                continue  # a short outage must not cancel the code
            if status == 200:
                self._keep_login(answer)
                return
            message = answer.get("message", "")
            if message not in ("authorization_pending", "slow_down"):
                raise TwitchError(
                    f"Twitch refused the login ({message or status}). "
                    "The Client Type of your Twitch application has to be Public."
                )
        raise TwitchError("The login code expired. Connect again to get a new one.")

    def _refresh_login(self) -> None:
        form = {
            "client_id": self._client_id,
            "grant_type": "refresh_token",
            "refresh_token": self._login.refresh_token,
        }
        status, answer = self._auth("token", form)
        if status != 200:
            raise LoginExpired("The Twitch login has expired. Connect again.")
        self._keep_login(answer)

    def _keep_login(self, answer: dict) -> None:
        self._login = Login(answer["access_token"], answer["refresh_token"])
        self._on.login(self._login)

    def _validate(self) -> tuple[str, str]:
        """The id and name of the logged in channel."""
        url = f"{self._servers.auth}/validate"
        status, answer = self._with_login(url, scheme="OAuth")
        if status != 200:
            raise LoginExpired("The Twitch login no longer works. Connect again.")
        return answer["user_id"], answer["login"]

    # --- redemptions ---

    def _listen(self) -> None:
        channel, name = self._validate()
        self._load_rewards(channel)
        socket = self._open(f"{self._servers.events}?keepalive_timeout_seconds={KEEPALIVE}")
        try:
            self._subscribe(channel, self._welcome(socket))
            self._retry = 1
            self._on.connected(name)
            checked = heard = time.monotonic()
            while not self.stopped.is_set():
                if self.reload_rewards.is_set():
                    self._load_rewards(channel)
                if time.monotonic() - checked > CHECK_LOGIN:
                    checked = time.monotonic()
                    self._check_login()
                try:
                    message = socket.recv(timeout=0.25)
                except TimeoutError:
                    if time.monotonic() - heard > KEEPALIVE + 10:
                        raise ConnectionError("Twitch went silent") from None
                    continue
                heard = time.monotonic()
                if new_url := self._handle(message):
                    socket = self._move(socket, new_url)
        finally:
            socket.close()

    def _load_rewards(self, channel: str) -> None:
        self.reload_rewards.clear()
        query = urllib.parse.urlencode({"broadcaster_id": channel})
        status, answer = self._with_login(
            f"{self._servers.api}/channel_points/custom_rewards?{query}"
        )
        self._expect(status, answer, 200)
        rewards = [Reward(r["id"], r["title"], r["is_user_input_required"]) for r in answer["data"]]
        self._on.rewards(sorted(rewards, key=lambda r: r.title.casefold()))

    def _subscribe(self, channel: str, session: str) -> None:
        subscription = {
            "type": REDEMPTION,
            "version": "1",
            "condition": {"broadcaster_user_id": channel},
            "transport": {"method": "websocket", "session_id": session},
        }
        url = f"{self._servers.api}/eventsub/subscriptions"
        self._expect(*self._with_login(url, subscription), 202)

    def _check_login(self) -> None:
        try:
            self._validate()
        except (OSError, HTTPException):
            pass  # the redemptions still work; it is checked again in an hour

    def _handle(self, message: str | bytes) -> str | None:
        """Process one message. Returns the new address when Twitch asks to move."""
        message = json.loads(message)
        meta, payload = message["metadata"], message["payload"]
        if meta["message_id"] in self._seen:
            return None
        self._seen.append(meta["message_id"])
        kind = meta["message_type"]
        if kind == "session_reconnect":
            return payload["session"]["reconnect_url"]
        if kind == "revocation":
            raise LoginExpired("Twitch ended the app's access to your channel. Connect again.")
        if kind == "notification" and meta["subscription_type"] == REDEMPTION:
            event = payload["event"]
            self._on.redeemed(
                Redemption(event["user_name"], event["reward"]["id"], event["user_input"])
            )
        return None

    def _move(self, old: ClientConnection, url: str) -> ClientConnection:
        """Twitch replaces a server: the old connection works until the new one is ready."""
        new = self._open(url)
        try:
            self._welcome(new)
            for message in _waiting(old):
                self._handle(message)
        except BaseException:
            new.close()
            raise
        old.close()
        return new

    @staticmethod
    def _open(url: str) -> ClientConnection:
        # Twitch closes connections that send anything, pings included.
        return connect(url, open_timeout=TIMEOUT, close_timeout=1, ping_interval=None)

    @staticmethod
    def _welcome(socket: ClientConnection) -> str:
        message = json.loads(socket.recv(timeout=TIMEOUT))
        if message["metadata"]["message_type"] != "session_welcome":
            raise ConnectionError("Twitch did not send a welcome message")
        return message["payload"]["session"]["id"]

    # --- requests ---

    def _auth(self, path: str, form: dict[str, str]) -> tuple[int, dict]:
        return _request(f"{self._servers.auth}/{path}", urllib.parse.urlencode(form).encode())

    def _with_login(
        self, url: str, body: dict | None = None, scheme: str = "Bearer"
    ) -> tuple[int, dict]:
        """A request as the user; an expired login is renewed once."""
        data = None if body is None else json.dumps(body).encode()
        for last_try in (False, True):
            headers = {
                "Authorization": f"{scheme} {self._login.access_token}",
                "Client-Id": self._client_id,
                "Content-Type": "application/json",
            }
            status, answer = _request(url, data, headers)
            if status != 401 or last_try:
                break
            self._refresh_login()
        return status, answer

    @staticmethod
    def _expect(status: int, answer: dict, expected: int) -> None:
        if status == 401:
            raise LoginExpired("The Twitch login no longer works. Connect again.")
        if status == 403:
            raise TwitchError(
                "Twitch does not allow this. Channel Points need an Affiliate or Partner channel."
            )
        if status != expected:
            raise TwitchError(f"Twitch refused the request: {answer.get('message') or status}")


def _waiting(socket: ClientConnection) -> Iterator[str | bytes]:
    """Messages that have already arrived."""
    try:
        while True:
            yield socket.recv(timeout=0)
    except (TimeoutError, ConnectionClosed):
        return


def _request(url: str, data: bytes | None = None, headers: dict | None = None) -> tuple[int, dict]:
    """GET, or POST when there is data. Raises OSError when it is worth trying again."""
    request = urllib.request.Request(url, data, headers or {})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            status, body = response.status, response.read()
    except urllib.error.HTTPError as error:
        status, body = error.code, error.read()
    if status == 429 or status >= 500:
        raise ConnectionError(f"Twitch is not available ({status})")
    try:
        answer = json.loads(body)
    except ValueError:
        answer = {}
    if status < 300 and not answer:
        raise ConnectionError("Twitch sent an unreadable answer")
    return status, answer if isinstance(answer, dict) else {}
