import os
from datetime import datetime, timedelta, timezone

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt, QTimer
from PySide6.QtGui import QMouseEvent, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
)

from dbdkiller import paths
from dbdkiller.gamedata import load_gamedata
from dbdkiller.stats import Match
from dbdkiller.storage import UserData
from dbdkiller.ui.app import MainWindow
from dbdkiller.ui.chart import time_ticks
from dbdkiller.ui.dialogs import TypeToConfirm
from dbdkiller.ui.images import Icons, Portraits
from dbdkiller.ui.theme import apply_theme
from dbdkiller.winchallenge import LOST, WIN


@pytest.fixture(scope="session")
def app():
    app = QApplication.instance() or QApplication([])
    apply_theme(app)
    return app


@pytest.fixture
def open_app(app, tmp_path):
    """Opens the app on a temporary folder; calling it again acts as a restart."""
    windows = []

    def start():
        data = load_gamedata(paths.gamedata_file())
        window = MainWindow(
            data,
            UserData(tmp_path / "userdata"),
            Portraits(tmp_path / "portraits"),
            Icons(tmp_path / "icons"),
        )
        window.show()
        windows.append(window)
        return window

    yield start
    for window in windows:
        window.close()


def click(parent, text):
    [found] = [b for b in parent.findChildren(QPushButton) if b.text() == text and b.isVisible()]
    found.click()
    QTest.qWait(20)


def texts(parent):
    return [w.text() for w in parent.findChildren(QLabel) if w.isVisible()]


def mark_all(window, results):
    for killer_id in list(window.user.challenge.order):
        name = f"{window.data.killer(killer_id).name}: {results(killer_id)}"
        [choice] = [b for b in window.findChildren(QPushButton) if b.accessibleName() == name]
        choice.click()


def test_save_and_delete_game(open_app):
    window = open_app()
    window.arrow.click()
    QTest.qWait(250)
    window.drawer.form.killer.setCurrentText("Nurse")
    click(window.drawer, "3")
    click(window.drawer, "Save game")
    click(window.drawer, "1")  # the killer stays empty
    click(window.drawer, "Save game")
    assert [(m.kills, m.killer_id) for m in window.user.matches] == [(3, "nurse"), (1, None)]
    assert texts(window.drawer).count("2") == 18  # average, median and count in 6 periods

    window.open_killer("nurse")
    assert "75%" in texts(window.killer_page)

    deletes = [b for b in window.drawer.findChildren(QPushButton) if b.text() == "Delete"]
    deletes[0].click()
    assert len(window.user.matches) == 2  # the first click only asks
    deletes[0].click()
    assert [m.kills for m in window.user.matches] == [3]


def assert_nothing_is_squeezed(drawer):
    panel = drawer._panel
    assert drawer.height() == panel.height() == panel.layout().totalSizeHint().height()
    for widget in panel.findChildren(QLabel) + panel.findChildren(QPushButton):
        if widget.isVisible():
            assert widget.height() >= widget.minimumSizeHint().height(), widget.text()


def test_drawer_fits_its_content_after_every_change(open_app):
    window = open_app()
    window.arrow.click()
    QTest.qWait(250)
    assert_nothing_is_squeezed(window.drawer)
    for kills in "012344":  # the list of recent games grows, then stays full
        click(window.drawer, kills)
        click(window.drawer, "Save game")
        QTest.qWait(50)
        assert_nothing_is_squeezed(window.drawer)
    while window.user.matches:
        remove = [b for b in window.drawer.findChildren(QPushButton) if b.text() == "Delete"][0]
        remove.click()
        remove.click()
        QTest.qWait(50)
        assert_nothing_is_squeezed(window.drawer)
    window._refresh_stats()  # runs every minute
    QTest.qWait(50)
    assert_nothing_is_squeezed(window.drawer)


def test_not_owned_killer_is_left_out(open_app):
    window = open_app()
    window.open_killer("pig")
    window.killer_page.findChild(QCheckBox).click()
    assert window.user.not_owned == {"pig"}
    window.open_win_challenge()
    assert "pig" not in window.user.challenge.order
    assert len(window.user.challenge.order) == len(window.data.killers) - 1


@pytest.mark.parametrize("answer", ["Random killer", "Choose killer"])
def test_random_perk_challenge(open_app, answer):
    window = open_app()
    QTimer.singleShot(50, lambda: click(QApplication.activeModalWidget(), answer))
    click(window, "RANDOM PERKS")
    if answer == "Choose killer":
        assert window.pages.currentWidget() is window.pick_page
        window.pick_page.picked.emit("oni")
        QTest.qWait(20)
        assert "Oni" in texts(window.build_page)
        click(window, "Roll new perks")
        assert "Oni" in texts(window.build_page)
    else:
        click(window, "Roll new killer")
    assert window.pages.currentWidget() is window.build_page


def test_win_challenge_with_restart(open_app):
    window = open_app()
    click(window, "WIN CHALLENGE")
    order = list(window.user.challenge.order)
    lost = set(order[:3])
    assert not window.challenge_page._advance.isVisible()
    mark_all(window, lambda k: "Lost" if k in lost else "Win")
    assert window.challenge_page._advance.text() == "START NEXT ROUND"
    click(window, "START NEXT ROUND")
    assert set(window.user.challenge.order) == lost
    window.user.challenge.mark(order[0], LOST)
    window.user.save_challenge()
    window.close()

    window = open_app()
    click(window, "WIN CHALLENGE")
    assert window.user.challenge.round == 2
    assert window.user.challenge.marks == {order[0]: LOST}
    mark_all(window, lambda k: "Win")
    assert set(window.user.challenge.marks.values()) == {WIN}
    click(window, "SHOW RESULTS")
    assert window.user.challenge.finished
    assert "Round 2: 3 wins" in texts(window.challenge_page)


def answer_dialogs(yes, typed=None, press=None):
    """Answers the yes/no question, types into the second dialog and clicks `press`.

    Returns a list that gets the state of the red button after typing."""
    enabled = []

    def second():
        dialog = QApplication.activeModalWidget()
        assert isinstance(dialog, TypeToConfirm)
        assert not dialog._confirm.isEnabled()
        QTest.keyClicks(dialog.findChild(QLineEdit), typed)
        enabled.append(dialog._confirm.isEnabled())
        if press:
            click(dialog, press)
        else:
            QTest.keyClick(dialog.findChild(QLineEdit), Qt.Key.Key_Return)
        if dialog.isVisible():  # Enter did nothing
            dialog.reject()

    def first():
        box = QApplication.activeModalWidget()
        assert isinstance(box, QMessageBox)
        if yes:
            QTimer.singleShot(50, second)
        choice = QMessageBox.StandardButton.Yes if yes else QMessageBox.StandardButton.No
        box.button(choice).click()

    QTimer.singleShot(50, first)
    return enabled


# yes/no answer, typed text, clicked button (None = Enter), whether it is deleted
CONFIRMATIONS = [
    (False, None, None, False),
    (True, "", None, False),
    (True, "{lower}", None, False),
    (True, "{phrase}X", None, False),
    (True, "{phrase}", "Cancel", False),
    (True, "{phrase}", None, True),
    (True, "{phrase}", "{action}", True),
]


def fill(text, phrase, action):
    return text and text.format(phrase=phrase, lower=phrase.lower(), action=action)


@pytest.mark.parametrize("yes, typed, press, deleted", CONFIRMATIONS)
def test_delete_all_statistics(open_app, yes, typed, press, deleted):
    window = open_app()
    for kills in (1, 4):
        window.user.add_match(Match(kills, "nurse"))
    window.open_killer("nurse")
    window.arrow.click()
    QTest.qWait(250)
    typed, press = (fill(t, "DELETE ALL STATISTICS", "Delete") for t in (typed, press))
    enabled = answer_dialogs(yes, typed, press)
    click(window.drawer, "Delete all statistics")
    QTest.qWait(50)
    assert enabled == ([typed == "DELETE ALL STATISTICS"] if yes else [])
    assert len(window.user.matches) == (0 if deleted else 2)
    assert ("62%" in texts(window.killer_page)) is not deleted
    assert_nothing_is_squeezed(window.drawer)
    window.close()
    assert len(open_app().user.matches) == (0 if deleted else 2)


@pytest.mark.parametrize("yes, typed, press, deleted", CONFIRMATIONS)
def test_reset_win_challenge(open_app, yes, typed, press, deleted):
    window = open_app()
    window.user.add_match(Match(3))
    window.open_win_challenge()
    assert not window.challenge_page._reset.isVisible()  # nothing to reset yet
    mark_all(window, lambda k: "Win")
    window.challenge_page._advance.click()
    QTest.qWait(20)
    typed, press = (fill(t, "RESET WIN CHALLENGE", "Reset") for t in (typed, press))
    enabled = answer_dialogs(yes, typed, press)
    click(window, "Reset challenge")
    assert enabled == ([typed == "RESET WIN CHALLENGE"] if yes else [])
    assert window.user.challenge.finished is not deleted
    assert bool(window.user.challenge.won) is not deleted
    assert len(window.user.matches) == 1  # the statistics are never touched


def open_stats_window(window):
    window.arrow.click()
    QTest.qWait(250)
    click(window.drawer, "Open statistics window")
    assert window.stats_window.isVisible()
    return window.stats_window


def add_games(window, count):
    now = datetime.now(timezone.utc)
    window.user._save_matches(
        [Match(i % 5, "nurse", now - timedelta(hours=i)) for i in range(count)]
    )


def history(stats):
    rows = (stats._rows.itemAt(i).layout() for i in range(stats._rows.count()))
    return [row.itemAt(2).widget().text() for row in rows]


def test_stats_window_records_and_deletes_like_the_drawer(open_app):
    window = open_app()
    stats = open_stats_window(window)
    stats.form.killer.setCurrentText("Nurse")
    click(stats, "3")
    click(stats, "Save game")
    assert [(m.kills, m.killer_id) for m in window.user.matches] == [(3, "nurse")]
    assert stats.form.killer.currentIndex() == 0
    assert "75%" in texts(stats) and len(history(stats)) == 1

    window.arrow.click()  # what the drawer saves shows up in the window too
    QTest.qWait(250)
    click(window.drawer, "1")
    click(window.drawer, "Save game")
    assert len(history(stats)) == 2
    click_first = [b for b in stats.findChildren(QPushButton) if b.text() == "Delete"][0]
    click_first.click()
    click_first.click()
    assert [m.kills for m in window.user.matches] == [3]

    window.close()
    assert not stats.isVisible()


def test_history_has_50_games_per_page(open_app):
    window = open_app()
    add_games(window, 101)
    stats = open_stats_window(window)
    seen = history(stats)
    assert len(seen) == 50 and not stats._newer.isEnabled()
    click(stats, "Older")
    seen += history(stats)
    click(stats, "Older")
    assert "Page 3 of 3" in texts(stats) and not stats._older.isEnabled()
    seen += history(stats)
    assert len(set(seen)) == 101

    window._delete_match(stats, window.user.matches[-1].id)  # the only game of page 3
    assert "Page 2 of 2" in texts(stats) and len(history(stats)) == 50
    click(stats, "1")
    click(stats, "Save game")
    assert "Page 1 of 3" in texts(stats)


def test_chart_periods_and_reading(open_app):
    window = open_app()
    add_games(window, 200)
    stats = open_stats_window(window)
    window.user.recent_reset = datetime.now(timezone.utc) - timedelta(minutes=90)
    chart = stats._chart
    for period, games in {"Overall": 200, "7 days": 168, "24 hours": 24, "Recent": 2}.items():
        click(stats, period)
        assert len(chart._points) == games
        assert not chart.grab().isNull()
    click(stats, "Overall")
    x = round(chart._x(chart._points[120].time))
    none = Qt.MouseButton.NoButton
    move = QMouseEvent(
        QEvent.Type.MouseMove, QPointF(x, 50), QPointF(x, 50), none, none,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(chart, move)
    assert chart._hovered == 120
    QTest.keyClick(chart, Qt.Key.Key_Left)
    assert chart._hovered == 119
    for box in stats.findChildren(QCheckBox):
        box.click()
        assert box.text() not in chart.shown
    assert not chart.grab().isNull()


@pytest.mark.parametrize(
    "length", [timedelta(minutes=10), timedelta(hours=5), timedelta(hours=24), timedelta(days=7),
               timedelta(days=45), timedelta(days=400), timedelta(days=4000)]
)
def test_time_axis(length):
    end = datetime(2026, 12, 25, 20, 13, 7, tzinfo=timezone.utc)
    ticks = time_ticks(end - length, end, 8)
    assert 2 <= len(ticks) <= 9
    assert all(end - length <= tick <= end for tick, _ in ticks)
    assert len({text for _, text in ticks}) == len(ticks)


@pytest.mark.parametrize("yes, typed, press, done", CONFIRMATIONS)
@pytest.mark.parametrize("from_window", [False, True])
def test_reset_recent(open_app, yes, typed, press, done, from_window):
    window = open_app()
    window.user.add_match(Match(4))
    if from_window:
        view = open_stats_window(window)
    else:
        window.arrow.click()
        QTest.qWait(250)
        view = window.drawer
    typed, press = (fill(t, "RESET RECENT TIMER", "Reset") for t in (typed, press))
    enabled = answer_dialogs(yes, typed, press)
    click(view, "Reset Recent")
    assert enabled == ([typed == "RESET RECENT TIMER"] if yes else [])
    assert (window.user.recent_reset is not None) is done
    assert texts(view).count("–") == (3 if from_window else 2) * done
    assert len(window.user.matches) == 1  # no game is ever deleted


def test_portrait_appears_while_running(open_app, tmp_path):
    window = open_app()
    portraits = window.killer_page._portraits
    nurse = window.data.killer("nurse")
    assert not portraits.has(nurse)
    pixmap = QPixmap(64, 64)
    pixmap.fill("red")
    pixmap.save(str(tmp_path / "portraits" / "nurse.png"))
    QTest.qWait(1000)
    assert portraits.has(nurse)
