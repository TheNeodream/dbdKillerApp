"""The main window: top bar, pages and the actions that connect them."""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import replace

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
from ..rewards import GameRequest, find_killer
from ..stats import Match
from ..storage import UserData
from ..twitch import Redemption, Reward
from ..winchallenge import WinChallenge
from .dialogs import confirm_by_typing
from .drawer import ArrowButton, StatsDrawer
from .images import Icons, Portraits
from .pages import BuildPage, ChallengePage, GridPage, KillerPage, Page
from .stats_window import StatsWindow
from .stream_window import StreamWindow
from .theme import apply_theme
from .twitch_link import TwitchLink
from .twitch_page import TwitchPage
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

        self.stream_window = StreamWindow(data, portraits, icons)
        self.link = TwitchLink(user)
        self.link.redeemed.connect(self._redeemed)
        self.twitch_page = TwitchPage(user, self.link)
        self.twitch_page.connect_requested.connect(self._connect_twitch)
        self.twitch_page.reward_chosen.connect(self._choose_reward)
        self.twitch_page.window_requested.connect(lambda: _bring_up(self.stream_window))
        self.twitch_page.test_requested.connect(self._test_request)
        self.twitch_page.replay_requested.connect(self.stream_window.play)

        root = QWidget()
        box = QVBoxLayout(root)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addWidget(self._build_top_bar())
        self.pages = QStackedWidget()
        for page in (
            self.menu,
            self.killer_page,
            self.pick_page,
            self.build_page,
            self.challenge_page,
            self.twitch_page,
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
        _bring_up(self.stats_window)

    def open_twitch(self) -> None:
        self._show(self.twitch_page, "Twitch")

    def closeEvent(self, event):
        self.link.stop()
        for window in (self.stats_window, self.stream_window):
            window.close()  # the app would keep running because of them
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

    # --- Twitch ---

    def start_twitch(self) -> None:
        """Connect on its own once the user has logged in."""
        if self.user.twitch_login:
            self.stream_window.show()
            self.link.start()

    def _connect_twitch(self, client_id: str) -> None:
        def save() -> None:
            if client_id != self.user.twitch.client_id:  # a login belongs to one Client ID
                self.user.save_twitch_login(None)
                self.user.save_twitch(replace(self.user.twitch, client_id=client_id))

        if self._save(save):
            self.link.start()

    def _choose_reward(self, field: str, reward: Reward | None) -> None:
        settings = self.user.twitch
        # One reward cannot do both, so it is taken from the other choice.
        for other in ("killer_reward", "random_reward"):
            if reward and (old := getattr(settings, other)) and old.id == reward.id:
                settings = replace(settings, **{other: None})
        settings = replace(settings, **{field: reward})
        self._save(lambda: self.user.save_twitch(settings))
        self.twitch_page.show_rewards()

    def _redeemed(self, redemption: Redemption) -> None:
        settings = self.user.twitch
        if settings.killer_reward and redemption.reward_id == settings.killer_reward.id:
            killer = find_killer(self.data, redemption.text)
            request = GameRequest(redemption.user, redemption.text, killer)
        elif settings.random_reward and redemption.reward_id == settings.random_reward.id:
            request = self._random_request(redemption.user)
        else:
            return
        self.twitch_page.add_request(request)
        self.stream_window.play(request)

    def _random_request(self, user: str) -> GameRequest:
        # Nobody can answer a question during the stream, so without any owned killer use all.
        owned = self.owned or {k.id for k in self.data.killers}
        killer = random_killer(self.data, owned)
        return GameRequest(user, build=random_build(self.data, owned, killer))

    def _test_request(self, random_game: bool) -> None:
        if random_game:
            request = self._random_request("TestViewer")
        else:
            request = GameRequest("TestViewer", killer=self.data.killer("nurse"))
        self.stream_window.play(request)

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
        self.twitch_button = button("Twitch", self.open_twitch)
        self.link.changed.connect(
            lambda: self.twitch_button.setText(
                "Twitch: not working" if self.link.failed else "Twitch"
            )
        )
        self.menu_buttons = [
            self.twitch_button,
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


def _bring_up(window: QWidget) -> None:
    window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)
    window.show()
    window.raise_()
    window.activateWindow()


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
    window.start_twitch()
    if user.warnings:
        QMessageBox.warning(window, APP_NAME, "\n\n".join(user.warnings))
    return app.exec()
