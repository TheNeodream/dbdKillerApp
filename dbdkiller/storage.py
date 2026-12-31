"""Everything the user creates, saved as JSON files in the userdata folder."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .stats import Match
from .twitch import Login, TwitchSettings
from .winchallenge import WinChallenge

LOGIN_FILE = "twitch_login.json"  # works like a password, never share it


class UserData:
    def __init__(self, folder: Path):
        self.folder = folder
        self.warnings: list[str] = []  # problems found while loading, for the UI to show
        folder.mkdir(parents=True, exist_ok=True)

        self.matches: list[Match] = self._load(
            "matches.json", lambda raw: [Match.from_json(m) for m in raw["matches"]], []
        )
        self.not_owned: set[str]
        self.recent_reset: datetime | None  # games before this don't count as Recent
        self.not_owned, self.recent_reset = self._load(
            "settings.json", _parse_settings, (set(), None)
        )
        self.challenge: WinChallenge | None = self._load(
            "win_challenge.json", WinChallenge.from_json, None
        )
        self.twitch: TwitchSettings = self._load(
            "twitch.json", TwitchSettings.from_json, TwitchSettings()
        )
        self.twitch_login: Login | None = self._load(LOGIN_FILE, Login.from_json, None)

    def add_match(self, match: Match) -> None:
        self._save_matches([*self.matches, match])

    def delete_match(self, match_id: str) -> None:
        self._save_matches([m for m in self.matches if m.id != match_id])

    def delete_all_matches(self) -> None:
        self._save_matches([])

    def set_owned(self, killer_id: str, owned: bool) -> None:
        not_owned = self.not_owned - {killer_id} if owned else self.not_owned | {killer_id}
        self._save_settings(not_owned, self.recent_reset)

    def reset_recent(self) -> None:
        self._save_settings(self.not_owned, datetime.now(timezone.utc))

    def save_challenge(self) -> None:
        if self.challenge:
            self._save("win_challenge.json", self.challenge.to_json())

    def save_twitch(self, settings: TwitchSettings) -> None:
        self._save("twitch.json", settings.to_json())
        self.twitch = settings

    def save_twitch_login(self, login: Login | None) -> None:
        """Has its own file, because it is saved from the Twitch thread."""
        self.twitch_login = login
        if login:
            self._save(LOGIN_FILE, login.to_json())
        else:
            (self.folder / LOGIN_FILE).unlink(missing_ok=True)

    def _save_settings(self, not_owned: set[str], recent_reset: datetime | None) -> None:
        content = {
            "not_owned": sorted(not_owned),
            "recent_reset": recent_reset.isoformat() if recent_reset else None,
        }
        self._save("settings.json", content)
        self.not_owned, self.recent_reset = not_owned, recent_reset

    def _save_matches(self, matches: list[Match]) -> None:
        # Memory changes only after the file is safely written, so they never disagree.
        self._save("matches.json", {"matches": [m.to_json() for m in matches]})
        self.matches = matches

    def _save(self, name: str, content: Any) -> None:
        """Write to a temporary file first, so a crash cannot leave half a file."""
        temporary = self.folder / f"{name}.tmp"
        temporary.write_text(
            json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        os.replace(temporary, self.folder / name)

    def _load[T](self, name: str, parse: Callable[[Any], T], default: T) -> T:
        path = self.folder / name
        if not path.exists():
            return default
        try:
            return parse(json.loads(path.read_text(encoding="utf-8")))
        except (ValueError, KeyError, TypeError, AttributeError):
            # Keep the damaged file: it may still be possible to repair it by hand.
            backup = path.with_name(f"{path.stem}.damaged-{datetime.now():%Y%m%d-%H%M%S}.json")
            path.replace(backup)
            self.warnings.append(
                f"{name} could not be read, so the app started without it. "
                f"The original was kept as {backup.name}."
            )
            return default


def _parse_settings(raw: Any) -> tuple[set[str], datetime | None]:
    reset = raw.get("recent_reset")  # missing in files from older versions
    reset = datetime.fromisoformat(reset) if reset else None
    if reset and reset.tzinfo is None:
        raise ValueError("reset time needs a time zone")
    return {str(k) for k in raw["not_owned"]}, reset
