"""Killers, perks and add-ons loaded from data/gamedata.json."""

from __future__ import annotations

import json
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Addon:
    name: str
    rarity: str
    icon: str  # file name in the icons folder


@dataclass(frozen=True)
class Perk:
    name: str
    icon: str
    killer_id: str | None = None  # None = general perk, available to everyone


@dataclass(frozen=True)
class GeneralPerk:
    """A perk every player has.

    When a licence expires, the killer's perks get a renamed general copy.
    Owners of that killer (`replaces_killer`) still see the original instead.
    """

    perk: Perk
    replaces_killer: str | None = None


@dataclass(frozen=True)
class Killer:
    id: str
    name: str
    real_name: str
    perks: tuple[Perk, ...]
    addons: tuple[Addon, ...]


@dataclass(frozen=True)
class GameData:
    killers: tuple[Killer, ...]
    general_perks: tuple[GeneralPerk, ...]

    def killer(self, killer_id: str | None) -> Killer | None:
        return next((k for k in self.killers if k.id == killer_id), None)

    def available_perks(self, owned: Collection[str]) -> list[Perk]:
        """Every killer perk a player with these killers can equip, without duplicates."""
        perks = [perk for k in self.killers if k.id in owned for perk in k.perks]
        perks += [p.perk for p in self.general_perks if p.replaces_killer not in owned]
        return perks


def load_gamedata(path: Path) -> GameData:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return GameData(
        killers=tuple(
            Killer(
                id=k["id"],
                name=k["name"],
                real_name=k["real_name"],
                perks=tuple(Perk(p["name"], p["icon"], k["id"]) for p in k["perks"]),
                addons=tuple(Addon(a["name"], a["rarity"], a["icon"]) for a in k["addons"]),
            )
            for k in raw["killers"]
        ),
        general_perks=tuple(
            GeneralPerk(Perk(p["name"], p["icon"]), p.get("replaces", {}).get("killer"))
            for p in raw["general_perks"]
        ),
    )
