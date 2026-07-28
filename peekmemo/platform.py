from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

from .paths import config_dir


def autostart_path() -> Path:
    return config_dir().parent / "autostart" / "peekmemo.desktop"


def executable_command() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable]
    return [sys.executable, str(Path(sys.argv[0]).resolve())]


def _desktop_exec_quote(argument: str) -> str:
    """Quote one Desktop Entry Exec argument (this is not shell syntax)."""
    escaped = argument.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$")
    return f'"{escaped}"'


def set_autostart(enabled: bool) -> None:
    if sys.platform == "win32":
        raise OSError("Windows 자동 실행은 지원하지 않습니다. 시작프로그램 폴더를 사용하세요.")
    path = autostart_path()
    if not enabled:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    quoted = " ".join(_desktop_exec_quote(part) for part in executable_command())
    content = f"[Desktop Entry]\nType=Application\nName=PeekMemo\nExec={quoted}\nTerminal=false\nX-GNOME-Autostart-enabled=true\n"
    fd, temporary = tempfile.mkstemp(prefix="peekmemo-", dir=path.parent, text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
