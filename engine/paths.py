"""Where things live, both when run from source and when packaged."""
import os
import sys
from pathlib import Path

from . import APP_NAME

FROZEN = getattr(sys, "frozen", False)
APP_DIR = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parent.parent
UI_DIR = (Path(getattr(sys, "_MEIPASS", APP_DIR)) / "ui").resolve()

# DAWN_DATA is for trying things out without touching the real list.
DATA_DIR = Path(os.environ.get("DAWN_DATA") or Path(os.environ.get("LOCALAPPDATA") or Path.home()) / APP_NAME)
LIST_FILE = DATA_DIR / "programs.json"
DOWNLOADS = DATA_DIR / "downloads"
UPDATE = DATA_DIR / "update"  # a newer Dawn
