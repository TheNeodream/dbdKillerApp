"""Win challenge: get a win with every killer, round by round.

Each round lists the killers that still need a win in random order. Once all of
them are marked, the lost ones go to the next round, until nobody is left.
"""

from __future__ import annotations

import random
from collections.abc import Collection
from dataclasses import dataclass, field

WIN = "win"
LOST = "lost"


@dataclass
class WinChallenge:
    order: list[str]  # killers of the current round
    round: int = 1
    marks: dict[str, str] = field(default_factory=dict)  # current round only
    won: dict[str, int] = field(default_factory=dict)  # earlier rounds: killer -> round
    finished: bool = False

    @classmethod
    def start(cls, killers: Collection[str]) -> WinChallenge:
        return cls(order=_shuffled(killers))

    def mark(self, killer_id: str, result: str | None) -> None:
        """Set WIN or LOST for a killer of this round, or None to clear it."""
        if self.finished or killer_id not in self.order:
            raise ValueError(f"{killer_id} is not in the current round")
        if result is None:
            self.marks.pop(killer_id, None)
        elif result in (WIN, LOST):
            self.marks[killer_id] = result
        else:
            raise ValueError(f"unknown result {result!r}")

    @property
    def round_complete(self) -> bool:
        return all(k in self.marks for k in self.order)

    @property
    def all_won(self) -> bool:
        return all(self.marks.get(k) == WIN for k in self.order)

    @property
    def total(self) -> int:
        return len(self.order) + len(self.won)

    @property
    def wins(self) -> int:
        return len(self.won) + sum(result == WIN for result in self.marks.values())

    def advance(self) -> None:
        """Close the round: start the next one, or finish when every killer has a win."""
        if self.finished or not self.round_complete:
            raise ValueError("the current round is not complete")
        lost = [k for k in self.order if self.marks[k] == LOST]
        for killer_id in self.order:
            if self.marks[killer_id] == WIN:
                self.won[killer_id] = self.round
        self.marks = {}
        self.order = _shuffled(lost)
        if lost:
            self.round += 1
        else:
            self.finished = True

    def sync(self, owned: Collection[str]) -> None:
        """Follow changes in owned killers. Earlier wins and a finished run stay."""
        if self.finished:
            return
        self.order = [k for k in self.order if k in owned]
        self.order += [k for k in owned if k not in self.order and k not in self.won]
        self.marks = {k: result for k, result in self.marks.items() if k in self.order}

    def to_json(self) -> dict:
        return {
            "round": self.round,
            "order": self.order,
            "marks": self.marks,
            "won": self.won,
            "finished": self.finished,
        }

    @classmethod
    def from_json(cls, raw: dict) -> WinChallenge:
        return cls(
            order=list(raw["order"]),
            round=int(raw["round"]),
            marks=dict(raw["marks"]),
            won={k: int(n) for k, n in raw["won"].items()},
            finished=bool(raw["finished"]),
        )


def _shuffled(items: Collection[str]) -> list[str]:
    return random.sample(list(items), len(items))
