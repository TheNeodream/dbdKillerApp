"""The statistics window: everything from the drawer, the whole history and a chart."""

from __future__ import annotations

from datetime import datetime, timezone

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME
from ..gamedata import GameData
from ..stats import DAY, OVERALL, RECENT, WEEK, period_start, progress, summarize
from ..storage import UserData
from .chart import SERIES, KillChart, SeriesKey
from .games import KillForm, match_row, reset_recent_button
from .widgets import CheckBox, StatsTable, button, clear_layout, label, scrollable

PAGE_SIZE = 50


class StatsWindow(QWidget):
    delete_requested = Signal(str)
    delete_all_requested = Signal()
    reset_recent_requested = Signal()

    def __init__(self, data: GameData, user: UserData):
        super().__init__()
        self._data, self._user = data, user
        self._page = 0
        self._period = WEEK
        self.setObjectName("page")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setWindowTitle(f"Statistics - {APP_NAME}")
        self.resize(1180, 760)
        self.setMinimumSize(980, 600)

        columns = QHBoxLayout(self)
        columns.setContentsMargins(20, 20, 20, 20)
        columns.setSpacing(16)
        left, right = QVBoxLayout(), QVBoxLayout()
        for column in (left, right):
            column.setSpacing(16)
        left.addWidget(self._build_table())
        left.addWidget(self._build_chart(), 1)
        right.addWidget(self._build_form())
        right.addWidget(self._build_history(), 1)
        columns.addLayout(left, 1)
        columns.addLayout(right)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, self.close)

    # --- content ---

    def refresh_stats(self) -> None:
        """Only what changes as time goes on."""
        if not self.isVisible():
            return
        now, user = datetime.now(timezone.utc), self._user
        self._table.show_summaries(summarize(user.matches, None, now, user.recent_reset))
        start = period_start(self._period, now, user.recent_reset)
        self._chart.show_points(progress(user.matches, start), start, now)

    def refresh(self) -> None:
        if not self.isVisible():
            return
        self.refresh_stats()
        self._show_page(self._page)

    def showEvent(self, event):
        super().showEvent(event)
        if not event.spontaneous():
            self.setFocus()  # otherwise the first button would be highlighted
            self.refresh()

    def show_newest(self) -> None:
        self._show_page(0)

    def _show_page(self, page: int) -> None:
        matches = sorted(self._user.matches, key=lambda m: m.time, reverse=True)
        pages = max(1, -(-len(matches) // PAGE_SIZE))
        old, self._page = self._page, min(max(page, 0), pages - 1)
        clear_layout(self._rows)
        first = self._page * PAGE_SIZE
        for match in matches[first : first + PAGE_SIZE]:
            self._rows.addLayout(match_row(self._data, match, self.delete_requested.emit))
        if self._page != old:
            self._scroll.verticalScrollBar().setValue(0)

        self._count.setText("1 game" if len(matches) == 1 else f"{len(matches)} games")
        self._position.setText(f"Page {self._page + 1} of {pages}")
        self._newer.setEnabled(self._page > 0)
        self._older.setEnabled(self._page < pages - 1)
        self._pager.setVisible(pages > 1)
        self._delete_all.setVisible(bool(matches))

    def _show_period(self, period: str) -> None:
        self._period = period
        self.refresh_stats()

    # --- building ---

    def _build_table(self) -> QFrame:
        panel, box = _panel()
        line = QHBoxLayout()
        line.addWidget(label("Your kills", heading=22), 1)
        line.addWidget(reset_recent_button(self.reset_recent_requested.emit))
        box.addLayout(line)
        self._table = StatsTable(show_kill_rate=True)
        box.addWidget(self._table)
        return panel

    def _build_chart(self) -> QFrame:
        panel, box = _panel()
        line = QHBoxLayout()
        line.setSpacing(8)
        line.addWidget(label("Kill rate over time", heading=22), 1)
        self._periods = QButtonGroup(self)
        for period in (OVERALL, WEEK, DAY, RECENT):
            choice = QPushButton(period)
            choice.setCheckable(True)
            choice.setChecked(period == self._period)
            choice.setProperty("mark", "period")
            choice.setCursor(Qt.CursorShape.PointingHandCursor)
            choice.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            choice.clicked.connect(lambda _=False, p=period: self._show_period(p))
            self._periods.addButton(choice)
            line.addWidget(choice)
        box.addLayout(line)

        self._chart = KillChart()
        legend = QHBoxLayout()
        legend.setSpacing(8)
        for series in SERIES:
            legend.addWidget(SeriesKey(series))
            shown = CheckBox(series)
            shown.setChecked(True)
            shown.toggled.connect(lambda on, s=series: self._chart.set_shown(s, on))
            legend.addWidget(shown)
            legend.addSpacing(14)
        legend.addStretch()
        box.addLayout(legend)
        box.addWidget(self._chart, 1)
        return panel

    def _build_form(self) -> QFrame:
        panel, box = _panel()
        panel.setFixedWidth(420)
        box.addWidget(label("Kills in your last game", heading=22))
        self.form = KillForm(self._data)
        box.addWidget(self.form)
        return panel

    def _build_history(self) -> QFrame:
        panel, box = _panel()
        panel.setFixedWidth(420)
        line = QHBoxLayout()
        line.addWidget(label("All games", heading=22), 1)
        self._count = label(name="muted")
        line.addWidget(self._count)
        box.addLayout(line)

        body = QWidget()
        outer = QVBoxLayout(body)
        outer.setContentsMargins(0, 0, 8, 0)
        self._rows = QVBoxLayout()
        self._rows.setSpacing(0)
        outer.addLayout(self._rows)
        outer.addStretch()
        self._scroll = scrollable(body)
        box.addWidget(self._scroll, 1)

        self._pager = QWidget()
        pager = QHBoxLayout(self._pager)
        pager.setContentsMargins(0, 0, 0, 0)
        self._newer = button("Newer", lambda: self._show_page(self._page - 1))
        self._position = label(name="muted")
        self._position.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._older = button("Older", lambda: self._show_page(self._page + 1))
        pager.addWidget(self._newer)
        pager.addWidget(self._position, 1)
        pager.addWidget(self._older)
        box.addWidget(self._pager)
        self._delete_all = button("Delete all statistics", self.delete_all_requested.emit)
        box.addWidget(self._delete_all)
        return panel


def _panel() -> tuple[QFrame, QVBoxLayout]:
    panel = QFrame()
    panel.setObjectName("panel")
    box = QVBoxLayout(panel)
    box.setContentsMargins(18, 14, 18, 14)
    box.setSpacing(10)
    return panel, box
