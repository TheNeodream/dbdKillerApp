import json
from datetime import datetime, timedelta, timezone

import pytest

from dbdkiller import paths
from dbdkiller.gamedata import load_gamedata
from dbdkiller.randomizer import random_build, random_killer
from dbdkiller.stats import DAY, OVERALL, RECENT, Match, period_start, progress, summarize
from dbdkiller.storage import UserData
from dbdkiller.winchallenge import LOST, WIN, WinChallenge

NOW = datetime(2026, 12, 25, 20, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def data():
    return load_gamedata(paths.gamedata_file())


def ago(**kwargs):
    return NOW - timedelta(**kwargs)


# --- game data and random builds ---


def test_gamedata_is_complete(data):
    assert len(data.killers) >= 45
    assert all(len(k.perks) == 3 and len(k.addons) == 20 for k in data.killers)
    assert [k.name for k in data.killers[:4]] == ["Trapper", "Wraith", "Hillbilly", "Nurse"]


def test_same_named_addons_have_their_own_icons(data):
    icons = [a.icon for k in data.killers for a in k.addons if a.name == "Pocket Watch"]
    assert len(icons) == len(set(icons)) == 2


def test_renamed_general_perk_is_used_only_without_the_killer(data):
    everyone = {k.id for k in data.killers}
    with_cenobite = {p.name for p in data.available_perks(everyone)}
    without = {p.name for p in data.available_perks(everyone - {"cenobite"})}
    assert "Deadlock" in with_cenobite and "No Holds Barred" not in with_cenobite
    assert "No Holds Barred" in without and "Deadlock" not in without


def test_random_build(data):
    owned = {"nurse", "pig"}
    for _ in range(300):
        killer = random_killer(data, owned)
        build = random_build(data, owned, killer)
        assert killer.id in owned
        assert len({p.name for p in build.perks}) == 4
        assert {p.killer_id for p in build.perks} <= {"nurse", "pig", None}
        assert len(set(build.addons)) == 2 and set(build.addons) <= set(killer.addons)


# --- statistics ---


def test_summary_periods():
    matches = [
        Match(4, "nurse", ago(hours=1)),
        Match(1, None, ago(hours=23)),
        Match(3, "nurse", ago(days=3)),
        Match(0, "pig", ago(days=31)),
        Match(2, "pig", ago(days=181)),
    ]
    summaries = summarize(matches, now=NOW)
    assert [s.period for s in summaries] == [
        "Overall", "180 days", "30 days", "7 days", "24 hours", "Recent"
    ]
    assert [s.games for s in summaries] == [5, 4, 3, 3, 2, 2]
    overall, _, _, week, day, _ = summaries
    assert (overall.average, overall.median) == (2, 2)
    assert (week.games, week.median) == (3, 3)
    assert week.average == pytest.approx(8 / 3)
    assert (day.games, day.average, day.median) == (2, 2.5, 2.5)

    summaries = summarize(matches, "nurse", NOW)
    assert [s.games for s in summaries] == [2, 2, 2, 2, 1, 1]
    assert (summaries[0].average, summaries[0].kill_rate) == (3.5, 0.875)


def test_recent_starts_at_the_reset_but_never_covers_more_than_a_day():
    assert period_start(RECENT, NOW) == ago(hours=24)
    assert period_start(RECENT, NOW, ago(hours=2)) == ago(hours=2)
    assert period_start(RECENT, NOW, ago(days=3)) == ago(hours=24)
    assert period_start(DAY, NOW, ago(hours=2)) == ago(hours=24)
    assert period_start(OVERALL, NOW, ago(hours=2)) is None

    matches = [Match(4, None, ago(hours=3)), Match(1, None, ago(hours=1))]
    *_, day, recent = summarize(matches, now=NOW, recent_reset=ago(hours=2))
    assert (day.games, recent.games, recent.average) == (2, 1, 1)


def test_progress_ends_at_the_summary():
    kills = [4, 0, 3, 3, 1, 4]
    matches = [Match(k, None, ago(hours=len(kills) - i)) for i, k in enumerate(kills)]
    points = progress(reversed(matches))
    assert [p.kills for p in points] == kills
    assert [p.median for p in points] == [4, 2, 3, 3, 3, 3]
    assert points[1].average == 2
    overall = summarize(matches, now=NOW)[0]
    assert (points[-1].average, points[-1].median) == (overall.average, overall.median)
    assert [p.kills for p in progress(matches, ago(hours=2))] == [1, 4]
    assert progress([]) == []


def test_summary_without_games():
    for summary in summarize([], now=NOW):
        assert summary.games == 0
        assert summary.average is summary.median is summary.kill_rate is None


@pytest.mark.parametrize("kills", [-1, 5, 2.5, True, None])
def test_invalid_kills_are_rejected(kills):
    with pytest.raises(ValueError):
        Match(kills)


# --- win challenge ---


def test_challenge_until_every_killer_has_a_win():
    challenge = WinChallenge.start(["pig", "cenobite", "nurse", "houndmaster"])
    assert sorted(challenge.order) == ["cenobite", "houndmaster", "nurse", "pig"]
    assert not challenge.round_complete
    with pytest.raises(ValueError):
        challenge.advance()

    for killer, result in {"pig": WIN, "cenobite": WIN, "nurse": LOST, "houndmaster": LOST}.items():
        challenge.mark(killer, result)
    assert challenge.round_complete and not challenge.all_won
    challenge.advance()

    assert challenge.round == 2 and challenge.marks == {}
    assert sorted(challenge.order) == ["houndmaster", "nurse"]
    assert challenge.won == {"pig": 1, "cenobite": 1}
    with pytest.raises(ValueError):
        challenge.mark("pig", LOST)

    challenge.mark("nurse", WIN)
    challenge.mark("houndmaster", LOST)
    challenge.advance()
    challenge.mark("houndmaster", WIN)
    assert challenge.all_won
    challenge.advance()

    assert challenge.finished
    assert challenge.won == {"pig": 1, "cenobite": 1, "nurse": 2, "houndmaster": 3}


def test_mark_can_be_changed_and_cleared():
    challenge = WinChallenge.start(["pig"])
    challenge.mark("pig", LOST)
    challenge.mark("pig", WIN)
    assert challenge.wins == 1
    challenge.mark("pig", None)
    assert not challenge.round_complete


def test_rounds_are_shuffled():
    killers = [str(n) for n in range(45)]
    assert WinChallenge.start(killers).order != killers


def test_sync_with_owned_killers():
    challenge = WinChallenge.start(["pig", "nurse", "hag"])
    challenge.mark("pig", WIN)
    challenge.mark("nurse", LOST)
    challenge.mark("hag", LOST)
    challenge.advance()
    challenge.mark("nurse", LOST)
    challenge.sync(["hag", "oni"])  # pig and nurse switched off, oni added
    assert sorted(challenge.order) == ["hag", "oni"]
    assert challenge.marks == {} and challenge.won == {"pig": 1}


# --- storage ---


def test_userdata_survives_restart(tmp_path):
    user = UserData(tmp_path)
    user.add_match(Match(3, "nurse"))
    user.add_match(Match(0))
    user.set_owned("pig", False)
    user.challenge = WinChallenge.start(["nurse", "hag"])
    user.challenge.mark("hag", WIN)
    user.save_challenge()

    again = UserData(tmp_path)
    assert [(m.kills, m.killer_id) for m in again.matches] == [(3, "nurse"), (0, None)]
    assert again.not_owned == {"pig"}
    assert again.challenge == user.challenge
    assert again.warnings == []

    again.delete_match(again.matches[0].id)
    again.set_owned("pig", True)
    third = UserData(tmp_path)
    assert [m.kills for m in third.matches] == [0]
    assert third.not_owned == set()


def test_recent_reset_survives_restart(tmp_path):
    user = UserData(tmp_path)
    user.add_match(Match(4))
    user.reset_recent()
    user.add_match(Match(1))  # within the same second
    user.set_owned("pig", False)

    again = UserData(tmp_path)
    assert again.recent_reset == user.recent_reset and again.not_owned == {"pig"}
    assert again.matches == user.matches
    summaries = summarize(again.matches, recent_reset=again.recent_reset)
    assert [s.games for s in summaries] == [2, 2, 2, 2, 2, 1]


def test_settings_from_an_older_version(tmp_path):
    (tmp_path / "settings.json").write_text('{"not_owned": ["pig"]}', encoding="utf-8")
    user = UserData(tmp_path)
    assert (user.not_owned, user.recent_reset, user.warnings) == ({"pig"}, None, [])


@pytest.mark.parametrize("content", ["{broken", "[]", '{"matches": [{"kills": 9}]}', "null"])
def test_damaged_file_is_kept_as_backup(tmp_path, content):
    (tmp_path / "matches.json").write_text(content, encoding="utf-8")
    user = UserData(tmp_path)
    assert user.matches == []
    assert len(user.warnings) == 1
    [backup] = tmp_path.glob("matches.damaged-*.json")
    assert backup.read_text(encoding="utf-8") == content
    user.add_match(Match(2))
    assert len(json.loads((tmp_path / "matches.json").read_text())["matches"]) == 1
