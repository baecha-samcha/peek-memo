import json
import sqlite3

from peekmemo.database import SCHEMA_VERSION
from peekmemo.models import AppSettings, ChecklistItem, Note


def test_empty_database_and_schema(store):
    db, notes, settings, _ = store
    assert db.connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    assert notes.list_all() == []
    loaded, warnings = settings.load()
    assert loaded == AppSettings()
    assert warnings == []


def test_note_crud_checklist_order_and_cascade(store):
    db, notes, _, _ = store
    note = notes.create(Note(title="alpha", body="body", mode="checklist", checklist=[
        ChecklistItem(text="second", completed=True, position=1),
        ChecklistItem(text="first", position=0),
    ]))
    loaded = notes.get(note.id)
    assert [item.text for item in loaded.checklist] == ["second", "first"]
    loaded.checklist = [loaded.checklist[1], loaded.checklist[0]]
    loaded.checklist[0].completed = True
    assert notes.save_with_items(loaded)
    again = notes.get(note.id)
    assert [item.text for item in again.checklist] == ["first", "second"]
    assert again.checklist[0].completed
    notes.delete(note.id)
    assert db.connection.execute("SELECT count(*) FROM checklist_items").fetchone()[0] == 0


def test_deleted_note_rejects_delayed_save(store):
    _, notes, _, _ = store
    note = notes.create(Note(title="soon deleted"))
    notes.delete(note.id)
    note.title = "late write"
    assert notes.save_with_items(note) is False
    assert notes.get(note.id) is None


def test_settings_persist_and_corrupt_entries_recover(store):
    db, _, repo, _ = store
    settings = AppSettings(reveal_width=33, auto_hide=False)
    repo.save(settings)
    loaded, warnings = repo.load()
    assert loaded.reveal_width == 33 and loaded.auto_hide is False and not warnings
    db.connection.execute("UPDATE settings SET value=? WHERE key=?", (json.dumps(9999), "reveal_width"))
    db.connection.execute("UPDATE settings SET value=? WHERE key=?", ("not-json", "theme"))
    db.connection.commit()
    loaded, warnings = repo.load()
    assert loaded.reveal_width == AppSettings().reveal_width
    assert loaded.theme == AppSettings().theme
    assert len(warnings) == 2


def test_migrate_version_one(tmp_path):
    from peekmemo.database import Database
    path = tmp_path / "old.db"
    db = Database(path).open()
    db.connection.execute("DROP INDEX notes_updated")
    db.connection.execute("PRAGMA user_version=1")
    db.connection.commit(); db.close()
    db = Database(path).open()
    try:
        assert db.connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert db.connection.execute("SELECT name FROM sqlite_master WHERE name='notes_updated'").fetchone()
    finally:
        db.close()

