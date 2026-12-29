"""Application paths and constants."""

from __future__ import annotations

import os
import sys
from pathlib import Path

VERSION = "1.0.0"
FROZEN = bool(getattr(sys, "frozen", False))

if FROZEN:
    # PyInstaller onedir: read-only assets live in _internal (_MEIPASS), writable data next to the exe.
    BACKEND_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    PROJECT_ROOT = BACKEND_DIR
    _DEFAULT_DATA_DIR = Path(sys.executable).resolve().parent / "data"
else:
    BACKEND_DIR = Path(__file__).resolve().parents[1]
    PROJECT_ROOT = BACKEND_DIR.parent
    _DEFAULT_DATA_DIR = PROJECT_ROOT / "data"


def _data_dir() -> Path:
    value = os.environ.get("JARVIS_DATA_DIR")
    path = Path(value).expanduser().resolve() if value else _DEFAULT_DATA_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path


DATA_DIR = _data_dir()
MODEL_DIR = BACKEND_DIR / "models"
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"

DB_PATH = DATA_DIR / "jarvis.db"
SNAPSHOT_DIR = DATA_DIR / "snapshots"
TTS_DIR = DATA_DIR / "tts"
SECRET_KEY_PATH = DATA_DIR / ".secret.key"

for _directory in (SNAPSHOT_DIR, TTS_DIR):
    _directory.mkdir(parents=True, exist_ok=True)


def env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}
