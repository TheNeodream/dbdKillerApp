"""Twitch settings: login, which rewards to react to and the latest requests."""

from __future__ import annotations

from collections import deque
from urllib.parse import urlsplit

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from ..rewards import GameRequest
from ..storage import UserData
from ..twitch import Reward
from .pages import MARGIN, Page
from .twitch_link import CONNECTED, OFF, WAITING, TwitchLink
from .widgets import ComboBox, button, clear_layout, label, scrollable

CONSOLE_URL = "https://dev.twitch.tv/console/apps"
KEPT_REQUESTS = 20


class TwitchPage(Page):
    connect_requested = Signal(str)  # Client ID
    reward_chosen = Signal(str, object)  # field of TwitchSettings, Reward or None
    window_requested = Signal()
    test_requested = Signal(bool)  # True = random game
    replay_requested = Signal(object)  # GameRequest

    def __init__(self, user: UserData, link: TwitchLink):
        super().__init__()
        self._user, self._link = user, link
        self._requests: deque[GameRequest] = deque(maxlen=KEPT_REQUESTS)
        body = QWidget()
        columns = QHBoxLayout(body)
        columns.setContentsMargins(0, 0, 12, MARGIN)
        columns.setSpacing(16)
        left, right = QVBoxLayout(), QVBoxLayout()
        left.setSpacing(16)
        left.addWidget(self._build_connection())
        left.addWidget(self._build_rewards())
        left.addWidget(self._build_window())
        left.addStretch()
        right.addWidget(self._build_requests())
        right.addStretch()
        columns.addLayout(left, 1)
        columns.addLayout(right, 1)
        self.box.addWidget(scrollable(body))

        link.changed.connect(self._show_state)
        link.rewards_loaded.connect(self.show_rewards)
        self._show_state()
        self.show_rewards()
        self._show_requests()

    def add_request(self, request: GameRequest) -> None:
        self._requests.appendleft(request)
        self._show_requests()

    # --- connection ---

    def _build_connection(self) -> QFrame:
        panel, box = _panel("Connection")
        self._status = label()
        self._status.setWordWrap(True)
        box.addWidget(self._status)

        self._setup = QWidget()
        setup = QVBoxLayout(self._setup)
        setup.setContentsMargins(0, 0, 0, 0)
        setup.setSpacing(8)
        help_text = label(
            "Create an application on dev.twitch.tv with the Client Type Public and the "
            "redirect URL http://localhost:3000, then copy its Client ID here.",
            "muted",
        )
        help_text.setWordWrap(True)
        setup.addWidget(help_text)
        self._client_id = QLineEdit(self._user.twitch.client_id)
        self._client_id.setPlaceholderText("Client ID")
        self._client_id.setAccessibleName("Client ID")
        self._client_id.textChanged.connect(self._show_state)
        setup.addWidget(self._client_id)
        box.addWidget(self._setup)

        self._code = label(heading=40)
        self._code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.addWidget(self._code)

        self._connect = button(
            "Connect Twitch",
            lambda: self.connect_requested.emit(self._client_id.text().strip()),
            "green",
        )
        self._console = button("Open dev.twitch.tv", lambda: _open_twitch(CONSOLE_URL))
        self._confirm = button(
            "Confirm in browser", lambda: _open_twitch(self._link.code_url), "green"
        )
        self._disconnect = button("Disconnect", self._link.log_out)
        box.addLayout(_line(self._connect, self._console, self._confirm, self._disconnect))
        return panel

    def _show_state(self) -> None:
        link = self._link
        self._status.setText(link.message)
        name = "error" if link.failed else "good" if link.state == CONNECTED else ""
        if self._status.objectName() != name:
            self._status.setObjectName(name)
            self._status.style().polish(self._status)
        off, waiting = link.state == OFF, link.state == WAITING
        for widget in (self._setup, self._connect, self._console):
            widget.setVisible(off)
        self._connect.setEnabled(bool(self._client_id.text().strip()))
        self._code.setText(link.code)
        self._code.setVisible(waiting)
        self._confirm.setVisible(waiting)
        self._disconnect.setText("Cancel" if waiting else "Disconnect")
        self._disconnect.setVisible(not off)
        self._reload.setEnabled(link.state == CONNECTED)

    # --- rewards ---

    def _build_rewards(self) -> QFrame:
        panel, box = _panel("Rewards")
        self._choices: dict[str, ComboBox] = {}
        for field, title in (
            ("killer_reward", "Viewer chooses the killer"),
            ("random_reward", "RANDOM game"),
        ):
            choice = ComboBox()
            choice.setAccessibleName(title)
            choice.activated.connect(
                lambda _, f=field, c=choice: self.reward_chosen.emit(f, c.currentData())
            )
            self._choices[field] = choice
            box.addWidget(label(title, "muted"))
            box.addWidget(choice)
        self._warning = label(
            "This reward does not ask the viewer for a text, so nobody can type a killer. Turn on "
            '"Require Viewer to Enter Text" for it on Twitch.',
            "error",
        )
        self._warning.setWordWrap(True)
        box.addWidget(self._warning)
        self._reload = button("Reload rewards", self._link.reload_rewards)
        box.addLayout(_line(self._reload))
        return panel

    def show_rewards(self) -> None:
        rewards = {r.id: r for r in self._link.rewards or []}
        for field, choice in self._choices.items():
            chosen: Reward | None = getattr(self._user.twitch, field)
            choice.clear()
            choice.addItem("Not used", None)
            for reward in rewards.values():
                choice.addItem(reward.title, reward)
            if chosen and chosen.id not in rewards:
                missing = "" if self._link.rewards is None else " (not found on Twitch)"
                choice.addItem(chosen.title + missing, chosen)
            ids = [r.id if (r := choice.itemData(i)) else None for i in range(choice.count())]
            choice.setCurrentIndex(ids.index(chosen.id if chosen else None))
        killer = self._user.twitch.killer_reward
        killer = killer and rewards.get(killer.id, killer)  # it may have been changed on Twitch
        self._warning.setVisible(bool(killer and not killer.asks_text))

    # --- stream window and requests ---

    def _build_window(self) -> QFrame:
        panel, box = _panel("Stream window")
        text = label(
            "Add this window to OBS as Window Capture and give it the Color Key filter (green). "
            "It can be behind other windows, but do not minimize it.",
            "muted",
        )
        text.setWordWrap(True)
        box.addWidget(text)
        box.addLayout(_line(button("Open stream window", self.window_requested.emit)))
        box.addLayout(
            _line(
                button("Test killer request", lambda: self.test_requested.emit(False)),
                button("Test RANDOM", lambda: self.test_requested.emit(True)),
            )
        )
        return panel

    def _build_requests(self) -> QFrame:
        panel, box = _panel("Latest requests")
        self._list = QVBoxLayout()
        self._list.setSpacing(8)
        box.addLayout(self._list)
        return panel

    def _show_requests(self) -> None:
        clear_layout(self._list)
        if not self._requests:
            self._list.addWidget(label("No requests since the app was started.", "muted"))
        for request in self._requests:
            row = QHBoxLayout()
            texts = QVBoxLayout()
            texts.setSpacing(2)
            lines = [label(request.headline)]
            if build := request.build:
                lines.append(label(build.killer.name, heading=20))
                lines.append(label(", ".join(p.name for p in build.perks), "muted"))
                lines.append(label(", ".join(a.name for a in build.addons), "muted"))
            elif request.killer and request.killer.id in self._user.not_owned:
                lines.append(label("You don't own this killer.", "error"))
            for line in lines:
                line.setWordWrap(True)
                texts.addWidget(line)
            row.addLayout(texts, 1)
            again = button("Show again", lambda r=request: self.replay_requested.emit(r))
            row.addWidget(again, 0, Qt.AlignmentFlag.AlignTop)
            self._list.addLayout(row)


def _panel(title: str) -> tuple[QFrame, QVBoxLayout]:
    panel = QFrame()
    panel.setObjectName("panel")
    box = QVBoxLayout(panel)
    box.setContentsMargins(18, 14, 18, 18)
    box.setSpacing(10)
    box.addWidget(label(title, heading=24))
    return panel, box


def _line(*widgets: QWidget) -> QHBoxLayout:
    line = QHBoxLayout()
    line.setSpacing(12)
    for widget in widgets:
        line.addWidget(widget)
    line.addStretch()
    return line


def _open_twitch(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme == "https" and (parts.hostname or "").endswith(".twitch.tv"):
        QDesktopServices.openUrl(QUrl(url))
