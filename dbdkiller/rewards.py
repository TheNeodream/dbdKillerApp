"""What viewers request on Twitch: a chosen killer or a random game."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from difflib import get_close_matches

from .gamedata import GameData, Killer
from .randomizer import Build

MAX_TEXT = 40  # longer viewer texts are shortened on the stream

# Names viewers use besides the killer's name and real name from the game data.
ALIASES = {
    "trapper": ["evan"],
    "wraith": ["philip", "bing bong"],
    "hillbilly": ["billy"],
    "nurse": ["sally"],
    "shape": ["michael", "myers", "mikey"],
    "hag": ["lisa"],
    "doctor": ["doc", "herman"],
    "cannibal": ["bubba", "leatherface"],
    "nightmare": ["freddy", "krueger"],
    "pig": ["amanda", "piggy"],
    "clown": ["kenneth"],
    "spirit": ["rin"],
    "legion": ["frank", "julie", "susie", "joey"],
    "ghost_face": ["ghosty", "danny"],
    "demogorgon": ["demo", "demodog"],
    "oni": ["kazan"],
    "deathslinger": ["slinger", "caleb"],
    "executioner": ["pyramid", "ph"],
    "blight": ["talbot"],
    "twins": ["twin", "victor", "charlotte"],
    "trickster": ["ji woon"],
    "nemesis": ["nemi", "nemmy"],
    "cenobite": ["pinhead"],
    "artist": ["carmina"],
    "onryo": ["sadako", "samara", "ringu"],
    "mastermind": ["wesker"],
    "knight": ["tarhos"],
    "skull_merchant": ["skully", "adriana"],
    "singularity": ["hux"],
    "xenomorph": ["xeno", "alien"],
    "good_guy": ["chucky"],
    "houndmaster": ["portia"],
    "ghoul": ["kaneki"],
    "animatronic": ["springtrap", "afton", "fnaf"],
    "first": ["henry"],
    "slasher": ["jason", "voorhees"],
    "terrifier": ["art"],
}


@dataclass(frozen=True)
class GameRequest:
    user: str
    text: str = ""  # what the viewer typed
    killer: Killer | None = None  # None = the text was not recognized
    build: Build | None = None  # only for random games

    @property
    def headline(self) -> str:
        if self.build:
            return f"@{self.user} requested a RANDOM game"
        wanted = self.killer.name if self.killer else _shorten(self.text)
        return f"@{self.user} requested a game" + (f" as {wanted}" if wanted else "")


def find_killer(data: GameData, text: str) -> Killer | None:
    """The one killer named in a viewer's text, forgiving small typos."""
    words = _plain(text)
    if not words:
        return None
    names: dict[str, Killer] = {}
    for killer in data.killers:
        for name in (killer.name, killer.real_name, *ALIASES.get(killer.id, ())):
            if plain := _plain(name):
                names[plain] = names[plain.replace(" ", "")] = killer
    if words in names:
        return names[words]

    found = [name for name in names if _contains(words, name)]
    # "Art the Clown" also contains "Clown": only the longest name counts.
    found = [n for n in found if not any(n != other and _contains(other, n) for other in found)]
    killers = {names[name].id for name in found}
    if killers:
        return names[found[0]] if len(killers) == 1 else None

    close = get_close_matches(words.removeprefix("the "), names, n=1, cutoff=0.8)
    return names[close[0]] if close else None


def _plain(text: str) -> str:
    """Lowercase words without accents and punctuation."""
    letters = unicodedata.normalize("NFKD", text.casefold())
    letters = "".join(c for c in letters if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", letters))


def _contains(text: str, name: str) -> bool:
    return f" {name} " in f" {text} "


def _shorten(text: str) -> str:
    text = " ".join("".join(c if c.isprintable() else " " for c in text).split())
    return text if len(text) <= MAX_TEXT else text[: MAX_TEXT - 1].rstrip() + "…"
