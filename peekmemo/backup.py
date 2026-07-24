from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .database import Database
from .models import AppSettings, ChecklistItem, Note, parse_settings
from .repositories import NoteRepository, SettingsRepository


BACKUP_VERSION = 1


class BackupFormatError(ValueError):
    pass


def validate_backup(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict) or data.get("format_version") != BACKUP_VERSION:
        raise BackupFormatError("지원하지 않는 백업 형식입니다.")
    if not isinstance(data.get("notes"), list) or not isinstance(data.get("settings"), dict):
        raise BackupFormatError("백업에 notes 또는 settings가 없습니다.")
    seen: set[str] = set()
    for index, note in enumerate(data["notes"]):
        if not isinstance(note, dict) or not isinstance(note.get("uuid"), str) or not note["uuid"]:
            raise BackupFormatError(f"메모 {index + 1}의 UUID가 잘못되었습니다.")
        if note["uuid"] in seen:
            raise BackupFormatError("백업에 중복 UUID가 있습니다.")
        seen.add(note["uuid"])
        if note.get("mode", "text") not in {"text", "checklist"} or not isinstance(note.get("checklist", []), list):
            raise BackupFormatError(f"메모 {index + 1}의 내용이 잘못되었습니다.")
        for item in note.get("checklist", []):
            if not isinstance(item, dict) or not isinstance(item.get("text", ""), str):
                raise BackupFormatError(f"메모 {index + 1}의 체크 항목이 잘못되었습니다.")
    parse_settings(data["settings"])
    return data


class BackupService:
    def __init__(self, db: Database, notes: NoteRepository, settings: SettingsRepository):
        self.db, self.notes, self.settings = db, notes, settings

    def export_data(self) -> dict[str, Any]:
        app_settings, _ = self.settings.load()
        serialized = []
        for summary in self.notes.list_all():
            note = self.notes.get(summary.id)
            assert note
            serialized.append({
                "uuid": note.uuid, "title": note.title, "body": note.body, "mode": note.mode,
                "color": note.color, "pinned": note.pinned, "created_at": note.created_at,
                "updated_at": note.updated_at,
                "checklist": [{"text": i.text, "completed": i.completed, "position": i.position} for i in note.checklist],
            })
        return {
            "format_version": BACKUP_VERSION,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "settings": app_settings.to_dict(),
            "notes": serialized,
        }

    def export_file(self, path: str | Path) -> None:
        destination = Path(path)
        destination.write_text(json.dumps(self.export_data(), ensure_ascii=False, indent=2), encoding="utf-8")

    def import_file(self, path: str | Path, mode: str) -> Path | None:
        data = validate_backup(json.loads(Path(path).read_text(encoding="utf-8")))
        return self.restore(data, mode)

    def restore(self, data: dict[str, Any], mode: str) -> Path | None:
        validate_backup(data)
        if mode not in {"overwrite", "merge"}:
            raise ValueError("mode must be overwrite or merge")
        safety = self.db.timestamped_backup("pre-restore")
        assert self.db.connection
        with self.db.transaction():
            if mode == "overwrite":
                self.db.connection.execute("DELETE FROM notes")
                self.settings.replace_raw(parse_settings(data["settings"])[0].to_dict())
            for raw in data["notes"]:
                existing = self.notes.get_by_uuid(raw["uuid"])
                if existing:
                    self.db.connection.execute("DELETE FROM notes WHERE id=?", (existing.id,))
                note = self._note_from_backup(raw)
                self.notes.create(note)
        return safety

    @staticmethod
    def _note_from_backup(raw: dict[str, Any]) -> Note:
        return Note(
            uuid=raw["uuid"], title=str(raw.get("title", "")), body=str(raw.get("body", "")),
            mode=raw.get("mode", "text"), color=str(raw.get("color", "yellow")),
            pinned=bool(raw.get("pinned", False)), created_at=str(raw.get("created_at", "")),
            updated_at=str(raw.get("updated_at", "")),
            checklist=[ChecklistItem(text=str(i.get("text", "")), completed=bool(i.get("completed", False)), position=p)
                       for p, i in enumerate(sorted(raw.get("checklist", []), key=lambda x: x.get("position", 0)))],
        )

