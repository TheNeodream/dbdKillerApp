"""Kill statistics over all games and over several recent periods."""

from __future__ import annotations

import uuid
from bisect import insort
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from statistics import mean, median

MAX_KILLS = 4

PERIODS: tuple[tuple[str, timedelta | None], ...] = (
    ("Overall", None),
    ("180 days", timedelta(days=180)),
    ("30 days", timedelta(days=30)),
    ("7 days", timedelta(days=7)),
    ("24 hours", timedelta(hours=24)),
    ("Recent", timedelta(hours=24)),  # cut short by a reset, see period_start
)
OVERALL, WEEK, DAY, RECENT = "Overall", "7 days", "24 hours", "Recent"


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
            "time": self.time.isoformat(),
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


def period_start(
    period: str, now: datetime, recent_reset: datetime | None = None
) -> datetime | None:
    """When the period begins; None means it has no beginning.

    Recent covers the last 24 hours, but nothing from before the last reset."""
    length = dict(PERIODS)[period]
    if length is None:
        return None
    start = now - length
    if period == RECENT and recent_reset:
        return max(start, recent_reset)
    return start


def summarize(
    matches: Iterable[Match],
    killer_id: str | None = None,
    now: datetime | None = None,
    recent_reset: datetime | None = None,
) -> list[Summary]:
    """One summary per period; only games of `killer_id` when it is given."""
    now = now or datetime.now(timezone.utc)
    chosen = [m for m in matches if killer_id is None or m.killer_id == killer_id]
    result = []
    for label, _ in PERIODS:
        start = period_start(label, now, recent_reset)
        kills = [m.kills for m in chosen if start is None or m.time >= start]
        result.append(
            Summary(
                period=label,
                games=len(kills),
                average=mean(kills) if kills else None,
                median=median(kills) if kills else None,
            )
        )
    return result


@dataclass(frozen=True)
class Point:
    """One game and the statistics of the period up to and including it."""

    time: datetime
    kills: int
    average: float
    median: float


def progress(matches: Iterable[Match], start: datetime | None = None) -> list[Point]:
    """How the average and the median developed, from the oldest game to the newest."""
    chosen = sorted((m for m in matches if start is None or m.time >= start), key=lambda m: m.time)
    points, kills, total = [], [], 0
    for match in chosen:
        insort(kills, match.kills)
        total += match.kills
        middle = len(kills) // 2
        half = kills[middle] if len(kills) % 2 else (kills[middle - 1] + kills[middle]) / 2
        points.append(Point(match.time, match.kills, total / len(kills), half))
    return points
