import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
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
    window.drawer._killer.setCurrentText("Nurse")
    click(window.drawer, "3")
    click(window.drawer, "Save game")
    click(window.drawer, "1")  # the killer stays empty
    click(window.drawer, "Save game")
    assert [(m.kills, m.killer_id) for m in window.user.matches] == [(3, "nurse"), (1, None)]
    assert texts(window.drawer).count("2") == 9  # average, median and count in 3 periods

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
