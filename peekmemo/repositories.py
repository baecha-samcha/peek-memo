from __future__ import annotations

import json
from dataclasses import fields
from typing import Any

from .database import Database
from .models import (
    AppSettings,
    ChecklistItem,
    Note,
    NoteColor,
    NoteMode,
    SortMode,
    parse_settings,
    utc_now,
    validate_checklist_item,
    validate_note,
)


class NoteRepository:
    def __init__(self, db: Database):
        self.db = db

    @property
    def conn(self):
        if self.db.connection is None:
            raise RuntimeError("데이터베이스가 닫혀 있습니다.")
        return self.db.connection

    def list_all(self) -> list[Note]:
        rows = self.conn.execute("SELECT * FROM notes ORDER BY updated_at DESC, id DESC").fetchall()
        # List cards need the first checklist item as their preview.
        return [self._from_row(row, include_items=True) for row in rows]

    def get(self, note_id: int) -> Note | None:
        if type(note_id) is not int or note_id < 1:
            return None
        row = self.conn.execute("SELECT * FROM notes WHERE id=?", (note_id,)).fetchone()
        return self._from_row(row, True) if row else None

    def get_by_uuid(self, uuid: str) -> Note | None:
        if type(uuid) is not str:
            return None
        row = self.conn.execute("SELECT * FROM notes WHERE uuid=?", (uuid,)).fetchone()
        return self._from_row(row, True) if row else None

    def create(self, note: Note | None = None) -> Note:
        note = note or Note()
        validate_note(note)
        old_id = note.id
        try:
            with self.db.transaction():
                cursor = self.conn.execute(
                    "INSERT INTO notes(uuid,title,body,mode,color,pinned,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                    (
                        note.uuid,
                        note.title,
                        note.body,
                        NoteMode(note.mode).value,
                        NoteColor(note.color).value,
                        int(note.pinned),
                        note.created_at,
                        note.updated_at,
                    ),
                )
                note.id = int(cursor.lastrowid)
                self.replace_items(note.id, note.checklist)
        except Exception:
            note.id = old_id
            raise
        return note

    def update(self, note: Note, touch: bool = True) -> bool:
        if note.id is None:
            raise ValueError("note.id is required")
        validate_note(note)
        updated_at = utc_now() if touch else note.updated_at
        with self.db.transaction():
            cursor = self.conn.execute(
                "UPDATE notes SET title=?,body=?,mode=?,color=?,pinned=?,updated_at=? WHERE id=?",
                (
                    note.title,
                    note.body,
                    NoteMode(note.mode).value,
                    NoteColor(note.color).value,
                    int(note.pinned),
                    updated_at,
                    note.id,
                ),
            )
        if cursor.rowcount:
            note.updated_at = updated_at
            return True
        return False

    def delete(self, note_id: int) -> bool:
        if type(note_id) is not int or note_id < 1:
            return False
        with self.db.transaction():
            cursor = self.conn.execute("DELETE FROM notes WHERE id=?", (note_id,))
        return cursor.rowcount > 0

    def replace_items(self, note_id: int, items: list[ChecklistItem]) -> bool:
        if type(note_id) is not int or note_id < 1:
            raise ValueError("note_id is required")
        if not isinstance(items, list):
            raise TypeError("체크리스트는 목록이어야 합니다.")
        for item in items:
            validate_checklist_item(item)
        with self.db.transaction():
            if not self.conn.execute("SELECT 1 FROM notes WHERE id=?", (note_id,)).fetchone():
                return False
            self.conn.execute("DELETE FROM checklist_items WHERE note_id=?", (note_id,))
            for position, item in enumerate(items):
                cursor = self.conn.execute(
                    "INSERT INTO checklist_items(note_id,text,completed,position) VALUES(?,?,?,?)",
                    (note_id, item.text, int(item.completed), position),
                )
                item.id = int(cursor.lastrowid)
                item.note_id = note_id
                item.position = position
        return True

    def save_with_items(self, note: Note) -> bool:
        if note.id is None:
            raise ValueError("note.id is required")
        validate_note(note)
        new_updated_at = utc_now()
        with self.db.transaction():
            cursor = self.conn.execute(
                "UPDATE notes SET title=?,body=?,mode=?,color=?,pinned=?,updated_at=? WHERE id=?",
                (
                    note.title,
                    note.body,
                    NoteMode(note.mode).value,
                    NoteColor(note.color).value,
                    int(note.pinned),
                    new_updated_at,
                    note.id,
                ),
            )
            if not cursor.rowcount:
                return False
            if not self.replace_items(note.id, note.checklist):
                return False
        note.updated_at = new_updated_at
        return True

    def restore_note(self, note: Note) -> tuple[Note, bool]:
        """Insert or replace a backup note while participating in the caller transaction.

        The existing numeric ID is preserved during a UUID merge so last-note
        settings and live UI references do not become dangling pointers.
        """
        validate_note(note)
        with self.db.transaction():
            existing = self.get_by_uuid(note.uuid)
            if existing is None:
                return self.create(note), False
            note.id = existing.id
            cursor = self.conn.execute(
                """UPDATE notes SET title=?,body=?,mode=?,color=?,pinned=?,created_at=?,updated_at=?
                WHERE id=?""",
                (
                    note.title,
                    note.body,
                    NoteMode(note.mode).value,
                    NoteColor(note.color).value,
                    int(note.pinned),
                    note.created_at,
                    note.updated_at,
                    note.id,
                ),
            )
            if not cursor.rowcount or not self.replace_items(note.id, note.checklist):
                raise RuntimeError("백업 메모를 저장할 수 없습니다.")
        return note, True

    def _from_row(self, row, include_items: bool) -> Note:
        if type(row["pinned"]) is not int or row["pinned"] not in (0, 1):
            raise ValueError("저장된 메모의 고정 상태가 손상되었습니다.")
        note = Note(
            id=row["id"],
            uuid=row["uuid"],
            title=row["title"],
            body=row["body"],
            mode=NoteMode(row["mode"]),
            color=NoteColor(row["color"]),
            pinned=bool(row["pinned"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
        if include_items:
            note.checklist = []
            for item in self.conn.execute(
                "SELECT * FROM checklist_items WHERE note_id=? ORDER BY position,id", (note.id,)
            ):
                if type(item["completed"]) is not int or item["completed"] not in (0, 1):
                    raise ValueError("저장된 체크리스트 완료 상태가 손상되었습니다.")
                note.checklist.append(
                    ChecklistItem(
                        id=item["id"],
                        note_id=item["note_id"],
                        text=item["text"],
                        completed=bool(item["completed"]),
                        position=item["position"],
                    )
                )
        validate_note(note, strict_positions=include_items)
        return note


class SettingsRepository:
    def __init__(self, db: Database):
        self.db = db

    @property
    def conn(self):
        if self.db.connection is None:
            raise RuntimeError("데이터베이스가 닫혀 있습니다.")
        return self.db.connection

    def load(self) -> tuple[AppSettings, list[str]]:
        raw: dict[str, Any] = {}
        warnings: list[str] = []
        for row in self.conn.execute("SELECT key,value FROM settings"):
            try:
                raw[row["key"]] = json.loads(row["value"])
            except (json.JSONDecodeError, TypeError):
                warnings.append(f"{row['key']}: 손상된 설정을 기본값으로 복구했습니다.")
        settings, validation = parse_settings(raw)
        return settings, warnings + validation

    def save(self, settings: AppSettings) -> bool:
        if not isinstance(settings, AppSettings):
            raise TypeError("설정 형식이 잘못되었습니다.")
        parsed, warnings = parse_settings(settings.to_dict())
        if warnings:
            raise ValueError(" ".join(warnings))
        return self.replace_raw(parsed.to_dict())

    def replace_raw(self, values: dict[str, Any]) -> bool:
        if not isinstance(values, dict):
            raise TypeError("설정은 객체여야 합니다.")
        _, warnings = parse_settings(values)
        if warnings:
            raise ValueError(" ".join(warnings))
        allowed = {field.name for field in fields(AppSettings)}
        rows = [
            (key, json.dumps(value, ensure_ascii=False))
            for key, value in values.items()
            if key in allowed
        ]
        with self.db.transaction():
            self.conn.execute("DELETE FROM settings")
            self.conn.executemany("INSERT INTO settings(key,value) VALUES(?,?)", rows)
        return True


def filter_and_sort_notes(notes: list[Note], query: str, sort_mode: str, pin_first: bool) -> list[Note]:
    folded = query.casefold().strip()
    result = [
        note
        for note in notes
        if not folded
        or folded in note.title.casefold()
        or folded in note.body.casefold()
        or any(folded in item.text.casefold() for item in note.checklist)
    ]
    if sort_mode == SortMode.TITLE.value:
        result.sort(key=lambda note: (note.title.casefold(), note.created_at))
    elif sort_mode == SortMode.CREATED.value:
        result.sort(key=lambda note: (note.created_at, note.id or 0), reverse=True)
    else:
        result.sort(key=lambda note: (note.updated_at, note.id or 0), reverse=True)
    if pin_first:
        result.sort(key=lambda note: not note.pinned)
    return result
