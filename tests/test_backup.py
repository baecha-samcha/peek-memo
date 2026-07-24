import copy
import json

import pytest

from peekmemo.backup import BACKUP_VERSION, BackupFormatError, validate_backup
from peekmemo.models import AppSettings, ChecklistItem, Note


def test_export_overwrite_round_trip(store):
    _, notes, settings, backup = store
    created = notes.create(Note(title="backup", body="hello", mode="checklist", checklist=[ChecklistItem(text="one", completed=True)]))
    current = AppSettings(reveal_width=29)
    settings.save(current)
    data = backup.export_data()
    notes.create(Note(title="remove me"))
    settings.save(AppSettings(reveal_width=44))
    safety = backup.restore(data, "overwrite")
    assert safety and safety.exists()
    all_notes = notes.list_all()
    assert len(all_notes) == 1 and all_notes[0].uuid == created.uuid
    assert notes.get(all_notes[0].id).checklist[0].completed
    assert settings.load()[0].reveal_width == 29


def test_merge_replaces_uuid_and_preserves_current_only_and_settings(store):
    _, notes, settings, backup = store
    shared = notes.create(Note(uuid="shared", title="old"))
    notes.create(Note(uuid="current-only", title="keep"))
    settings.save(AppSettings(reveal_width=41))
    data = {
        "format_version": BACKUP_VERSION, "created_at": "now", "settings": AppSettings(reveal_width=11).to_dict(),
        "notes": [
            {"uuid": "shared", "title": "new", "body": "", "mode": "text", "color": "blue", "pinned": False, "created_at": "a", "updated_at": "b", "checklist": []},
            {"uuid": "backup-only", "title": "added", "body": "", "mode": "text", "color": "yellow", "pinned": False, "created_at": "a", "updated_at": "b", "checklist": []},
        ],
    }
    backup.restore(data, "merge")
    assert {n.uuid for n in notes.list_all()} == {"shared", "current-only", "backup-only"}
    assert notes.get_by_uuid("shared").title == "new"
    assert settings.load()[0].reveal_width == 41


@pytest.mark.parametrize("data", [None, {}, {"format_version": 999, "notes": [], "settings": {}}, {"format_version": 1, "notes": [{"uuid": "x", "mode": "bad"}], "settings": {}}])
def test_invalid_backup(data):
    with pytest.raises(BackupFormatError):
        validate_backup(data)


def test_restore_rolls_back_on_failure(store, monkeypatch):
    _, notes, _, backup = store
    original = notes.create(Note(uuid="original", title="safe"))
    data = backup.export_data()
    data["notes"].append({**data["notes"][0], "uuid": "second"})
    real = backup._note_from_backup
    calls = 0
    def fail_second(raw):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("boom")
        return real(raw)
    monkeypatch.setattr(backup, "_note_from_backup", fail_second)
    with pytest.raises(RuntimeError):
        backup.restore(data, "overwrite")
    assert [(n.uuid, n.title) for n in notes.list_all()] == [(original.uuid, "safe")]

