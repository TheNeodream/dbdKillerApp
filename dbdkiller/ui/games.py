"""Recording and listing games, shared by the drawer and the statistics window."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ..gamedata import GameData
from ..stats import MAX_KILLS, Match
from .widgets import ComboBox, button, label


class KillForm(QWidget):
    """Kill buttons 0 to 4, an optional killer and Save game."""

    submitted = Signal(int, object)  # kills, killer id or None

    def __init__(self, data: GameData):
        super().__init__()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(10)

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
        self.killer = ComboBox()
        self.killer.setMaxVisibleItems(14)
        self.killer.setAccessibleName("Killer (optional)")
        self.killer.addItem("Killer (optional)", None)
        for killer in sorted(data.killers, key=lambda k: k.name):
            self.killer.addItem(killer.name, killer.id)
        line.addWidget(self.killer, 1)
        self._save = button("Save game", self._submit, "green")
        self._save.setEnabled(False)
        line.addWidget(self._save)
        box.addLayout(line)

    def clear(self) -> None:
        self._kills.setExclusive(False)
        for choice in self._kills.buttons():
            choice.setChecked(False)
        self._kills.setExclusive(True)
        self.killer.setCurrentIndex(0)
        self._save.setEnabled(False)

    def _submit(self) -> None:
        self.submitted.emit(self._kills.checkedId(), self.killer.currentData())


def reset_recent_button(on_click: Callable[[], None]) -> QPushButton:
    widget = button("Reset Recent", on_click, "quiet")
    widget.setStyleSheet("padding: 4px 8px;")
    widget.setToolTip(
        "Recent shows the last 24 hours.\nAfter a reset it only counts games saved since then."
    )
    return widget


def match_row(data: GameData, match: Match, on_delete: Callable[[str], None]) -> QHBoxLayout:
    """One saved game; Delete has to be clicked twice."""
    row = QHBoxLayout()
    row.setSpacing(10)
    kills = label("1 kill" if match.kills == 1 else f"{match.kills} kills")
    kills.setFixedWidth(56)
    row.addWidget(kills)
    killer = data.killer(match.killer_id)
    row.addWidget(label(killer.name if killer else "", "muted"), 1)
    row.addWidget(label(f"{match.time.astimezone():%d.%m.%Y %H:%M}", "muted"))

    def on_click():
        if remove.text() == "Sure?":
            on_delete(match.id)
        else:
            remove.setText("Sure?")

    remove = button("Delete", on_click, "quiet")
    remove.setStyleSheet("padding: 4px 8px;")
    remove.setFixedWidth(64)
    row.addWidget(remove)
    return row
