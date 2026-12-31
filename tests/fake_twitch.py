"""A small Twitch on this computer: login, rewards and redemptions."""

import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import count
from threading import Thread
from urllib.parse import parse_qsl

from websockets.exceptions import ConnectionClosed
from websockets.sync.server import serve

from dbdkiller.twitch import REDEMPTION, Servers

REWARDS = [
    {"id": "r1", "title": "Pick my killer", "is_user_input_required": True},
    {"id": "r2", "title": "RANDOM", "is_user_input_required": False},
]


class FakeTwitch:
    def __init__(self):
        self.confirmed = True  # the user has confirmed the code in the browser
        self.affiliate = True
        self.access, self.refresh = "access0", "refresh0"  # the only tokens that work
        self.sockets, self.subscribed, self.calls = [], [], []
        self._numbers = count(1)
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.answer({})

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"])).decode()
                is_json = body.startswith("{")
                self.answer(json.loads(body) if is_json else dict(parse_qsl(body)))

            def answer(self, body):
                path = self.path.split("?")[0]
                fake.calls.append(path)
                status, answer = fake.respond(path, body, self.headers.get("Authorization", ""))
                content = json.dumps(answer).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)

            def log_message(self, *args):
                pass

        self._http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._events = serve(self._greet, "127.0.0.1", 0)
        for server in (self._http, self._events):
            Thread(target=server.serve_forever, daemon=True).start()
        http = f"http://127.0.0.1:{self._http.server_port}"
        self.events_url = f"ws://127.0.0.1:{self._events.socket.getsockname()[1]}"
        self.servers = Servers(http, http, self.events_url)

    def close(self):
        self.drop()
        self._http.shutdown()
        self._http.server_close()
        self._events.shutdown()

    def respond(self, path, body, authorization):
        if path == "/device":
            if body["client_id"] != "client":
                return 400, {"status": 400, "message": "invalid client"}
            return 200, {
                "device_code": "device", "user_code": "ABCD", "expires_in": 60, "interval": 0.05,
                "verification_uri": "https://www.twitch.tv/activate?device-code=ABCD",
            }
        if path == "/token":
            if body["grant_type"] == "refresh_token":
                if body["refresh_token"] != self.refresh:
                    return 400, {"status": 400, "message": "Invalid refresh token"}
            elif not self.confirmed:
                return 400, {"status": 400, "message": "authorization_pending"}
            number = next(self._numbers)
            self.access, self.refresh = f"access{number}", f"refresh{number}"
            return 200, {"access_token": self.access, "refresh_token": self.refresh}
        if authorization.split()[-1] != self.access:
            return 401, {"status": 401, "message": "invalid access token"}
        if path == "/validate":
            return 200, {"user_id": "42", "login": "streamer"}
        if path == "/channel_points/custom_rewards":
            return (200, {"data": REWARDS}) if self.affiliate else (403, {"status": 403})
        if path == "/eventsub/subscriptions":
            assert body["type"] == REDEMPTION
            assert body["condition"] == {"broadcaster_user_id": "42"}
            self.subscribed.append(body["transport"]["session_id"])
            return 202, {"data": [{"status": "enabled"}]}
        return 404, {}

    # --- events ---

    def _greet(self, socket):
        self.sockets.append(socket)
        session = {"id": f"session{len(self.sockets)}"}
        self.send("session_welcome", {"session": session}, socket)
        try:
            for message in socket:
                raise AssertionError(f"Twitch closes connections that send: {message}")
        except ConnectionClosed:
            pass

    def send(self, kind, payload, socket=None, message_id=None):
        meta = {
            "message_id": message_id or f"m{next(self._numbers)}",
            "message_type": kind,
            "subscription_type": REDEMPTION,
        }
        (socket or self.sockets[-1]).send(json.dumps({"metadata": meta, "payload": payload}))

    def redeem(self, reward, text="", user="Viewer", **kwargs):
        event = {"user_name": user, "user_input": text, "reward": {"id": reward}}
        self.send("notification", {"event": event}, **kwargs)

    def drop(self):
        for socket in self.sockets:
            socket.close()


def wait_for(condition, wait=time.sleep, seconds=8):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "it did not happen in time"
        wait(0.02)
