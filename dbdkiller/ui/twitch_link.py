"""Runs the Twitch connection in its own thread and reports to the UI thread."""

from __future__ import annotations

from collections.abc import Callable
from threading import Event, Thread

from PySide6.QtCore import QObject, Signal

from ..storage import UserData
from ..twitch import Callbacks, Login, LoginExpired, Reward, Servers, Twitch, TwitchError

OFF, WAITING, CONNECTING, CONNECTED = "off", "waiting", "connecting", "connected"


class TwitchLink(QObject):
    changed = Signal()  # state, message or code
    rewards_loaded = Signal()
    redeemed = Signal(object)  # Redemption
    _from_thread = Signal(object, object)

    def __init__(self, user: UserData, servers: Servers = Servers()):
        super().__init__()
        self._user, self._servers = user, servers
        self._twitch: Twitch | None = None
        self._thread: Thread | None = None
        self._forget = Event()  # set when the login must not be saved any more
        self.state, self.message, self.failed = OFF, "Not connected", False
        self.code = self.code_url = ""
        self.rewards: list[Reward] | None = None  # None = not loaded yet
        self._from_thread.connect(self._run_here)

    def start(self) -> None:
        """Connect with the saved login, or start a new one."""
        self.stop()
        self._forget = Event()
        # The callbacks run in the thread. They only pass the work on to the UI thread, where
        # it is dropped if this connection has been stopped in the meantime.
        twitch = Twitch(
            self._user.twitch.client_id,
            self._user.twitch_login,
            Callbacks(
                code=lambda code, url: later(self._show_code, code, url),
                login=self._login_saver(self._forget),
                connecting=lambda: later(self._set, CONNECTING, "Connecting…"),
                connected=lambda name: later(self._set, CONNECTED, f"Connected as {name}"),
                lost=lambda: later(self._set, CONNECTING, "Connection lost, trying again…"),
                rewards=lambda rewards: later(self._set_rewards, rewards),
                redeemed=lambda redemption: later(self.redeemed.emit, redemption),
            ),
            self._servers,
        )

        def later(action: Callable, *args) -> None:
            self._from_thread.emit(twitch, lambda: action(*args))

        def run() -> None:
            try:
                twitch.run()
            except LoginExpired as error:
                later(self._login_expired, str(error))
            except TwitchError as error:
                later(self._fail, str(error))
            except Exception as error:  # otherwise the app would look connected forever
                later(self._fail, f"Unexpected problem: {error!r}")

        self._twitch = twitch
        self._thread = Thread(target=run, name="twitch", daemon=True)
        self._set(CONNECTING, "Connecting…")
        self._thread.start()

    def stop(self) -> None:
        """Stop listening but stay logged in."""
        if self._twitch:
            self._twitch.stopped.set()
            self._thread.join(timeout=2)  # new tokens may just be being saved
            self._twitch = self._thread = None
        self._set(OFF, "Not connected")

    def log_out(self) -> None:
        self._forget.set()
        self.stop()
        self._user.save_twitch_login(None)
        self.rewards = None
        self.rewards_loaded.emit()

    def reload_rewards(self) -> None:
        if self._twitch:
            self._twitch.reload_rewards.set()

    # --- from the thread ---

    def _login_saver(self, forget: Event) -> Callable[[Login], None]:
        def save(login: Login) -> None:
            if not forget.is_set():
                try:
                    self._user.save_twitch_login(login)
                except OSError:
                    pass  # it works until the app is closed, then the user logs in again

        return save

    def _run_here(self, twitch: Twitch, action: Callable[[], None]) -> None:
        if twitch is self._twitch:
            action()

    def _show_code(self, code: str, url: str) -> None:
        self.code, self.code_url = code, url
        self._set(WAITING, "Confirm this code on Twitch")

    def _set_rewards(self, rewards: list[Reward]) -> None:
        self.rewards = rewards
        self.rewards_loaded.emit()

    def _login_expired(self, message: str) -> None:
        self.log_out()
        self._fail(message)

    def _fail(self, message: str) -> None:
        self.stop()
        self._set(OFF, message, failed=True)

    def _set(self, state: str, message: str, failed: bool = False) -> None:
        self.state, self.message, self.failed = state, message, failed
        self.changed.emit()
