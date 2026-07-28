import copy
import json
import sqlite3
from uuid import uuid4

import pytest

from peekmemo.backup import BackupFormatError, validate_backup
from peekmemo.models import ChecklistItem, Note


def valid_data(store):
    _, notes, _, backup = store
    notes.create(Note(checklist=[ChecklistItem(text="one")]))
    return dict(backup.export_data())


@pytest.mark.parametrize(
    ("path", "bad_value"),
    [
        (("notes", 0, "uuid"), "not-a-uuid"),
        (("notes", 0, "pinned"), "false"),
        (("notes", 0, "created_at"), "yesterday"),
        (("notes", 0, "updated_at"), "2024-01-01"),
        (("notes", 0, "color"), "orange"),
        (("notes", 0, "mode"), "drawing"),
        (("notes", 0, "checklist", 0, "completed"), 1),
        (("notes", 0, "checklist", 0, "position"), 2),
        (("settings", "auto_hide"), "true"),
        (("settings", "opacity"), True),
    ],
)
def test_strict_backup_rejects_wrong_values(store, path, bad_value):
    data = valid_data(store)
    target = data
    for part in path[:-1]:
        target = target[part]
    target[path[-1]] = bad_value
    with pytest.raises(BackupFormatError):
        validate_backup(data)


def test_strict_backup_rejects_duplicate_uuid_and_extra_fields(store):
    data = valid_data(store)
    data["notes"].append(copy.deepcopy(data["notes"][0]))
    with pytest.raises(BackupFormatError, match="중복"):
        validate_backup(data)
    data = valid_data(store)
    data["notes"][0]["unexpected"] = 1
    with pytest.raises(BackupFormatError, match="알 수 없는"):
        validate_backup(data)


def test_overwrite_rolls_back_notes_and_settings_together(store, monkeypatch):
    _, notes, settings, backup = store
    original = notes.create(Note(title="original"))
    original_settings = settings.load()[0]
    data = valid_data(store)
    data["settings"]["reveal_width"] = 37
    data["notes"].append({**copy.deepcopy(data["notes"][0]), "uuid": str(uuid4())})
    real = notes.restore_note
    calls = 0

    def fail_second(note):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise sqlite3.OperationalError("write failed")
        return real(note)

    monkeypatch.setattr(notes, "restore_note", fail_second)
    with pytest.raises(sqlite3.OperationalError):
        backup.restore(data, "overwrite")
    assert notes.get(original.id).title == "original"
    assert settings.load()[0] == original_settings


def test_import_rejects_malformed_json_before_writing(store, tmp_path):
    _, notes, _, backup = store
    note = notes.create(Note(title="safe"))
    path = tmp_path / "broken.json"
    path.write_text("{broken", encoding="utf-8")
    with pytest.raises(BackupFormatError):
        backup.import_file(path, "overwrite")
    assert notes.get(note.id).title == "safe"
