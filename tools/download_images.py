"""Download killer portraits and perk/add-on icons listed in data/gamedata.json.

    python tools/download_images.py

Files that already exist are kept, so your own portraits are never replaced and
an interrupted download continues where it stopped. The images belong to the
makers of the game: they are for personal use and git ignores both folders.
"""

from __future__ import annotations

import json
import struct
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WIKI = "https://deadbydaylight.wiki.gg/"
HEADERS = {"User-Agent": "game-data-updater/1.0"}
BATCH = 50  # most files the wiki describes in one request
PORTRAIT_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")


def get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=60) as r:
        return r.read()


def wanted_files(data: dict) -> dict[Path, str]:
    """Local path -> file name on the wiki, only for images that are not here yet."""
    portraits, icons = ROOT / "portraits", ROOT / "icons"
    wanted = {}
    for killer in data["killers"]:
        if not any((portraits / f"{killer['id']}{ext}").exists() for ext in PORTRAIT_EXTENSIONS):
            wanted[portraits / f"{killer['id']}.png"] = killer["portrait"]
        for item in (*killer["perks"], *killer["addons"]):
            wanted[icons / item["icon"]] = item["icon"]
    for perk in data["general_perks"]:
        wanted[icons / perk["icon"]] = perk["icon"]
    return {path: file for path, file in wanted.items() if not path.exists()}


def describe(files: list[str]) -> dict[str, dict]:
    """Address and dimensions of each file, as the wiki reports them."""
    found = {}
    for start in range(0, len(files), BATCH):
        query = {
            "action": "query",
            "titles": "|".join(f"File:{name}" for name in files[start : start + BATCH]),
            "prop": "imageinfo",
            "iiprop": "url|size",
            "redirects": 1,
            "format": "json",
            "formatversion": 2,
        }
        answer = json.loads(get(f"{WIKI}api.php?{urllib.parse.urlencode(query)}"))["query"]
        renamed = {
            step["to"]: step["from"]
            for step in (*answer.get("redirects", []), *answer.get("normalized", []))
        }
        for page in answer["pages"]:
            if "imageinfo" not in page:
                continue
            title = page["title"]
            while title in renamed:
                title = renamed[title]
            found[title.removeprefix("File:")] = page["imageinfo"][0]
    return found


def check_png(content: bytes, width: int, height: int) -> None:
    # The server recompresses images, so their size and checksum differ from the original.
    if not content.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("not a PNG image")
    if not content.endswith(b"IEND\xaeB`\x82"):
        raise ValueError("the image is incomplete")
    if struct.unpack(">II", content[16:24]) != (width, height):
        raise ValueError("the image has different dimensions than the wiki says")


def download(path: Path, info: dict) -> None:
    if not info["url"].startswith(WIKI):
        raise ValueError(f"unexpected address {info['url']}")
    content = get(info["url"])
    check_png(content, info["width"], info["height"])
    path.parent.mkdir(exist_ok=True)
    temporary = path.with_suffix(".part")
    temporary.write_bytes(content)
    temporary.replace(path)


def main() -> int:
    data = json.loads((ROOT / "data" / "gamedata.json").read_text(encoding="utf-8"))
    wanted = wanted_files(data)
    if not wanted:
        print("All images are already here.")
        return 0
    info = describe(sorted(set(wanted.values())))
    missing = [file for file in wanted.values() if file not in info]
    jobs = {path: info[file] for path, file in wanted.items() if file in info}
    megabytes = sum(i["size"] for i in jobs.values()) / 1e6
    print(f"Downloading {len(jobs)} images, up to {megabytes:.0f} MB")

    failed = []
    with ThreadPoolExecutor(4) as pool:  # few at a time, to be gentle to the wiki
        results = {path: pool.submit(download, path, i) for path, i in jobs.items()}
        for count, (path, result) in enumerate(results.items(), start=1):
            if error := result.exception():
                failed.append(f"{path.name}: {error}")
            if count % 100 == 0 or count == len(results):
                print(f"  {count} of {len(results)}", flush=True)

    for file in missing:
        print("Not on the wiki:", file)
    for line in failed[:10]:
        print("Failed:", line)
    if failed:
        print(f"{len(failed)} images failed. Run this again to retry them.")
    return 1 if missing or failed else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
