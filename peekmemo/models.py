from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import UUID, uuid4


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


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


class NoteMode(str, Enum):
    TEXT = "text"
    CHECKLIST = "checklist"


class NoteColor(str, Enum):
    YELLOW = "yellow"
    ROSE = "rose"
    MINT = "mint"
    BLUE = "blue"
    VIOLET = "violet"
    GRAY = "gray"


NOTE_COLOR_NAMES: dict[NoteColor, str] = {
    NoteColor.YELLOW: "노랑",
    NoteColor.ROSE: "장미",
    NoteColor.MINT: "민트",
    NoteColor.BLUE: "파랑",
    NoteColor.VIOLET: "보라",
    NoteColor.GRAY: "회색",
}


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
    mode: NoteMode | str = NoteMode.TEXT
    color: NoteColor | str = NoteColor.YELLOW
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
    """Parse each setting independently and recover only invalid entries."""
    defaults = AppSettings()
    values = {name: getattr(defaults, name) for name in defaults.__dataclass_fields__}
    warnings: list[str] = []
    if not isinstance(raw, dict):
        return defaults, ["설정 전체가 손상되어 기본값으로 복구했습니다."]
    for key, value in raw.items():
        if key not in values:
            continue
        try:
            if key in _ENUMS:
                if not isinstance(value, (str, _ENUMS[key])):
                    raise ValueError
                values[key] = _ENUMS[key](value)
            elif key in _BOOLS:
                if type(value) is not bool:
                    raise ValueError
                values[key] = value
            elif key in _RANGES:
                if type(value) is not int:
                    raise ValueError
                lo, hi = _RANGES[key]
                if not lo <= value <= hi:
                    raise ValueError
                values[key] = value
            elif key == "last_note_id":
                if value is not None and (type(value) is not int or value < 1):
                    raise ValueError
                values[key] = value
            elif key == "last_view":
                if type(value) is not str or value not in {"list", "editor"}:
                    raise ValueError
                values[key] = value
            elif key == "screen_name":
                if type(value) is not str or len(value) > 300 or "\x00" in value:
                    raise ValueError
                values[key] = value
            else:
                values[key] = value
        except (TypeError, ValueError):
            warnings.append(f"{key}: 잘못된 값을 기본값으로 복구했습니다.")
    return AppSettings(**values), warnings


def is_iso_datetime(value: object) -> bool:
    if type(value) is not str or not value:
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def is_uuid(value: object) -> bool:
    if type(value) is not str:
        return False
    try:
        return str(UUID(value)) == value.lower()
    except (ValueError, AttributeError):
        return False


def validate_checklist_item(item: ChecklistItem, *, expected_position: int | None = None) -> None:
    if not isinstance(item, ChecklistItem):
        raise TypeError("체크리스트 항목 형식이 잘못되었습니다.")
    if type(item.text) is not str:
        raise TypeError("체크리스트 항목은 문자열이어야 합니다.")
    if type(item.completed) is not bool:
        raise TypeError("체크리스트 완료 상태는 boolean이어야 합니다.")
    if type(item.position) is not int or item.position < 0:
        raise ValueError("체크리스트 순서가 잘못되었습니다.")
    if expected_position is not None and item.position != expected_position:
        raise ValueError("체크리스트 순서는 연속적이어야 합니다.")


def validate_note(note: Note, *, strict_uuid: bool = False, strict_positions: bool = False) -> None:
    if not isinstance(note, Note):
        raise TypeError("메모 형식이 잘못되었습니다.")
    if note.id is not None and (type(note.id) is not int or note.id < 1):
        raise ValueError("메모 ID가 잘못되었습니다.")
    # Schema v1 historically accepted caller-provided stable identifiers. New
    # backup files are checked with strict_uuid=True while old databases remain usable.
    if strict_uuid:
        if not is_uuid(note.uuid):
            raise ValueError("메모 UUID가 잘못되었습니다.")
    elif type(note.uuid) is not str or not note.uuid or len(note.uuid) > 128 or "\x00" in note.uuid:
        raise ValueError("메모 UUID가 잘못되었습니다.")
    if type(note.title) is not str or type(note.body) is not str:
        raise TypeError("메모 제목과 본문은 문자열이어야 합니다.")
    try:
        NoteMode(note.mode)
        NoteColor(note.color)
    except (TypeError, ValueError) as exc:
        raise ValueError("메모 형식 또는 색상이 잘못되었습니다.") from exc
    if type(note.pinned) is not bool:
        raise TypeError("메모 고정 상태는 boolean이어야 합니다.")
    if not is_iso_datetime(note.created_at) or not is_iso_datetime(note.updated_at):
        raise ValueError("메모 시각은 시간대가 포함된 ISO 형식이어야 합니다.")
    if not isinstance(note.checklist, list):
        raise TypeError("체크리스트는 목록이어야 합니다.")
    for position, item in enumerate(note.checklist):
        validate_checklist_item(item, expected_position=position if strict_positions else None)
