import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from fake_twitch import FakeTwitch, wait_for
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from dbdkiller import paths
from dbdkiller.gamedata import load_gamedata
from dbdkiller.randomizer import random_build
from dbdkiller.rewards import GameRequest, find_killer
from dbdkiller.storage import LOGIN_FILE, UserData
from dbdkiller.twitch import Login, Reward, TwitchSettings
from dbdkiller.ui import stream_window
from dbdkiller.ui.app import MainWindow
from dbdkiller.ui.images import Icons, Portraits
from dbdkiller.ui.theme import apply_theme
from dbdkiller.ui.twitch_link import CONNECTED, OFF, WAITING, TwitchLink

KILLER, RANDOM = Reward("r1", "Pick my killer"), Reward("r2", "RANDOM", False)


@pytest.fixture(scope="module")
def data():
    return load_gamedata(paths.gamedata_file())


# --- recognizing killers ---


@pytest.mark.parametrize(
    ("text", "killer_id"),
    [
        ("Nurse", "nurse"),
        ("  the NURSE!! ", "nurse"),
        ("nurze", "nurse"),
        ("I want nurse please", "nurse"),
        ("ghostface", "ghost_face"),
        ("Ghost-Face", "ghost_face"),
        ("onryo", "onryo"),
        ("Onryō", "onryo"),
        ("michael myers", "shape"),
        ("Art the Clown", "terrifier"),
        ("play Art the Clown pls", "terrifier"),
        ("clown", "clown"),
        ("pyramid head", "executioner"),
        ("huntres", "huntress"),
        ("first", "first"),
        ("nurse or blight", None),
        ("something else", None),
        ("???", None),
        ("", None),
    ],
)
def test_find_killer(data, text, killer_id):
    killer = find_killer(data, text)
    assert (killer and killer.id) == killer_id


def test_every_killer_is_found_by_name_and_real_name(data):
    for killer in data.killers:
        assert find_killer(data, killer.name) is killer
        if killer.real_name:
            assert find_killer(data, killer.real_name) is killer


def test_headline(data):
    nurse = data.killer("nurse")
    build = random_build(data, {"nurse"}, nurse)
    assert GameRequest("Eva", "nurze", nurse).headline == "@Eva requested a game as Nurse"
    assert GameRequest("Eva", build=build).headline == "@Eva requested a RANDOM game"
    assert GameRequest("Eva", "a\n  b").headline == "@Eva requested a game as a b"
    assert GameRequest("Eva").headline == "@Eva requested a game"
    assert len(GameRequest("Eva", "x" * 500).headline) < 80


# --- connection ---


@pytest.fixture
def twitch():
    fake = FakeTwitch()
    yield fake
    fake.close()


@pytest.fixture(scope="module")
def app():
    app = QApplication.instance() or QApplication([])
    apply_theme(app)
    return app


@pytest.fixture
def user(tmp_path):
    user = UserData(tmp_path / "userdata")
    user.save_twitch(TwitchSettings("client", KILLER, RANDOM))
    return user


def wait(seconds):
    """Unlike QTest.qWait, this lets the Twitch thread run."""
    loop = QEventLoop()
    QTimer.singleShot(int(seconds * 1000), loop.quit)
    loop.exec()


def until(condition):
    wait_for(condition, wait)


@pytest.fixture
def connect(app, twitch, user):
    links = []

    def start(login=None):
        user.save_twitch_login(login)
        link = TwitchLink(user, twitch.servers)
        link.received = []
        link.redeemed.connect(link.received.append)
        links.append(link)
        link.start()
        return link

    yield start
    for link in links:
        link.stop()


GOOD_LOGIN = Login("access0", "refresh0")


def test_first_login(connect, twitch, user):
    twitch.confirmed = False
    link = connect()
    until(lambda: link.state == WAITING)
    assert link.code == "ABCD" and link.code_url.startswith("https://www.twitch.tv/")
    twitch.confirmed = True
    until(lambda: link.state == CONNECTED)
    assert link.message == "Connected as streamer"
    assert [r.title for r in link.rewards] == ["Pick my killer", "RANDOM"]
    assert UserData(user.folder).twitch_login == Login(twitch.access, twitch.refresh)

    twitch.redeem("r1", "nurse", user="Eva")
    until(lambda: link.received)
    [redemption] = link.received
    assert (redemption.user, redemption.reward_id, redemption.text) == ("Eva", "r1", "nurse")


def test_wrong_client_id_is_reported(connect, user):
    user.save_twitch(TwitchSettings("nonsense"))
    link = connect()
    until(lambda: link.failed)
    assert link.state == OFF and "Client ID" in link.message


def test_saved_login_is_renewed(connect, twitch, user):
    link = connect(Login("too old", "refresh0"))
    until(lambda: link.state == CONNECTED)
    assert "/device" not in twitch.calls
    assert UserData(user.folder).twitch_login == Login(twitch.access, twitch.refresh)


def test_expired_login_asks_to_connect_again(connect, user):
    link = connect(Login("too old", "too old"))
    until(lambda: link.failed)
    assert "expired" in link.message
    assert user.twitch_login is None and not (user.folder / LOGIN_FILE).exists()


def test_channel_without_channel_points(connect, twitch):
    twitch.affiliate = False
    link = connect(GOOD_LOGIN)
    until(lambda: link.failed)
    assert "Affiliate" in link.message


def test_lost_connection_is_restored(connect, twitch):
    link = connect(GOOD_LOGIN)
    until(lambda: link.state == CONNECTED)
    twitch.drop()
    until(lambda: len(twitch.subscribed) == 2 and link.state == CONNECTED)
    twitch.redeem("r2")
    until(lambda: link.received)


def test_twitch_moves_the_connection(connect, twitch):
    link = connect(GOOD_LOGIN)
    until(lambda: link.state == CONNECTED)
    [old] = twitch.sockets
    twitch.send("session_reconnect", {"session": {"reconnect_url": twitch.events_url}})
    twitch.redeem("r1", "sent to the old one", socket=old)
    until(lambda: len(twitch.sockets) == 2)
    until(lambda: link.received)
    twitch.redeem("r1", "sent to the new one", socket=twitch.sockets[1])
    until(lambda: len(link.received) == 2)
    assert twitch.subscribed == ["session1"]  # the subscription moves too


def test_repeated_message_counts_once(connect, twitch):
    link = connect(GOOD_LOGIN)
    until(lambda: link.state == CONNECTED)
    for text in ("one", "one"):
        twitch.redeem("r1", text, message_id="same")
    twitch.redeem("r1", "two")
    until(lambda: len(link.received) >= 2)
    assert [r.text for r in link.received] == ["one", "two"]


def test_access_removed_on_twitch(connect, twitch, user):
    link = connect(GOOD_LOGIN)
    until(lambda: link.state == CONNECTED)
    twitch.send("revocation", {"subscription": {"status": "authorization_revoked"}})
    until(lambda: link.failed)
    assert user.twitch_login is None


def test_log_out(connect, user):
    link = connect(GOOD_LOGIN)
    until(lambda: link.state == CONNECTED)
    link.log_out()
    wait(0.05)
    assert link.state == OFF and not link.failed
    assert UserData(user.folder).twitch_login is None
    assert user.twitch.killer_reward == KILLER  # the settings stay


# --- in the app ---


@pytest.fixture
def window(app, data, twitch, user, tmp_path, monkeypatch):
    for name in ("INTRO", "COUNT", "KILLER_REQUEST", "BUILD", "PAUSE"):
        monkeypatch.setattr(stream_window, name, 0.15)
    monkeypatch.setattr("dbdkiller.ui.app.TwitchLink", lambda u: TwitchLink(u, twitch.servers))
    portraits, icons = Portraits(tmp_path / "portraits"), Icons(tmp_path / "icons")
    window = MainWindow(data, user, portraits, icons)
    window.show()
    yield window
    window.close()


def texts(parent):
    return [w.text() for w in parent.findChildren(QLabel) if w.isVisible()]


def record(window):
    """Everything the stream window shows, in order."""
    shown = []

    def look():
        now = texts(window.stream_window)
        if not shown or shown[-1] != now:
            shown.append(now)

    return shown, look


def test_requests_appear_on_the_stream(window, twitch, user):
    user.save_twitch_login(GOOD_LOGIN)
    user.set_owned("nurse", False)
    window.start_twitch()
    until(lambda: window.link.state == CONNECTED)
    assert window.stream_window.isVisible()

    shown, look = record(window)
    twitch.redeem("another reward", "ignored")
    twitch.redeem("r1", "nurze", user="Eva")
    twitch.redeem("r2", user="Adam")
    until(lambda: look() or (len(shown) > 5 and shown[-1] == []))
    shown = [s for s in shown if s]
    assert shown[0] == ["@Eva requested a game as Nurse"]
    intro = "@Adam requested a RANDOM game"
    assert shown[1:5] == [[intro, ""], [intro, "3"], [intro, "2"], [intro, "1"]]
    result = shown[5]
    assert result[0] == intro and {"Perks", "Add-ons"} < set(result)
    assert len(shown) == 6

    window.open_twitch()
    listed = texts(window.twitch_page)
    assert intro in listed and "You don't own this killer." in listed
    assert result[1] in listed  # the same killer as on the stream


def test_random_request_without_owned_killers(window, user):
    for killer in window.data.killers:
        user.set_owned(killer.id, False)
    assert window._random_request("Eva").build.killer in window.data.killers


def test_expired_login_is_visible_in_the_menu(window, user):
    user.save_twitch_login(Login("too old", "too old"))
    window.start_twitch()
    until(lambda: window.link.failed)
    assert window.twitch_button.isVisible()
    assert window.twitch_button.text() == "Twitch: not working"


def test_choosing_rewards(window, twitch, user):
    user.save_twitch(TwitchSettings("client"))
    user.save_twitch_login(GOOD_LOGIN)
    window.start_twitch()
    window.open_twitch()
    until(lambda: window.link.state == CONNECTED)
    choices = window.twitch_page._choices

    def choose(field, title):
        choice = choices[field]
        choice.setCurrentText(title)
        choice.activated.emit(choice.currentIndex())

    choose("killer_reward", "RANDOM")
    assert window.twitch_page._warning.isVisible()  # viewers cannot type anything
    choose("random_reward", "RANDOM")  # moves the reward here
    assert not window.twitch_page._warning.isVisible()
    choose("killer_reward", "Pick my killer")
    assert UserData(user.folder).twitch == TwitchSettings("client", KILLER, RANDOM)
    assert choices["random_reward"].currentText() == "RANDOM"


def test_test_buttons_work_without_twitch(window):
    window.open_twitch()
    for name in ("Test killer request", "Test RANDOM"):
        [found] = [b for b in window.findChildren(QPushButton) if b.text() == name]
        found.click()
    assert window.stream_window.isVisible()
    assert texts(window.stream_window) == ["@TestViewer requested a game as Nurse"]
    until(lambda: "Perks" in texts(window.stream_window))
