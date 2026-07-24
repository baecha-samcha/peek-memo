from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class DockSide(str, Enum):
    LEFT = "left"
    RIGHT = "right"


class CollapseStrategy(str, Enum):
    AUTO = "auto"
    MOVE = "move"
    RESIZE = "resize"


class PanelState(str, Enum):
    COLLAPSED = "collapsed"
    EXPANDING = "expanding"
    EXPANDED = "expanded"
    COLLAPSING = "collapsing"
    DRAGGING = "dragging"


class ThemeMode(str, Enum):
    SYSTEM = "system"
    LIGHT = "light"
    DARK = "dark"


class SortMode(str, Enum):
    MODIFIED = "modified"
    CREATED = "created"
    TITLE = "title"


@dataclass(slots=True)
class ChecklistItem:
    id: int | None = None
    note_id: int | None = None
    text: str = ""
    completed: bool = False
    position: int = 0


@dataclass(slots=True)
class Note:
    id: int | None = None
    uuid: str = field(default_factory=lambda: str(uuid4()))
    title: str = ""
    body: str = ""
    mode: str = "text"
    color: str = "yellow"
    pinned: bool = False
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    checklist: list[ChecklistItem] = field(default_factory=list)


@dataclass(slots=True)
class AppSettings:
    dock_side: DockSide = DockSide.RIGHT
    reveal_width: int = 20
    panel_width: int = 300
    panel_height: int = 420
    hide_delay_ms: int = 700
    animation_ms: int = 180
    auto_hide: bool = True
    always_on_top: bool = True
    opacity: int = 100
    theme: ThemeMode = ThemeMode.SYSTEM
    collapse_strategy: CollapseStrategy = CollapseStrategy.AUTO
    open_last_note: bool = True
    pin_first: bool = True
    sort_mode: SortMode = SortMode.MODIFIED
    last_note_id: int | None = None
    last_view: str = "list"
    screen_name: str = ""
    dock_y: int = 80
    autostart: bool = False

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        for key in ("dock_side", "theme", "collapse_strategy", "sort_mode"):
            data[key] = getattr(self, key).value
        return data


_RANGES = {
    "reveal_width": (10, 50),
    "panel_width": (260, 600),
    "panel_height": (320, 900),
    "hide_delay_ms": (100, 5000),
    "animation_ms": (0, 1000),
    "opacity": (40, 100),
    "dock_y": (-100000, 100000),
}
_BOOLS = {"auto_hide", "always_on_top", "open_last_note", "pin_first", "autostart"}
_ENUMS = {
    "dock_side": DockSide,
    "theme": ThemeMode,
    "collapse_strategy": CollapseStrategy,
    "sort_mode": SortMode,
}


def parse_settings(raw: dict[str, Any]) -> tuple[AppSettings, list[str]]:
    """Parse settings independently, replacing only invalid entries."""
    defaults = AppSettings()
    values = {name: getattr(defaults, name) for name in defaults.__dataclass_fields__}
    warnings: list[str] = []
    for key, value in raw.items():
        if key not in values:
            continue
        try:
            if key in _ENUMS:
                values[key] = _ENUMS[key](value)
            elif key in _BOOLS:
                if not isinstance(value, bool):
                    raise ValueError
                values[key] = value
            elif key in _RANGES:
                if isinstance(value, bool) or not isinstance(value, int):
                    raise ValueError
                lo, hi = _RANGES[key]
                if not lo <= value <= hi:
                    raise ValueError
                values[key] = value
            elif key == "last_note_id":
                if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 1):
                    raise ValueError
                values[key] = value
            elif key == "last_view":
                if value not in {"list", "editor"}:
                    raise ValueError
                values[key] = value
            elif key == "screen_name":
                if not isinstance(value, str) or len(value) > 300:
                    raise ValueError
                values[key] = value
            else:
                values[key] = value
        except (TypeError, ValueError):
            warnings.append(f"{key}: 잘못된 값을 기본값으로 복구했습니다.")
    return AppSettings(**values), warnings
