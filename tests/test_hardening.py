import sqlite3

import pytest

from peekmemo.database import Database, DatabaseMigrationError
from peekmemo.models import AppSettings, Note


def test_migration_step_is_atomic(tmp_path, monkeypatch):
    path = tmp_path / "migration.db"

    def fail_second(connection):
        connection.execute("CREATE TABLE should_rollback(value INTEGER)")
        raise RuntimeError("migration failure")

    monkeypatch.setattr(Database, "_migrate_to_2", staticmethod(fail_second))
    with pytest.raises(DatabaseMigrationError):
        Database(path).open()

    connection = sqlite3.connect(path)
    try:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 1
        assert connection.execute(
            "SELECT name FROM sqlite_master WHERE name='should_rollback'"
        ).fetchone() is None
        assert connection.execute("SELECT name FROM sqlite_master WHERE name='notes'").fetchone()
    finally:
        connection.close()


def test_repository_writes_participate_in_outer_transaction(store):
    db, notes, settings, _ = store
    with pytest.raises(RuntimeError):
        with db.transaction():
            notes.create(Note(title="rolled back"))
            settings.save(AppSettings(reveal_width=31))
            raise RuntimeError("cancel all")
    assert notes.list_all() == []
    assert settings.load()[0] == AppSettings()


def test_nested_savepoints_are_independent(store):
    db, notes, _, _ = store
    with db.transaction():
        notes.create(Note(title="first"))
        with pytest.raises(ValueError):
            with db.transaction():
                notes.create(Note(title="second"))
                raise ValueError("inner")
        notes.create(Note(title="third"))
    assert {note.title for note in notes.list_all()} == {"first", "third"}


def test_pragmas_are_enabled(store):
    db, *_ = store
    assert db.connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert db.connection.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    assert db.connection.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
