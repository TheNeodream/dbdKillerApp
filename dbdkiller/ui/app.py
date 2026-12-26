"""The main window: top bar, pages and the actions that connect them."""

from __future__ import annotations

import sys
from collections.abc import Callable

from PySide6.QtCore import QLockFile, Qt, QTimer
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME, paths
from ..gamedata import GameData, Killer, load_gamedata
from ..randomizer import random_build, random_killer
from ..stats import Match
from ..storage import UserData
from ..winchallenge import WinChallenge
from .dialogs import confirm_by_typing
from .drawer import ArrowButton, StatsDrawer
from .images import Icons, Portraits
from .pages import BuildPage, ChallengePage, GridPage, KillerPage, Page
from .stats_window import StatsWindow
from .theme import apply_theme
from .widgets import button, label

TOP_BAR_HEIGHT = 60

# What the user has to type before the data is deleted or reset.
DELETE_STATS_PHRASE = "DELETE ALL STATISTICS"
RESET_CHALLENGE_PHRASE = "RESET WIN CHALLENGE"
RESET_RECENT_PHRASE = "RESET RECENT TIMER"


class MainWindow(QMainWindow):
    def __init__(self, data: GameData, user: UserData, portraits: Portraits, icons: Icons):
        super().__init__()
        self.data, self.user = data, user
        self._chosen: Killer | None = None  # None = the build has a random killer too
        self.setWindowTitle(APP_NAME)
        self.resize(1180, 800)
        self.setMinimumSize(900, 660)

        self.menu = GridPage(data, portraits)
        self.menu.picked.connect(self.open_killer)
        self.killer_page = KillerPage(portraits, icons)
        self.killer_page.owned_changed.connect(self._set_owned)
        self.pick_page = GridPage(data, portraits, only_owned=True)
        self.pick_page.picked.connect(lambda killer_id: self.roll_build(data.killer(killer_id)))
        self.build_page = BuildPage(data, portraits, icons)
        self.build_page.roll_again.connect(lambda: self.roll_build(self._chosen))
        self.challenge_page = ChallengePage(data, portraits)
        self.challenge_page.changed.connect(lambda: self._save(user.save_challenge))
        self.challenge_page.reset.connect(self.reset_challenge)

        root = QWidget()
        box = QVBoxLayout(root)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addWidget(self._build_top_bar())
        self.pages = QStackedWidget()
        for page in (
            self.menu, self.killer_page, self.pick_page, self.build_page, self.challenge_page
        ):
            self.pages.addWidget(page)
        box.addWidget(self.pages, 1)
        self.setCentralWidget(root)

        self.drawer = StatsDrawer(data, root)
        self.drawer.move(0, TOP_BAR_HEIGHT)
        self.drawer.window_requested.connect(self.open_stats_window)
        self.stats_window = StatsWindow(data, user)
        for view in (self.drawer, self.stats_window):
            self._connect_stats(view)
        self.arrow.toggled.connect(self._toggle_drawer)

        # The "24 hours" column moves on even when nothing is clicked.
        clock = QTimer(self, interval=60_000)
        clock.timeout.connect(self._refresh_stats)
        clock.start()
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, self._escape)
        self.open_menu()

    @property
    def owned(self) -> set[str]:
        return {k.id for k in self.data.killers} - self.user.not_owned

    # --- navigation ---

    def open_menu(self) -> None:
        self.menu.refresh(self.owned)
        self._show(self.menu, "")

    def open_killer(self, killer_id: str) -> None:
        self.killer_page.show_killer(self.data.killer(killer_id), self.user)
        self._show(self.killer_page, "")

    def open_perk_challenge(self) -> None:
        if not self._has_killers():
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Random perk challenge")
        box = QVBoxLayout(dialog)
        box.setContentsMargins(28, 24, 28, 28)
        box.setSpacing(20)
        box.addWidget(label("Which killer do you want to play?", heading=24))
        line = QHBoxLayout()
        line.setSpacing(12)
        line.addWidget(button("Random killer", lambda: dialog.done(1), "green"))
        line.addWidget(button("Choose killer", lambda: dialog.done(2)))
        box.addLayout(line)
        answer = dialog.exec()
        if answer == 1:
            self.roll_build(None)
        elif answer == 2:
            self.pick_page.refresh(self.owned)
            self._show(self.pick_page, "Choose your killer")

    def roll_build(self, chosen: Killer | None) -> None:
        self._chosen = chosen
        killer = chosen or random_killer(self.data, self.owned)
        build = random_build(self.data, self.owned, killer)
        self.build_page.show_build(build, random_killer=chosen is None)
        self._show(self.build_page, "Random perk challenge")

    def open_win_challenge(self) -> None:
        challenge = self.user.challenge
        if not (challenge and challenge.won) and not self._has_killers():
            return
        if challenge is None:
            self._start_challenge()
        else:
            challenge.sync(self._owned_in_order())
            self._save(self.user.save_challenge)
        self.challenge_page.show_challenge(self.user.challenge)
        self._show(self.challenge_page, "Win challenge")

    def reset_challenge(self) -> None:
        old = self.user.challenge
        if not self._has_killers():
            return
        if old.finished:
            lost = "The results of the finished challenge will be deleted."
        else:
            lost = f"Your progress ({old.wins} of {old.total} killers won) will be deleted."
        if confirm_by_typing(
            self,
            title="Reset win challenge",
            question="Do you really want to reset the win challenge?",
            details=f"{lost} This cannot be undone.",
            phrase=RESET_CHALLENGE_PHRASE,
            action="Reset",
        ):
            self._start_challenge()
            self.challenge_page.show_challenge(self.user.challenge)

    def _start_challenge(self) -> None:
        self.user.challenge = WinChallenge.start(self._owned_in_order())
        self._save(self.user.save_challenge)

    def open_stats_window(self) -> None:
        self.arrow.setChecked(False)
        window = self.stats_window
        window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)
        window.show()
        window.raise_()
        window.activateWindow()

    def closeEvent(self, event):
        self.stats_window.close()  # the app would keep running because of it
        super().closeEvent(event)

    # --- actions ---

    def _connect_stats(self, view: StatsDrawer | StatsWindow) -> None:
        """Both do the same; dialogs open over the one that was used."""
        view.form.submitted.connect(lambda kills, killer: self._add_match(view, kills, killer))
        view.delete_requested.connect(lambda match_id: self._delete_match(view, match_id))
        view.delete_all_requested.connect(lambda: self._delete_all_matches(view))
        view.reset_recent_requested.connect(lambda: self._reset_recent(view))

    def _add_match(
        self, view: StatsDrawer | StatsWindow, kills: int, killer_id: str | None
    ) -> None:
        if self._save(lambda: self.user.add_match(Match(kills, killer_id)), view):
            view.form.clear()
            if view is self.stats_window:
                view.show_newest()
        self._refresh_games()

    def _delete_match(self, view: QWidget, match_id: str) -> None:
        self._save(lambda: self.user.delete_match(match_id), view)
        self._refresh_games()

    def _reset_recent(self, view: QWidget) -> None:
        if confirm_by_typing(
            view.window(),
            title="Reset Recent",
            question="Do you really want to reset Recent?",
            details="Recent will only count games saved from now on. "
            "No games will be deleted, but the reset cannot be undone.",
            phrase=RESET_RECENT_PHRASE,
            action="Reset",
        ):
            self._save(self.user.reset_recent, view)
            self._refresh_games()

    def _delete_all_matches(self, view: QWidget) -> None:
        count = len(self.user.matches)
        games = "The 1 saved game" if count == 1 else f"All {count} saved games"
        if confirm_by_typing(
            view.window(),
            title="Delete all statistics",
            question="Do you really want to delete all statistics?",
            details=f"{games} will be deleted. This cannot be undone.",
            phrase=DELETE_STATS_PHRASE,
            action="Delete",
        ):
            self._save(self.user.delete_all_matches, view)
            self._refresh_games()

    def _set_owned(self, killer_id: str, owned: bool) -> None:
        self._save(lambda: self.user.set_owned(killer_id, owned))

    def _save(self, action: Callable[[], None], view: QWidget | None = None) -> bool:
        try:
            action()
        except OSError as error:
            QMessageBox.warning(
                (view or self).window(),
                "Not saved",
                f"Could not write to {self.user.folder}.\n\n{error}",
            )
            return False
        return True

    # --- helpers ---

    def _build_top_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("topBar")
        bar.setFixedHeight(TOP_BAR_HEIGHT)
        line = QHBoxLayout(bar)
        line.setContentsMargins(12, 0, 24, 0)
        line.setSpacing(12)
        self.arrow = ArrowButton()
        line.addWidget(self.arrow)
        self.back = button("Menu", self.open_menu)
        line.addWidget(self.back)
        self.title = label(heading=24)
        line.addWidget(self.title, 1)
        self.menu_buttons = [
            button("RANDOM PERKS", self.open_perk_challenge, "green"),
            button("WIN CHALLENGE", self.open_win_challenge, "red"),
        ]
        for widget in self.menu_buttons:
            line.addWidget(widget)
        return bar

    def _show(self, page: Page, title: str) -> None:
        self.pages.setCurrentWidget(page)
        page.setFocus()
        self.title.setText(title)
        on_menu = page is self.menu
        self.back.setVisible(not on_menu)
        for widget in self.menu_buttons:
            widget.setVisible(on_menu)

    def _toggle_drawer(self, open_: bool) -> None:
        if open_:
            self.drawer.refresh(self.user)
        self.drawer.set_open(open_)

    def _escape(self) -> None:
        if self.arrow.isChecked():
            self.arrow.setChecked(False)
        elif self.pages.currentWidget() is not self.menu:
            self.open_menu()

    def _refresh_stats(self) -> None:
        self.drawer.refresh_stats(self.user)
        self.stats_window.refresh_stats()
        self.killer_page.refresh_stats(self.user)

    def _refresh_games(self) -> None:
        self.drawer.refresh(self.user)
        self.stats_window.refresh()
        self.killer_page.refresh_stats(self.user)

    def _owned_in_order(self) -> list[str]:
        return [k.id for k in self.data.killers if k.id in self.owned]

    def _has_killers(self) -> bool:
        if self.owned:
            return True
        QMessageBox.information(
            self, APP_NAME, "Every killer is marked as not owned. Mark at least one you own first."
        )
        return False


def run() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark)  # dark title bar on Windows
    app.setWindowIcon(QIcon(str(paths.asset("icon.ico"))))
    apply_theme(app)
    try:
        paths.USERDATA.mkdir(parents=True, exist_ok=True)
        # Two running copies would overwrite each other's saved games.
        lock = QLockFile(str(paths.USERDATA / "app.lock"))
        lock.setStaleLockTime(0)
        if not lock.tryLock(100) and lock.error() == QLockFile.LockError.LockFailedError:
            QMessageBox.information(None, APP_NAME, "The app is already running.")
            return 0
        data = load_gamedata(paths.gamedata_file())
        user = UserData(paths.USERDATA)
        portraits, icons = Portraits(paths.PORTRAITS), Icons(paths.ICONS)
    except (OSError, ValueError, KeyError) as error:
        QMessageBox.critical(None, APP_NAME, f"The app could not start.\n\n{error}")
        return 1

    window = MainWindow(data, user, portraits, icons)
    window.show()
    if user.warnings:
        QMessageBox.warning(window, APP_NAME, "\n\n".join(user.warnings))
    return app.exec()
