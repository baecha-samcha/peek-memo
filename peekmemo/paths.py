from __future__ import annotations

import os
import sys
from pathlib import Path


def _platform_dir(kind: str) -> Path:
    try:
        from platformdirs import user_config_path, user_data_path, user_state_path

        fn = {"data": user_data_path, "state": user_state_path, "config": user_config_path}[kind]
        return Path(fn("peekmemo", appauthor=False))
    except ImportError:
        home = Path.home()
        if sys.platform == "win32":
            base = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
            return base / "peekmemo"
        defaults = {"data": home / ".local/share", "state": home / ".local/state", "config": home / ".config"}
        return defaults[kind] / "peekmemo"


def data_dir() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME", _platform_dir("data").parent)) / "peekmemo" if os.environ.get("XDG_DATA_HOME") else _platform_dir("data")


def state_dir() -> Path:
    return Path(os.environ.get("XDG_STATE_HOME", _platform_dir("state").parent)) / "peekmemo" if os.environ.get("XDG_STATE_HOME") else _platform_dir("state")


def config_dir() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME", _platform_dir("config").parent)) / "peekmemo" if os.environ.get("XDG_CONFIG_HOME") else _platform_dir("config")


def database_path() -> Path:
    return data_dir() / "peekmemo.db"


def log_path() -> Path:
    return state_dir() / "peekmemo.log"


def resource_path(relative: str | Path) -> Path:
    """Resolve a packaged resource in source and PyInstaller executions."""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "peekmemo"
    else:
        base = Path(__file__).resolve().parent
    return base / Path(relative)
