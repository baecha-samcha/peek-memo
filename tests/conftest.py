import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from peekmemo.backup import BackupService
from peekmemo.database import Database
from peekmemo.repositories import NoteRepository, SettingsRepository


@pytest.fixture
def store(tmp_path):
    db = Database(tmp_path / "peekmemo.db").open()
    notes = NoteRepository(db)
    settings = SettingsRepository(db)
    backup = BackupService(db, notes, settings)
    yield db, notes, settings, backup
    db.close()

