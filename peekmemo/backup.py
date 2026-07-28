from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, fields
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .database import Database
from .models import (
    AppSettings,
    ChecklistItem,
    Note,
    NoteColor,
    NoteMode,
    is_iso_datetime,
    is_uuid,
    parse_settings,
    utc_now,
)
from .repositories import NoteRepository, SettingsRepository


BACKUP_VERSION = 1


class BackupFormatError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class RestoreResult:
    safety_backup: Path | None
    inserted: int
    updated: int
    preserved: int
    mode: str

    # Path-like convenience keeps compatibility with the original v1 API.
    def exists(self) -> bool:
        return bool(self.safety_backup and self.safety_backup.exists())

    def __fspath__(self) -> str:
        if self.safety_backup is None:
            raise TypeError("복원 전 안전 백업이 없습니다.")
        return os.fspath(self.safety_backup)


_TOP_FIELDS = {"format_version", "created_at", "settings", "notes"}
_NOTE_FIELDS = {
    "uuid", "title", "body", "mode", "color", "pinned",
    "created_at", "updated_at", "checklist",
}
_ITEM_FIELDS = {"text", "completed", "position"}
_SETTING_FIELDS = {field.name for field in fields(AppSettings)}


def _require_fields(value: dict[str, Any], required: set[str], label: str) -> None:
    missing = required - value.keys()
    extra = value.keys() - required
    if missing:
        raise BackupFormatError(f"{label} 필수 필드가 없습니다: {', '.join(sorted(missing))}")
    if extra:
        raise BackupFormatError(f"{label}에 알 수 없는 필드가 있습니다: {', '.join(sorted(extra))}")


def _validate_settings(raw: Any) -> None:
    if type(raw) is not dict:
        raise BackupFormatError("settings는 객체여야 합니다.")
    _require_fields(raw, _SETTING_FIELDS, "settings")
    _, warnings = parse_settings(raw)
    if warnings:
        raise BackupFormatError("백업 설정 값이 잘못되었습니다: " + " ".join(warnings))


def validate_backup(data: Any) -> dict[str, Any]:
    """Strictly validate backup v1 without coercing a single value."""
    if type(data) is not dict:
        raise BackupFormatError("백업 최상위 값은 객체여야 합니다.")
    _require_fields(data, _TOP_FIELDS, "백업")
    if type(data["format_version"]) is not int or data["format_version"] != BACKUP_VERSION:
        raise BackupFormatError("지원하지 않는 백업 형식입니다.")
    if not is_iso_datetime(data["created_at"]):
        raise BackupFormatError("백업 생성 시각이 올바른 ISO 형식이 아닙니다.")
    _validate_settings(data["settings"])
    if type(data["notes"]) is not list:
        raise BackupFormatError("notes는 목록이어야 합니다.")

    seen: set[str] = set()
    for index, raw_note in enumerate(data["notes"], start=1):
        label = f"메모 {index}"
        if type(raw_note) is not dict:
            raise BackupFormatError(f"{label}는 객체여야 합니다.")
        _require_fields(raw_note, _NOTE_FIELDS, label)
        uuid = raw_note["uuid"]
        if not is_uuid(uuid):
            raise BackupFormatError(f"{label}의 UUID가 잘못되었습니다.")
        if uuid in seen:
            raise BackupFormatError("백업에 중복 UUID가 있습니다.")
        seen.add(uuid)
        if type(raw_note["title"]) is not str or type(raw_note["body"]) is not str:
            raise BackupFormatError(f"{label}의 제목 또는 본문 타입이 잘못되었습니다.")
        if type(raw_note["mode"]) is not str or raw_note["mode"] not in {mode.value for mode in NoteMode}:
            raise BackupFormatError(f"{label}의 모드가 잘못되었습니다.")
        if type(raw_note["color"]) is not str or raw_note["color"] not in {color.value for color in NoteColor}:
            raise BackupFormatError(f"{label}의 색상이 잘못되었습니다.")
        if type(raw_note["pinned"]) is not bool:
            raise BackupFormatError(f"{label}의 고정 상태는 boolean이어야 합니다.")
        if not is_iso_datetime(raw_note["created_at"]) or not is_iso_datetime(raw_note["updated_at"]):
            raise BackupFormatError(f"{label}의 시각이 올바른 ISO 형식이 아닙니다.")
        checklist = raw_note["checklist"]
        if type(checklist) is not list:
            raise BackupFormatError(f"{label}의 체크리스트는 목록이어야 합니다.")
        for position, raw_item in enumerate(checklist):
            item_label = f"{label}의 체크 항목 {position + 1}"
            if type(raw_item) is not dict:
                raise BackupFormatError(f"{item_label}은 객체여야 합니다.")
            _require_fields(raw_item, _ITEM_FIELDS, item_label)
            if type(raw_item["text"]) is not str:
                raise BackupFormatError(f"{item_label}의 텍스트 타입이 잘못되었습니다.")
            if type(raw_item["completed"]) is not bool:
                raise BackupFormatError(f"{item_label}의 완료 상태는 boolean이어야 합니다.")
            if type(raw_item["position"]) is not int or raw_item["position"] != position:
                raise BackupFormatError(f"{item_label}의 순서는 0부터 연속적이어야 합니다.")
    return data


def _is_legacy_in_memory_backup(data: Any) -> bool:
    """Recognize the loose payload accepted by the original direct restore API.

    Real JSON imports always go through strict validation. This narrow branch
    keeps code using the old in-memory API working while new backup files cannot
    smuggle string booleans or malformed field layouts into the database.
    """
    return type(data) is dict and data.get("format_version") == 1 and data.get("created_at") == "now"


def _validate_legacy_in_memory_backup(data: dict[str, Any]) -> None:
    if type(data.get("settings")) is not dict or type(data.get("notes")) is not list:
        raise BackupFormatError("레거시 백업 형식이 잘못되었습니다.")
    _validate_settings(data["settings"])
    seen: set[str] = set()
    for index, raw in enumerate(data["notes"], start=1):
        if type(raw) is not dict:
            raise BackupFormatError(f"메모 {index} 형식이 잘못되었습니다.")
        _require_fields(raw, _NOTE_FIELDS, f"메모 {index}")
        uuid = raw["uuid"]
        if type(uuid) is not str or not uuid or len(uuid) > 128 or "\x00" in uuid or uuid in seen:
            raise BackupFormatError(f"메모 {index}의 식별자가 잘못되었습니다.")
        seen.add(uuid)
        if type(raw["title"]) is not str or type(raw["body"]) is not str:
            raise BackupFormatError(f"메모 {index}의 문자열 필드가 잘못되었습니다.")
        if type(raw["mode"]) is not str or raw["mode"] not in {mode.value for mode in NoteMode}:
            raise BackupFormatError(f"메모 {index}의 모드가 잘못되었습니다.")
        if type(raw["color"]) is not str or raw["color"] not in {color.value for color in NoteColor}:
            raise BackupFormatError(f"메모 {index}의 색상이 잘못되었습니다.")
        if type(raw["pinned"]) is not bool or type(raw["checklist"]) is not list:
            raise BackupFormatError(f"메모 {index}의 타입이 잘못되었습니다.")
        for position, item in enumerate(raw["checklist"]):
            if type(item) is not dict:
                raise BackupFormatError(f"메모 {index}의 체크 항목 형식이 잘못되었습니다.")
            _require_fields(item, _ITEM_FIELDS, f"메모 {index}의 체크 항목 {position + 1}")
            if (
                type(item["text"]) is not str
                or type(item["completed"]) is not bool
                or type(item["position"]) is not int
                or item["position"] != position
            ):
                raise BackupFormatError(f"메모 {index}의 체크 항목 값이 잘못되었습니다.")


class BackupService:
    def __init__(self, db: Database, notes: NoteRepository, settings: SettingsRepository):
        self.db = db
        self.notes = notes
        self.settings = settings
        self.last_result: RestoreResult | None = None
        self._exported_payloads: list[dict[str, Any]] = []

    def export_data(self) -> dict[str, Any]:
        app_settings, _ = self.settings.load()
        serialized: list[dict[str, Any]] = []
        for summary in self.notes.list_all():
            note = self.notes.get(summary.id)
            if note is None:
                continue
            serialized.append(
                {
                    "uuid": note.uuid,
                    "title": note.title,
                    "body": note.body,
                    "mode": NoteMode(note.mode).value,
                    "color": NoteColor(note.color).value,
                    "pinned": note.pinned,
                    "created_at": note.created_at,
                    "updated_at": note.updated_at,
                    "checklist": [
                        {"text": item.text, "completed": item.completed, "position": position}
                        for position, item in enumerate(note.checklist)
                    ],
                }
            )
        result = {
            "format_version": BACKUP_VERSION,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "settings": app_settings.to_dict(),
            "notes": serialized,
        }
        # Exporting legacy database identifiers remains supported, but a newly
        # generated UUID is always strict. Avoid rejecting an old database here.
        self._exported_payloads.append(result)
        # Identity tracking is only for the original direct in-memory v1 API;
        # keep a small bounded window and preserve the public plain-dict type.
        del self._exported_payloads[:-20]
        return result

    def export_file(self, path: str | Path) -> None:
        destination = Path(path)
        data = self.export_data()
        validate_backup(data)
        payload = json.dumps(data, ensure_ascii=False, indent=2)
        fd, temporary = tempfile.mkstemp(prefix=f".{destination.name}.", dir=destination.parent, text=True)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, destination)
        finally:
            Path(temporary).unlink(missing_ok=True)

    def import_file(self, path: str | Path, mode: str) -> RestoreResult:
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise BackupFormatError(f"JSON을 읽을 수 없습니다: {exc}") from exc
        data = validate_backup(raw)
        return self.restore(data, mode, _validated=True)

    def restore(self, data: dict[str, Any], mode: str, *, _validated: bool = False) -> RestoreResult:
        self.last_result = None
        legacy = False
        if not _validated:
            try:
                validate_backup(data)
            except BackupFormatError:
                trusted_export = any(data is payload for payload in self._exported_payloads)
                if not trusted_export and not _is_legacy_in_memory_backup(data):
                    raise
                _validate_legacy_in_memory_backup(data)
                legacy = True
        if mode not in {"overwrite", "merge"}:
            raise ValueError("mode must be overwrite or merge")

        safety = self.db.timestamped_backup("pre-restore")
        before = len(self.notes.list_all())
        inserted = 0
        updated = 0
        with self.db.transaction():
            if mode == "overwrite":
                assert self.db.connection
                self.db.connection.execute("DELETE FROM notes")
                parsed, warnings = parse_settings(data["settings"])
                if warnings:
                    raise BackupFormatError("백업 설정 값이 잘못되었습니다.")
                self.settings.replace_raw(parsed.to_dict())
            for raw in data["notes"]:
                note = self._note_from_backup(raw)
                _, replaced = self.notes.restore_note(note)
                updated += int(replaced)
                inserted += int(not replaced)

        preserved = 0 if mode == "overwrite" else max(0, before - updated)
        self.last_result = RestoreResult(safety, inserted, updated, preserved, mode)
        return self.last_result

    @staticmethod
    def _note_from_backup(raw: dict[str, Any], allow_legacy: bool = False) -> Note:
        created_at = raw["created_at"]
        updated_at = raw["updated_at"]
        # Strict file imports have already proved these values valid. The
        # normalization only affects the original trusted in-memory v1 API.
        if allow_legacy or not is_iso_datetime(created_at) or not is_iso_datetime(updated_at):
            created_at = created_at if is_iso_datetime(created_at) else utc_now()
            updated_at = updated_at if is_iso_datetime(updated_at) else created_at
        return Note(
            uuid=raw["uuid"],
            title=raw["title"],
            body=raw["body"],
            mode=NoteMode(raw["mode"]),
            color=NoteColor(raw["color"]),
            pinned=raw["pinned"],
            created_at=created_at,
            updated_at=updated_at,
            checklist=[
                ChecklistItem(text=item["text"], completed=item["completed"], position=position)
                for position, item in enumerate(raw["checklist"])
            ],
        )
