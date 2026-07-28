from __future__ import annotations

import contextlib
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterator


SCHEMA_VERSION = 3


class DatabaseIntegrityError(RuntimeError):
    pass


class DatabaseMigrationError(RuntimeError):
    pass


class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection: sqlite3.Connection | None = None
        self._savepoint_counter = 0

    def open(self, check_integrity: bool = True) -> "Database":
        # Autocommit mode lets this class own every BEGIN/SAVEPOINT boundary.
        self.connection = sqlite3.connect(self.path, timeout=5.0, isolation_level=None)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys=ON")
        self.connection.execute("PRAGMA busy_timeout=5000")
        self.connection.execute("PRAGMA journal_mode=WAL")
        if self.connection.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
            self.close()
            raise DatabaseIntegrityError("SQLite 외래키 검사를 활성화할 수 없습니다.")
        if check_integrity:
            try:
                result = self.connection.execute("PRAGMA quick_check").fetchone()[0]
            except sqlite3.DatabaseError as exc:
                self.close()
                raise DatabaseIntegrityError(str(exc)) from exc
            if result != "ok":
                self.close()
                raise DatabaseIntegrityError(str(result))
        try:
            self._migrate()
        except Exception:
            self.close()
            raise
        return self

    def _migrate(self) -> None:
        assert self.connection
        version = int(self.connection.execute("PRAGMA user_version").fetchone()[0])
        if version > SCHEMA_VERSION:
            raise DatabaseMigrationError(
                f"이 데이터베이스는 더 새로운 PeekMemo 형식입니다 ({version} > {SCHEMA_VERSION})."
            )
        migrations: dict[int, Callable[[sqlite3.Connection], None]] = {
            1: self._migrate_to_1,
            2: self._migrate_to_2,
            3: self._migrate_to_3,
        }
        while version < SCHEMA_VERSION:
            target = version + 1
            try:
                with self.transaction() as connection:
                    migrations[target](connection)
                    connection.execute(f"PRAGMA user_version={target}")
            except Exception as exc:
                raise DatabaseMigrationError(f"DB 마이그레이션 {target}단계에 실패했습니다: {exc}") from exc
            version = target

    @staticmethod
    def _migrate_to_1(connection: sqlite3.Connection) -> None:
        statements = (
            """CREATE TABLE notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                uuid TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL DEFAULT '',
                body TEXT NOT NULL DEFAULT '',
                mode TEXT NOT NULL DEFAULT 'text' CHECK(mode IN ('text','checklist')),
                color TEXT NOT NULL DEFAULT 'yellow',
                pinned INTEGER NOT NULL DEFAULT 0 CHECK(pinned IN (0,1)),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
            """CREATE TABLE checklist_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
                text TEXT NOT NULL DEFAULT '',
                completed INTEGER NOT NULL DEFAULT 0 CHECK(completed IN (0,1)),
                position INTEGER NOT NULL DEFAULT 0 CHECK(position >= 0)
            )""",
            "CREATE INDEX checklist_note_position ON checklist_items(note_id, position)",
            "CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
        )
        for statement in statements:
            connection.execute(statement)

    @staticmethod
    def _migrate_to_2(connection: sqlite3.Connection) -> None:
        connection.execute("CREATE INDEX IF NOT EXISTS notes_updated ON notes(updated_at DESC)")

    @staticmethod
    def _migrate_to_3(connection: sqlite3.Connection) -> None:
        # Older v1 tables did not constrain note colors. Triggers add validation
        # without rebuilding user tables or rewriting existing data.
        connection.execute(
            """CREATE TRIGGER IF NOT EXISTS notes_validate_insert
            BEFORE INSERT ON notes BEGIN
                SELECT CASE WHEN NEW.uuid = '' THEN RAISE(ABORT, 'empty note uuid') END;
                SELECT CASE WHEN NEW.color NOT IN ('yellow','rose','mint','blue','violet','gray')
                    THEN RAISE(ABORT, 'invalid note color') END;
                SELECT CASE WHEN NEW.pinned NOT IN (0,1) THEN RAISE(ABORT, 'invalid pinned value') END;
            END"""
        )
        connection.execute(
            """CREATE TRIGGER IF NOT EXISTS notes_validate_update
            BEFORE UPDATE ON notes BEGIN
                SELECT CASE WHEN NEW.uuid = '' THEN RAISE(ABORT, 'empty note uuid') END;
                SELECT CASE WHEN NEW.color NOT IN ('yellow','rose','mint','blue','violet','gray')
                    THEN RAISE(ABORT, 'invalid note color') END;
                SELECT CASE WHEN NEW.pinned NOT IN (0,1) THEN RAISE(ABORT, 'invalid pinned value') END;
            END"""
        )
        connection.execute(
            """CREATE TRIGGER IF NOT EXISTS checklist_validate_insert
            BEFORE INSERT ON checklist_items BEGIN
                SELECT CASE WHEN NEW.completed NOT IN (0,1)
                    THEN RAISE(ABORT, 'invalid completed value') END;
                SELECT CASE WHEN NEW.position < 0
                    THEN RAISE(ABORT, 'invalid checklist position') END;
            END"""
        )
        connection.execute(
            """CREATE TRIGGER IF NOT EXISTS checklist_validate_update
            BEFORE UPDATE ON checklist_items BEGIN
                SELECT CASE WHEN NEW.completed NOT IN (0,1)
                    THEN RAISE(ABORT, 'invalid completed value') END;
                SELECT CASE WHEN NEW.position < 0
                    THEN RAISE(ABORT, 'invalid checklist position') END;
            END"""
        )

    @contextlib.contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        if self.connection is None:
            raise RuntimeError("데이터베이스가 열려 있지 않습니다.")
        connection = self.connection
        if connection.in_transaction:
            self._savepoint_counter += 1
            savepoint = f"peekmemo_sp_{self._savepoint_counter}"
            connection.execute(f"SAVEPOINT {savepoint}")
            try:
                yield connection
            except BaseException:
                connection.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
                connection.execute(f"RELEASE SAVEPOINT {savepoint}")
                raise
            else:
                connection.execute(f"RELEASE SAVEPOINT {savepoint}")
        else:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
            except BaseException:
                connection.rollback()
                raise
            else:
                connection.commit()

    def timestamped_backup(self, suffix: str = "backup") -> Path | None:
        if not self.path.exists():
            return None
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        destination = self.path.with_name(f"{self.path.stem}.{suffix}-{stamp}{self.path.suffix}")
        try:
            if self.connection:
                target = sqlite3.connect(destination)
                try:
                    self.connection.backup(target)
                finally:
                    target.close()
            else:
                shutil.copy2(self.path, destination)
        except Exception:
            destination.unlink(missing_ok=True)
            raise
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
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            backup = path.with_name(f"{path.stem}.corrupt-{stamp}{path.suffix}")
            shutil.copy2(path, backup)
            for suffix in ("-wal", "-shm"):
                sidecar = Path(str(path) + suffix)
                if sidecar.exists():
                    shutil.copy2(sidecar, Path(str(backup) + suffix))
                    sidecar.unlink()
            path.unlink()
        return cls(path).open(), backup
