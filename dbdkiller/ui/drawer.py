"""The stat tracker that rolls down from the arrow in the top left corner."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QEvent, QPropertyAnimation, QRect, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..gamedata import GameData
from ..stats import MAX_KILLS, Match, summarize
from ..storage import UserData
from .widgets import ComboBox, StatsTable, button, clear_layout, draw_arrow, label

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
    WIDTH = 460

    submitted = Signal(int, object)  # kills, killer id or None
    delete_requested = Signal(str)
    delete_all_requested = Signal()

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

        box.addWidget(label("Kills in your last game", heading=22))
        numbers = QHBoxLayout()
        numbers.setSpacing(8)
        self._kills = QButtonGroup(self)
        for kills in range(MAX_KILLS + 1):
            choice = QPushButton(str(kills))
            choice.setCheckable(True)
            choice.setProperty("mark", "kills")
            choice.setAccessibleName(f"{kills} kills")
            choice.setCursor(Qt.CursorShape.PointingHandCursor)
            choice.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            self._kills.addButton(choice, kills)
            numbers.addWidget(choice, 1)
        self._kills.idClicked.connect(lambda: self._save.setEnabled(True))
        box.addLayout(numbers)

        line = QHBoxLayout()
        line.setSpacing(8)
        self._killer = ComboBox()
        self._killer.setMaxVisibleItems(14)
        self._killer.setAccessibleName("Killer (optional)")
        self._killer.addItem("Killer (optional)", None)
        for killer in sorted(data.killers, key=lambda k: k.name):
            self._killer.addItem(killer.name, killer.id)
        line.addWidget(self._killer, 1)
        self._save = button("Save game", self._submit, "green")
        self._save.setEnabled(False)
        line.addWidget(self._save)
        box.addLayout(line)

        box.addSpacing(8)
        box.addWidget(label("Your kills", heading=22))
        self._table = StatsTable()
        box.addWidget(self._table)

        box.addSpacing(8)
        self._recent_title = label("Recent games", heading=22)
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
        self._table.show_summaries(summarize(user.matches))

    def refresh(self, user: UserData) -> None:
        self.refresh_stats(user)
        clear_layout(self._recent)
        recent = sorted(user.matches, key=lambda m: m.time, reverse=True)[:RECENT_GAMES]
        self._recent_title.setVisible(bool(recent))
        self._delete_all.setVisible(bool(recent))
        for match in recent:
            self._recent.addLayout(self._recent_row(match))

    def clear_form(self) -> None:
        self._kills.setExclusive(False)
        for choice in self._kills.buttons():
            choice.setChecked(False)
        self._kills.setExclusive(True)
        self._killer.setCurrentIndex(0)
        self._save.setEnabled(False)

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

    def _submit(self) -> None:
        self.submitted.emit(self._kills.checkedId(), self._killer.currentData())

    def _recent_row(self, match: Match) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        kills = label("1 kill" if match.kills == 1 else f"{match.kills} kills")
        kills.setFixedWidth(56)
        row.addWidget(kills)
        killer = self._data.killer(match.killer_id)
        row.addWidget(label(killer.name if killer else "", "muted"), 1)
        row.addWidget(label(f"{match.time.astimezone():%d.%m.%Y %H:%M}", "muted"))

        def on_delete():
            if remove.text() == "Sure?":
                self.delete_requested.emit(match.id)
            else:
                remove.setText("Sure?")

        remove = button("Delete", on_delete, "quiet")
        remove.setStyleSheet("padding: 4px 8px;")
        remove.setFixedWidth(64)
        row.addWidget(remove)
        return row
