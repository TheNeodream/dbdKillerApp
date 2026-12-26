"""The stat tracker that rolls down from the arrow in the top left corner."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QEvent, QPropertyAnimation, QRect, Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ..gamedata import GameData
from ..stats import summarize
from ..storage import UserData
from .games import KillForm, match_row, reset_recent_button
from .widgets import StatsTable, button, clear_layout, draw_arrow, label

RECENT_GAMES = 5


class ArrowButton(QPushButton):
    """Always visible; the arrow points down when closed and up when open."""

    def __init__(self):
        super().__init__("Stats")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setToolTip("Stat tracker")
        self.setStyleSheet("text-align: left; padding-left: 38px;")
        self.setFixedWidth(100)

    def paintEvent(self, event):
        super().paintEvent(event)
        draw_arrow(self, 22, up=self.isChecked())


class StatsDrawer(QWidget):
    WIDTH = 600

    delete_requested = Signal(str)
    delete_all_requested = Signal()
    reset_recent_requested = Signal()
    window_requested = Signal()

    def __init__(self, data: GameData, parent: QWidget):
        super().__init__(parent)
        self._data = data
        self._open = False
        self._panel = QFrame(self)
        self._panel.setObjectName("drawer")
        self._panel.installEventFilter(self)
        box = QVBoxLayout(self._panel)
        box.setContentsMargins(20, 16, 20, 18)
        box.setSpacing(10)

        line = QHBoxLayout()
        line.addWidget(label("Kills in your last game", heading=22), 1)
        line.addWidget(button("Open statistics window", self.window_requested.emit))
        box.addLayout(line)
        self.form = KillForm(data)
        box.addWidget(self.form)

        box.addSpacing(8)
        line = QHBoxLayout()
        line.addWidget(label("Your kills", heading=22), 1)
        line.addWidget(reset_recent_button(self.reset_recent_requested.emit))
        box.addLayout(line)
        self._table = StatsTable()
        box.addWidget(self._table)

        box.addSpacing(8)
        self._recent_title = label("Latest games", heading=22)
        box.addWidget(self._recent_title)
        self._recent = QVBoxLayout()
        self._recent.setSpacing(0)
        box.addLayout(self._recent)
        self._delete_all = button("Delete all statistics", self.delete_all_requested.emit)
        box.addWidget(self._delete_all)

        self._roll = QPropertyAnimation(self, b"geometry", self)
        self._roll.setDuration(180)
        self._roll.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._roll.finished.connect(lambda: self.setVisible(self._open))
        self.hide()

    def refresh_stats(self, user: UserData) -> None:
        self._table.show_summaries(summarize(user.matches, recent_reset=user.recent_reset))

    def refresh(self, user: UserData) -> None:
        self.refresh_stats(user)
        clear_layout(self._recent)
        recent = sorted(user.matches, key=lambda m: m.time, reverse=True)[:RECENT_GAMES]
        self._recent_title.setVisible(bool(recent))
        self._delete_all.setVisible(bool(recent))
        for match in recent:
            self._recent.addLayout(match_row(self._data, match, self.delete_requested.emit))

    def set_open(self, open_: bool) -> None:
        self._open = open_
        self._roll.stop()
        self._roll.setStartValue(self.geometry() if self.isVisible() else self._area(not open_))
        self._roll.setEndValue(self._area(open_))
        self.show()
        self.raise_()
        self._roll.start()

    def eventFilter(self, watched, event):
        # Qt shows newly added rows, and counts their height, only a moment after they
        # are added. It then requests a new layout, which is the time to resize.
        if event.type() == QEvent.Type.LayoutRequest and self._open:
            if self._roll.state() == QPropertyAnimation.State.Running:
                self._roll.setEndValue(self._area(open_=True))
            else:
                self.setGeometry(self._area(open_=True))
        return False

    def resizeEvent(self, event):
        # The panel hangs from the bottom edge, so it slides out from under the top bar.
        height = self._panel_height()
        self._panel.setGeometry(0, self.height() - height, self.WIDTH, height)

    def _panel_height(self) -> int:
        self._panel.ensurePolished()
        self._panel.layout().activate()
        return self._panel.layout().totalSizeHint().height()

    def _area(self, open_: bool) -> QRect:
        return QRect(self.x(), self.y(), self.WIDTH, self._panel_height() if open_ else 0)
