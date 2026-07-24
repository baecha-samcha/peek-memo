from __future__ import annotations

import json
from dataclasses import fields
from typing import Any

from .database import Database
from .models import AppSettings, ChecklistItem, Note, parse_settings, utc_now


class NoteRepository:
    def __init__(self, db: Database):
        self.db = db

    @property
    def conn(self):
        assert self.db.connection
        return self.db.connection

    def list_all(self) -> list[Note]:
        rows = self.conn.execute("SELECT * FROM notes ORDER BY updated_at DESC").fetchall()
        return [self._from_row(row, include_items=False) for row in rows]

    def get(self, note_id: int) -> Note | None:
        row = self.conn.execute("SELECT * FROM notes WHERE id=?", (note_id,)).fetchone()
        return self._from_row(row, True) if row else None

    def get_by_uuid(self, uuid: str) -> Note | None:
        row = self.conn.execute("SELECT * FROM notes WHERE uuid=?", (uuid,)).fetchone()
        return self._from_row(row, True) if row else None

    def create(self, note: Note | None = None) -> Note:
        note = note or Note()
        with self.db.transaction():
            cursor = self.conn.execute(
                "INSERT INTO notes(uuid,title,body,mode,color,pinned,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                (note.uuid, note.title, note.body, note.mode, note.color, int(note.pinned), note.created_at, note.updated_at),
            )
            note.id = cursor.lastrowid
            self.replace_items(note.id, note.checklist)
        return note

    def update(self, note: Note, touch: bool = True) -> bool:
        if note.id is None:
            raise ValueError("note.id is required")
        if touch:
            note.updated_at = utc_now()
        cursor = self.conn.execute(
            "UPDATE notes SET title=?,body=?,mode=?,color=?,pinned=?,updated_at=? WHERE id=?",
            (note.title, note.body, note.mode, note.color, int(note.pinned), note.updated_at, note.id),
        )
        self.conn.commit()
        return cursor.rowcount > 0

    def delete(self, note_id: int) -> None:
        self.conn.execute("DELETE FROM notes WHERE id=?", (note_id,))
        self.conn.commit()

    def replace_items(self, note_id: int, items: list[ChecklistItem]) -> None:
        with self.db.transaction():
            self.conn.execute("DELETE FROM checklist_items WHERE note_id=?", (note_id,))
            for position, item in enumerate(items):
                cur = self.conn.execute(
                    "INSERT INTO checklist_items(note_id,text,completed,position) VALUES(?,?,?,?)",
                    (note_id, item.text, int(item.completed), position),
                )
                item.id, item.note_id, item.position = cur.lastrowid, note_id, position

    def save_with_items(self, note: Note) -> bool:
        with self.db.transaction():
            if note.id is None or not self.conn.execute("SELECT 1 FROM notes WHERE id=?", (note.id,)).fetchone():
                return False
            note.updated_at = utc_now()
            self.conn.execute(
                "UPDATE notes SET title=?,body=?,mode=?,color=?,pinned=?,updated_at=? WHERE id=?",
                (note.title, note.body, note.mode, note.color, int(note.pinned), note.updated_at, note.id),
            )
            self.replace_items(note.id, note.checklist)
        return True

    def _from_row(self, row, include_items: bool) -> Note:
        note = Note(
            id=row["id"], uuid=row["uuid"], title=row["title"], body=row["body"],
            mode=row["mode"], color=row["color"], pinned=bool(row["pinned"]),
            created_at=row["created_at"], updated_at=row["updated_at"],
        )
        if include_items:
            note.checklist = [ChecklistItem(id=r["id"], note_id=r["note_id"], text=r["text"], completed=bool(r["completed"]), position=r["position"])
                              for r in self.conn.execute("SELECT * FROM checklist_items WHERE note_id=? ORDER BY position,id", (note.id,))]
        return note


class SettingsRepository:
    def __init__(self, db: Database):
        self.db = db

    @property
    def conn(self):
        assert self.db.connection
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

    def save(self, settings: AppSettings) -> None:
        self.replace_raw(settings.to_dict())

    def replace_raw(self, values: dict[str, Any]) -> None:
        allowed = {f.name for f in fields(AppSettings)}
        with self.db.transaction():
            self.conn.execute("DELETE FROM settings")
            self.conn.executemany(
                "INSERT INTO settings(key,value) VALUES(?,?)",
                [(key, json.dumps(value, ensure_ascii=False)) for key, value in values.items() if key in allowed],
            )


def filter_and_sort_notes(notes: list[Note], query: str, sort_mode: str, pin_first: bool) -> list[Note]:
    folded = query.casefold().strip()
    result = [n for n in notes if not folded or folded in n.title.casefold() or folded in n.body.casefold()]
    if sort_mode == "title":
        result.sort(key=lambda n: (n.title.casefold(), n.created_at))
    elif sort_mode == "created":
        result.sort(key=lambda n: n.created_at, reverse=True)
    else:
        result.sort(key=lambda n: n.updated_at, reverse=True)
    if pin_first:
        result.sort(key=lambda n: not n.pinned)
    return result
