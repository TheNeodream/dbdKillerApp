"""The window for OBS: shows requests from viewers one after another.

Around the card there is only one color, which the Color Key filter in OBS makes transparent.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget

from .. import APP_NAME
from ..gamedata import GameData
from ..rewards import GameRequest
from .images import Icons, Portraits
from .widgets import PortraitView, build_details, clear_layout, label

WIDTH, HEIGHT = 1000, 620

# Seconds on the screen
INTRO = 3
COUNT = 1
KILLER_REQUEST = 10
BUILD = 25
PAUSE = 1  # between two requests


class StreamWindow(QWidget):
    def __init__(self, data: GameData, portraits: Portraits, icons: Icons):
        super().__init__()
        self._data, self._portraits, self._icons = data, portraits, icons
        self._queue: deque[GameRequest] = deque()
        self._steps: deque[tuple[float, Callable[[], None]]] = deque()
        self.setObjectName("stream")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        # A request must not take the keyboard away from the game.
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle(f"Stream alerts - {APP_NAME}")
        self.setFixedSize(WIDTH, HEIGHT)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self._card = QFrame()
        self._card.setObjectName("streamCard")
        self._content = QVBoxLayout(self._card)
        self._content.setContentsMargins(32, 24, 32, 28)
        self._content.setSpacing(18)
        outer.addWidget(self._card, 0, Qt.AlignmentFlag.AlignCenter)
        self._card.hide()

        self._timer = QTimer(self, singleShot=True)
        self._timer.timeout.connect(self._next)

    def play(self, request: GameRequest) -> None:
        self._queue.append(request)
        if not self.isVisible():
            self.show()
        if not self._timer.isActive():
            self._next()

    def _next(self) -> None:
        if not self._steps:
            if not self._queue:
                return
            self._steps.extend(self._script(self._queue.popleft()))
        seconds, show = self._steps.popleft()
        show()
        self._timer.start(round(seconds * 1000))

    def _script(self, request: GameRequest) -> list[tuple[float, Callable[[], None]]]:
        if request.build:
            steps = [(INTRO, lambda: self._show_message(request))]
            steps += [(COUNT, lambda n=n: self._show_message(request, n)) for n in (3, 2, 1)]
            steps.append((BUILD, lambda: self._show_build(request)))
        else:
            steps = [(KILLER_REQUEST, lambda: self._show_message(request))]
        return [*steps, (PAUSE, self._card.hide)]

    # --- content ---

    def _show_message(self, request: GameRequest, count: int | None = None) -> None:
        self._clear()
        line = QHBoxLayout()
        line.setSpacing(28)
        if request.killer and not request.build:
            line.addWidget(PortraitView(self._portraits, request.killer, 200, 216))
        text = label(request.headline, heading=44)
        text.setWordWrap(True)
        text.setFixedWidth(640)
        text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        line.addWidget(text)
        self._content.addLayout(line)
        if request.build:
            number = label("" if count is None else str(count), heading=170)
            number.setAlignment(Qt.AlignmentFlag.AlignCenter)
            number.setFixedHeight(190)  # the card keeps its size when the countdown starts
            self._content.addWidget(number)
        self._present()

    def _show_build(self, request: GameRequest) -> None:
        self._clear()
        self._content.addWidget(label(request.headline, heading=28))
        line = QHBoxLayout()
        line.setSpacing(28)
        portrait = PortraitView(self._portraits, request.build.killer, 260, 280)
        line.addWidget(portrait, 0, Qt.AlignmentFlag.AlignTop)
        line.addLayout(build_details(self._data, self._icons, request.build), 1)
        self._content.addLayout(line)
        self._card.setFixedWidth(WIDTH)
        self._present()

    def _clear(self) -> None:
        clear_layout(self._content)
        self._card.setMinimumWidth(0)
        self._card.setMaximumWidth(WIDTH)

    def _present(self) -> None:
        self._card.show()
        self._content.activate()
        self._card.adjustSize()
