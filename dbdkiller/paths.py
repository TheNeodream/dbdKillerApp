"""Where the app finds its folders, both from source and as a built .exe."""

import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)

# The folder with the .exe, or the project folder when run from source.
ROOT = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parent.parent

USERDATA = ROOT / "userdata"
PORTRAITS = ROOT / "portraits"
ICONS = ROOT / "icons"


def gamedata_file() -> Path:
    """The project's own data file wins, so new game data works without a rebuild."""
    local = ROOT / "data" / "gamedata.json"
    if FROZEN and not local.exists():
        return Path(sys._MEIPASS) / "data" / "gamedata.json"
    return local


def asset(name: str) -> Path:
    base = Path(sys._MEIPASS) if FROZEN else ROOT
    return base / "assets" / name
