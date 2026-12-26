"""The pages shown under the top bar."""

from __future__ import annotations

from itertools import groupby

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..gamedata import GameData, Killer
from ..randomizer import Build
from ..stats import summarize
from ..storage import UserData
from ..winchallenge import LOST, WIN, WinChallenge
from . import theme
from .images import Icons, Portraits
from .widgets import (
    CheckBox,
    ItemTile,
    KillerGrid,
    PortraitView,
    StatsTable,
    button,
    clear_layout,
    even_grid,
    label,
    scrollable,
)

MARGIN = 24


class Page(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("page")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(MARGIN, 20, 12, 0)
        self.box.setSpacing(16)


class GridPage(Page):
    """All killers in the main menu, or only the owned ones when picking."""

    picked = Signal(str)

    def __init__(self, data: GameData, portraits: Portraits, only_owned: bool = False):
        super().__init__()
        self._only_owned = only_owned
        self._grid = KillerGrid(portraits, data.killers)
        self._grid.picked.connect(self.picked)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 12, MARGIN)
        layout.addWidget(self._grid)
        layout.addStretch()
        self.box.addWidget(scrollable(body))

    def refresh(self, owned: set[str]) -> None:
        self._grid.show_owned(owned, hide_others=self._only_owned)


class KillerPage(Page):
    """One killer: portrait, statistics, perks and add-ons."""

    owned_changed = Signal(str, bool)

    def __init__(self, portraits: Portraits, icons: Icons):
        super().__init__()
        self._portraits, self._icons = portraits, icons
        self._killer: Killer | None = None
        body = QWidget()
        self._content = QHBoxLayout(body)
        self._content.setContentsMargins(0, 0, 12, MARGIN)
        self._content.setSpacing(28)
        self._scroll = scrollable(body)
        self.box.addWidget(self._scroll)
        portraits.changed.connect(self._update_hint)

    def show_killer(self, killer: Killer, user: UserData) -> None:
        self._killer = killer
        clear_layout(self._content)
        self._content.addLayout(self._build_left(killer, user))
        self._content.addLayout(self._build_right(killer), 1)
        self._update_hint()
        self.refresh_stats(user)
        self._scroll.verticalScrollBar().setValue(0)

    def refresh_stats(self, user: UserData) -> None:
        if self._killer:
            self._stats.show_summaries(
                summarize(user.matches, self._killer.id, recent_reset=user.recent_reset)
            )

    def _build_left(self, killer: Killer, user: UserData) -> QVBoxLayout:
        left = QVBoxLayout()
        left.setSpacing(8)
        left.addWidget(PortraitView(self._portraits, killer, 240, 260))
        self._hint = label(f"Add a portrait:\nportraits\\{killer.id}.png", "muted")
        self._hint.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        left.addWidget(self._hint)

        owned = CheckBox("I own this killer")
        owned.setChecked(killer.id not in user.not_owned)
        owned.setToolTip(
            "Killers you don't own are left out of the random perk challenge\n"
            "and the win challenge, and so are their perks."
        )
        owned.toggled.connect(lambda on: self.owned_changed.emit(killer.id, on))
        left.addWidget(owned)
        left.addStretch()
        return left

    def _build_right(self, killer: Killer) -> QVBoxLayout:
        right = QVBoxLayout()
        right.setSpacing(8)
        right.addWidget(label(killer.name, heading=40))
        if killer.real_name:
            right.addWidget(label(killer.real_name, "muted"))

        panel = QFrame()
        panel.setObjectName("panel")
        panel_box = QVBoxLayout(panel)
        panel_box.setContentsMargins(18, 14, 18, 14)
        self._stats = StatsTable(show_kill_rate=True)
        panel_box.addWidget(self._stats)
        right.addSpacing(6)
        right.addWidget(panel)

        right.addSpacing(14)
        right.addWidget(label("Perks", heading=24))
        right.addLayout(even_grid([ItemTile(self._icons, p) for p in killer.perks], 3))

        right.addSpacing(14)
        right.addWidget(label("Add-ons", heading=24))
        for rarity, addons in groupby(killer.addons, key=lambda a: a.rarity):
            right.addWidget(label(rarity, "muted"))
            right.addLayout(even_grid([ItemTile(self._icons, a) for a in addons], 3))
        right.addStretch()
        return right

    def _update_hint(self) -> None:
        if self._killer:
            self._hint.setVisible(not self._portraits.has(self._killer))


class BuildPage(Page):
    """Result of the random perk challenge."""

    roll_again = Signal()

    def __init__(self, data: GameData, portraits: Portraits, icons: Icons):
        super().__init__()
        self._data, self._portraits, self._icons = data, portraits, icons
        body = QWidget()
        outer = QHBoxLayout(body)
        outer.setContentsMargins(0, 0, 12, MARGIN)
        self._content = QHBoxLayout()
        self._content.setSpacing(28)
        outer.addLayout(self._content)
        self.box.addWidget(scrollable(body))

    def show_build(self, build: Build, random_killer: bool) -> None:
        clear_layout(self._content)
        left = QVBoxLayout()
        left.setSpacing(12)
        left.addWidget(PortraitView(self._portraits, build.killer, 280, 300))
        again = "Roll new killer" if random_killer else "Roll new perks"
        left.addWidget(button(again, self.roll_again.emit, "green"))
        left.addStretch()
        self._content.addLayout(left)

        right = QVBoxLayout()
        right.setSpacing(8)
        right.addWidget(label(build.killer.name, heading=44))
        right.addSpacing(10)
        right.addWidget(label("Perks", heading=24))
        perks = []
        for perk in build.perks:
            owner = self._data.killer(perk.killer_id)
            note = owner.name if owner else "General perk"
            perks.append(ItemTile(self._icons, perk, note, large=True))
        right.addLayout(even_grid(perks, 2))
        right.addSpacing(14)
        right.addWidget(label("Add-ons", heading=24))
        addons = [ItemTile(self._icons, a, a.rarity, large=True) for a in build.addons]
        right.addLayout(even_grid(addons, 2))
        right.addStretch()
        self._content.addLayout(right, 1)


class ChallengePage(Page):
    """The win challenge: mark each killer, go round by round, then see the results."""

    changed = Signal()  # the challenge was modified and should be saved
    reset = Signal()

    def __init__(self, data: GameData, portraits: Portraits):
        super().__init__()
        self._data, self._portraits = data, portraits
        self._challenge: WinChallenge | None = None

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 12, 0)
        header.setSpacing(12)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        self._title = label(heading=32)
        self._progress = label(name="muted")
        titles.addWidget(self._title)
        titles.addWidget(self._progress)
        header.addLayout(titles, 1)
        self._advance = button("START NEXT ROUND", self._on_advance, "green")
        header.addWidget(self._advance)
        self._reset = button("Reset challenge", self.reset.emit, "quiet")
        header.addWidget(self._reset)
        self.box.addLayout(header)

        body = QWidget()
        outer = QVBoxLayout(body)
        outer.setContentsMargins(0, 0, 12, MARGIN)
        self._rows = QVBoxLayout()
        self._rows.setSpacing(6)
        outer.addLayout(self._rows)
        outer.addStretch()
        self._scroll = scrollable(body)
        self.box.addWidget(self._scroll)

    def show_challenge(self, challenge: WinChallenge) -> None:
        self._challenge = challenge
        clear_layout(self._rows)
        next_row = None
        if challenge.finished:
            self._build_results(challenge)
        else:
            for killer_id, round_number in challenge.won.items():
                self._add_row(killer_id, won_in=round_number)
            for killer_id in challenge.order:
                row = self._add_row(killer_id)
                if next_row is None and killer_id not in challenge.marks:
                    next_row = row
        self._update_header()
        # Rows get their positions only after the layout has run.
        QTimer.singleShot(0, self, lambda: self._scroll_to(next_row))

    def _scroll_to(self, row: QFrame | None) -> None:
        """Skip the won killers at the top, but leave the last one visible as a hint."""
        position = row.y() - row.height() - 12 if row else 0
        self._scroll.verticalScrollBar().setValue(max(0, position))

    def _build_results(self, challenge: WinChallenge) -> None:
        by_round = sorted(challenge.won.items(), key=lambda item: item[1])
        for round_number, group in groupby(by_round, key=lambda item: item[1]):
            killers = [k for k in (self._data.killer(killer_id) for killer_id, _ in group) if k]
            wins = "1 win" if len(killers) == 1 else f"{len(killers)} wins"
            title = label(f"Round {round_number}: {wins}", heading=24)
            title.setContentsMargins(0, 10, 0, 2)
            self._rows.addWidget(title)
            self._rows.addLayout(even_grid([self._killer_row(k)[0] for k in killers], 3))

    def _add_row(self, killer_id: str, won_in: int | None = None) -> QFrame | None:
        """A killer to mark, or a grayed one that already has a win from an earlier round."""
        killer = self._data.killer(killer_id)
        if killer is None:  # saved by a version of the app that knew this killer
            return None
        row, line, name = self._killer_row(killer)
        name.setMinimumWidth(220)
        if won_in:
            row.setProperty("state", "won")
            name.setStyleSheet(name.styleSheet() + f"color: {theme.MUTED};")
            line.addWidget(label(f"Win in round {won_in}", "good"))
        else:
            self._add_mark_buttons(line, killer)
        line.addStretch()
        self._rows.addWidget(row)
        return row

    def _killer_row(self, killer: Killer) -> tuple[QFrame, QHBoxLayout, QLabel]:
        row = QFrame()
        row.setObjectName("row")
        line = QHBoxLayout(row)
        line.setContentsMargins(8, 6, 14, 6)
        line.setSpacing(14)
        line.addWidget(PortraitView(self._portraits, killer, 46, 46))
        name = label(killer.name, heading=21)
        line.addWidget(name)
        return row, line, name

    def _add_mark_buttons(self, line: QHBoxLayout, killer: Killer) -> None:
        choices: dict[str, QPushButton] = {}

        def on_click(result: str, on: bool) -> None:
            # Clicking the marked button again clears it, so a misclick can be undone.
            for other, choice in choices.items():
                choice.setChecked(on and other == result)
            self._challenge.mark(killer.id, result if on else None)
            self._update_header()
            self.changed.emit()

        for result, text in ((WIN, "Win"), (LOST, "Lost")):
            choice = QPushButton(text)
            choice.setCheckable(True)
            choice.setProperty("mark", result)
            choice.setAccessibleName(f"{killer.name}: {text}")
            choice.setCursor(Qt.CursorShape.PointingHandCursor)
            choice.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            choice.setChecked(self._challenge.marks.get(killer.id) == result)
            choice.clicked.connect(lambda on, r=result: on_click(r, on))
            choices[result] = choice
            line.addWidget(choice)

    def _on_advance(self) -> None:
        self._challenge.advance()
        self.show_challenge(self._challenge)
        self.changed.emit()

    def _update_header(self) -> None:
        c = self._challenge
        if c.finished:
            rounds = "1 round" if c.round == 1 else f"{c.round} rounds"
            self._title.setText("Challenge complete")
            self._progress.setText(f"A win with all {c.total} killers in {rounds}")
        else:
            self._title.setText(f"Round {c.round}")
            self._progress.setText(
                f"{len(c.marks)} of {len(c.order)} marked this round, "
                f"{c.wins} of {c.total} killers won"
            )
        self._advance.setText("SHOW RESULTS" if c.all_won else "START NEXT ROUND")
        self._advance.setVisible(c.round_complete and not c.finished)
        self._reset.setVisible(c.wins > 0 or bool(c.marks))
