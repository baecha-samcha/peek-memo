from __future__ import annotations

import contextlib
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Iterator


SCHEMA_VERSION = 2


class DatabaseIntegrityError(RuntimeError):
    pass


class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection: sqlite3.Connection | None = None

    def open(self, check_integrity: bool = True) -> "Database":
        self.connection = sqlite3.connect(self.path, timeout=5.0)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys=ON")
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute("PRAGMA busy_timeout=5000")
        if check_integrity:
            try:
                result = self.connection.execute("PRAGMA quick_check").fetchone()[0]
            except sqlite3.DatabaseError as exc:
                self.close()
                raise DatabaseIntegrityError(str(exc)) from exc
            if result != "ok":
                self.close()
                raise DatabaseIntegrityError(str(result))
        self._migrate()
        return self

    def _migrate(self) -> None:
        assert self.connection
        version = self.connection.execute("PRAGMA user_version").fetchone()[0]
        with self.transaction():
            if version < 1:
                self.connection.executescript(
                    """
                    CREATE TABLE notes (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        uuid TEXT NOT NULL UNIQUE,
                        title TEXT NOT NULL DEFAULT '',
                        body TEXT NOT NULL DEFAULT '',
                        mode TEXT NOT NULL DEFAULT 'text' CHECK(mode IN ('text','checklist')),
                        color TEXT NOT NULL DEFAULT 'yellow',
                        pinned INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
                    CREATE TABLE checklist_items (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
                        text TEXT NOT NULL DEFAULT '',
                        completed INTEGER NOT NULL DEFAULT 0,
                        position INTEGER NOT NULL DEFAULT 0
                    );
                    CREATE INDEX checklist_note_position ON checklist_items(note_id, position);
                    CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                    PRAGMA user_version=1;
                    """
                )
                version = 1
            if version < 2:
                self.connection.execute("CREATE INDEX IF NOT EXISTS notes_updated ON notes(updated_at DESC)")
                self.connection.execute("PRAGMA user_version=2")

    @contextlib.contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        assert self.connection
        if self.connection.in_transaction:
            savepoint = "peekmemo_nested"
            self.connection.execute(f"SAVEPOINT {savepoint}")
            try:
                yield self.connection
                self.connection.execute(f"RELEASE {savepoint}")
            except Exception:
                self.connection.execute(f"ROLLBACK TO {savepoint}")
                self.connection.execute(f"RELEASE {savepoint}")
                raise
        else:
            try:
                self.connection.execute("BEGIN")
                yield self.connection
                self.connection.commit()
            except Exception:
                self.connection.rollback()
                raise

    def timestamped_backup(self, suffix: str = "backup") -> Path | None:
        if not self.path.exists():
            return None
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        destination = self.path.with_name(f"{self.path.stem}.{suffix}-{stamp}{self.path.suffix}")
        if self.connection:
            target = sqlite3.connect(destination)
            try:
                self.connection.backup(target)
            finally:
                target.close()
        else:
            shutil.copy2(self.path, destination)
        return destination

    def close(self) -> None:
        if self.connection:
            self.connection.close()
            self.connection = None

    @classmethod
    def replace_corrupt(cls, path: str | Path) -> tuple["Database", Path | None]:
        path = Path(path)
        backup = None
        if path.exists():
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            backup = path.with_name(f"{path.stem}.corrupt-{stamp}{path.suffix}")
            shutil.copy2(path, backup)
            for suffix in ("-wal", "-shm"):
                sidecar = Path(str(path) + suffix)
                if sidecar.exists():
                    shutil.copy2(sidecar, Path(str(backup) + suffix))
                    sidecar.unlink()
            path.unlink()
        return cls(path).open(), backup
