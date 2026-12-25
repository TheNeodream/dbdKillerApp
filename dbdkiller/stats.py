"""Kill statistics over all games, the last 7 days and the last 24 hours."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from statistics import mean, median

MAX_KILLS = 4

PERIODS: tuple[tuple[str, timedelta | None], ...] = (
    ("Overall", None),
    ("Last 7 days", timedelta(days=7)),
    ("Last 24 hours", timedelta(hours=24)),
)


@dataclass(frozen=True)
class Match:
    kills: int
    killer_id: str | None = None
    time: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    id: str = field(default_factory=lambda: uuid.uuid4().hex)

    def __post_init__(self):
        if isinstance(self.kills, bool) or self.kills not in range(MAX_KILLS + 1):
            raise ValueError(f"kills must be 0 to {MAX_KILLS}, got {self.kills!r}")
        if self.time.tzinfo is None:
            raise ValueError("match time needs a time zone")

    def to_json(self) -> dict:
        return {
            "id": self.id,
            "time": self.time.isoformat(timespec="seconds"),
            "kills": self.kills,
            "killer": self.killer_id,
        }

    @classmethod
    def from_json(cls, raw: dict) -> Match:
        return cls(
            kills=raw["kills"],
            killer_id=raw["killer"],
            time=datetime.fromisoformat(raw["time"]),
            id=raw["id"],
        )


@dataclass(frozen=True)
class Summary:
    period: str
    games: int
    average: float | None  # None when there are no games
    median: float | None

    @property
    def kill_rate(self) -> float | None:
        """Share of survivors killed, 0.0 to 1.0."""
        return None if self.average is None else self.average / MAX_KILLS


def summarize(
    matches: Iterable[Match], killer_id: str | None = None, now: datetime | None = None
) -> list[Summary]:
    """One summary per period; only games of `killer_id` when it is given."""
    now = now or datetime.now(timezone.utc)
    chosen = [m for m in matches if killer_id is None or m.killer_id == killer_id]
    result = []
    for label, length in PERIODS:
        kills = [m.kills for m in chosen if length is None or m.time >= now - length]
        result.append(
            Summary(
                period=label,
                games=len(kills),
                average=mean(kills) if kills else None,
                median=median(kills) if kills else None,
            )
        )
    return result
