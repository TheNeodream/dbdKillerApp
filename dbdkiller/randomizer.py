"""Random perk challenge: a killer with 4 random perks and 2 random add-ons."""

from __future__ import annotations

import random
from collections.abc import Collection
from dataclasses import dataclass

from .gamedata import Addon, GameData, Killer, Perk

PERK_SLOTS = 4
ADDON_SLOTS = 2


@dataclass(frozen=True)
class Build:
    killer: Killer
    perks: tuple[Perk, ...]
    addons: tuple[Addon, ...]


def random_killer(data: GameData, owned: Collection[str]) -> Killer:
    return random.choice([k for k in data.killers if k.id in owned])


def random_build(data: GameData, owned: Collection[str], killer: Killer) -> Build:
    pool = data.available_perks(owned)
    return Build(
        killer=killer,
        perks=tuple(random.sample(pool, PERK_SLOTS)),
        addons=tuple(random.sample(killer.addons, ADDON_SLOTS)),
    )
