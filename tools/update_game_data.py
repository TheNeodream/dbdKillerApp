"""Rebuild data/gamedata.json from the Dead by Daylight wiki.

Run this after a game patch that adds killers, perks or add-ons:

    python tools/update_game_data.py

Only facts are taken (names, rarity, which killer owns what, which image file
belongs to what). The images themselves are downloaded by download_images.py.
The file is written only if the result passes the sanity checks in `validate`.
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
import urllib.request
from datetime import date
from pathlib import Path

WIKI_RAW = "https://deadbydaylight.wiki.gg/index.php?title=Module:{}&action=raw"
OUTPUT = Path(__file__).resolve().parent.parent / "data" / "gamedata.json"

RARITIES = {1: "Common", 2: "Uncommon", 3: "Rare", 4: "Very Rare", 5: "Visceral"}

# A table row looks like:  ["Name"] = {killer = 4, rarity = 2, ...},
# The name can be in either kind of quotes, with backslash escapes.
ROW = re.compile(r"""^\s*\[(?P<q>["'])(?P<name>(?:\\.|(?!(?P=q)).)*)(?P=q)\]\s*=\s*\{(?P<body>.*)""")

# A row of the icon table: a file name, or the name of a row with the same icon.
ICON_ROW = re.compile(
    r"""^\s*\[(?P<q>["'])(?P<name>(?:\\.|(?!(?P=q)).)*)(?P=q)\]\s*=\s*"""
    r"""(?:"(?P<same_as>[^"]+)"|\{.*?iconFile = "(?P<file>[^"]+)")"""
)
IMAGE_NAME = re.compile(r"[\w'-][\w .'-]*\.png")  # nothing that could leave the folder


def fetch(module: str) -> list[str]:
    request = urllib.request.Request(
        WIKI_RAW.format(module), headers={"User-Agent": "game-data-updater/1.0"}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read().decode("utf-8").splitlines()


def table_lines(lines: list[str], header: str) -> list[str]:
    """Lines of the top-level Lua table that starts with `header`."""
    start = next((i for i, line in enumerate(lines) if line.startswith(header)), None)
    if start is None:
        raise SystemExit(f"The wiki data has changed: table '{header}' was not found.")
    rows = []
    for line in lines[start + 1 :]:
        if line.startswith("}"):
            break
        if line.strip() and not line.strip().startswith("--"):
            rows.append(line)
    return rows


def text_field(body: str, key: str) -> str | None:
    match = re.search(rf'\b{key} = "((?:[^"\\]|\\.)*)"', body)
    return unescape(match[1]) if match else None


def int_field(body: str, key: str) -> int | None:
    match = re.search(rf"\b{key} = (\d+)", body)
    return int(match[1]) if match else None


def has_flag(body: str, key: str) -> bool:
    return re.search(rf"\b{key} = true", body) is not None


def unescape(text: str) -> str:
    return re.sub(r"\\(.)", r"\1", text)


def plain(text: str) -> str:
    """Without accents: 'Onryō' -> 'Onryo'."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def make_id(name: str) -> str:
    """'Ghost Face' -> 'ghost_face'. Also the portrait file name."""
    return re.sub(r"[^a-z0-9]+", "_", plain(name).lower()).strip("_")


def portrait_file(number: int, name: str) -> str:
    return f"K{number:02}_The{re.sub(r'[^A-Za-z0-9]', '', plain(name))}_Portrait.png"


def read_icons(lines: list[str]) -> dict[str, str]:
    """Image file of every perk and add-on, by its name on the wiki."""
    rows = {unescape(m["name"]): m for m in map(ICON_ROW.match, lines) if m}
    icons = {}
    for name, row in rows.items():
        if row["same_as"]:
            row = rows.get(row["same_as"])
        if row and row["file"]:
            file = row["file"].replace(" ", "_")
            icons[name] = file[0].upper() + file[1:]  # the wiki treats both the same
    return icons


def build(killer_lines: list[str], loadout_lines: list[str], icons: dict[str, str]) -> dict:
    killers: dict[int, dict] = {}
    for line in table_lines(killer_lines, "killers = {"):
        number, name = int_field(line, "id"), text_field(line, "name")
        if number is None or name is None:
            continue
        killers[number] = {
            "id": make_id(name),
            "name": name,
            "real_name": text_field(line, "shortName") or text_field(line, "realName") or "",
            "portrait": portrait_file(number, name),
            "perks": [],
            "addons": [],
        }

    # The wiki writes "Pocket Watch (Spencer's Last Breath)" when two killers have
    # an add-on of the same name. The part in brackets is not in the game.
    rows = [ROW.match(line) for line in table_lines(loadout_lines, "p.powers = {")]
    power_suffixes = tuple(f" ({unescape(row['name'])})" for row in rows if row)

    for line in table_lines(loadout_lines, "p.addons = {"):
        row = ROW.match(line)
        if not row:
            continue
        body = row["body"]
        killer = killers.get(int_field(body, "killer"))
        rarity = RARITIES.get(int_field(body, "rarity"))
        gone = any(has_flag(body, flag) for flag in ("unused", "decom", "retired"))
        if killer and rarity and not gone:
            name = unescape(row["name"])
            for suffix in power_suffixes:
                name = name.removesuffix(suffix)
            icon = icons.get(unescape(row["name"]))
            killer["addons"].append({"name": name, "rarity": rarity, "icon": icon})

    general_perks = []
    for line in table_lines(loadout_lines, "p.perks = {"):
        row = ROW.match(line)
        if not row or text_field(row["body"].replace("'", '"'), "charType") != "K":
            continue
        body, name = row["body"], unescape(row["name"])
        if has_flag(body, "unused"):
            continue
        owner = killers.get(int_field(body, "character"))
        if owner:
            level = int_field(body, "level") or 0
            owner["perks"].append((level, name, icons.get(name)))
            continue
        # Perks of killers whose licence expired: players who own the killer keep
        # the original perk, everybody else has it as a general perk under a new name.
        former = killers.get(int_field(body, "formerCharacter"))
        perk = {"name": name, "icon": icons.get(name)}
        if former:
            perk["replaces"] = {"killer": former["id"], "perk": text_field(body, "formerName")}
        general_perks.append(perk)

    order = list(RARITIES.values())
    for killer in killers.values():
        killer["perks"] = [{"name": n, "icon": icon} for _, n, icon in sorted(killer["perks"])]
        killer["addons"].sort(key=lambda a: (order.index(a["rarity"]), a["name"].lower()))
    general_perks.sort(key=lambda p: p["name"].lower())

    return {
        "source": "https://deadbydaylight.wiki.gg",
        "updated": date.today().isoformat(),
        "killers": [killers[number] for number in sorted(killers)],
        "general_perks": general_perks,
    }


def image_files(data: dict) -> list[tuple[str, str | None]]:
    """Name and icon file of every perk and add-on."""
    items = [item for k in data["killers"] for item in (*k["perks"], *k["addons"])]
    return [(item["name"], item["icon"]) for item in (*items, *data["general_perks"])]


def validate(data: dict) -> list[str]:
    problems = []
    ids = [k["id"] for k in data["killers"]]
    if len(ids) < 45:
        problems.append(f"only {len(ids)} killers found")
    if len(set(ids)) != len(ids):
        problems.append("two killers share the same id")
    perks_by_killer = {k["id"]: [p["name"] for p in k["perks"]] for k in data["killers"]}
    for killer in data["killers"]:
        if len(killer["perks"]) != 3:
            problems.append(f"{killer['name']} has {len(killer['perks'])} perks instead of 3")
        if len(killer["addons"]) < 15:
            problems.append(f"{killer['name']} has only {len(killer['addons'])} add-ons")
    for perk in data["general_perks"]:
        old = perk.get("replaces")
        if old and old["perk"] not in perks_by_killer[old["killer"]]:
            problems.append(f"{perk['name']} replaces an unknown perk {old['perk']!r}")
    for name, file in image_files(data):
        if not file or not IMAGE_NAME.fullmatch(file):
            problems.append(f"{name} has no usable image file ({file!r})")
    return problems


def main() -> int:
    icons = read_icons(fetch("Datatable/Icons"))
    data = build(fetch("Datatable"), fetch("Datatable/Loadout"), icons)
    problems = validate(data)
    if problems:
        print("Nothing was written, the downloaded data looks wrong:")
        for problem in problems:
            print(" -", problem)
        return 1
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    addons = sum(len(k["addons"]) for k in data["killers"])
    perks = sum(len(k["perks"]) for k in data["killers"])
    print(
        f"{len(data['killers'])} killers, {perks} killer perks, "
        f"{len(data['general_perks'])} general perks, {addons} add-ons -> {OUTPUT}"
    )
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
