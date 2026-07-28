from peekmemo.backup import BackupService
from peekmemo.database import Database
from peekmemo.models import ChecklistItem, Note
from peekmemo.repositories import NoteRepository, SettingsRepository
from peekmemo.widgets import MainWindow


def services(path):
    db = Database(path).open()
    notes = NoteRepository(db)
    settings = SettingsRepository(db)
    return db, notes, settings, BackupService(db, notes, settings)


def test_checklist_relaunch_then_backup_restore(tmp_path, qtbot):
    path = tmp_path / "scenario.db"
    db, notes, settings_repo, backup = services(path)
    settings, warnings = settings_repo.load()
    window = MainWindow(notes, settings_repo, backup, settings, warnings)
    qtbot.addWidget(window)
    window.show()
    note = notes.create(
        Note(mode="checklist", checklist=[ChecklistItem(text="one"), ChecklistItem(text="two")])
    )
    window.open_note(note.id)
    window.editor.checklist.move_row(1, 0)
    window.editor.checklist.itemWidget(window.editor.checklist.item(0)).check.setChecked(True)
    window.force_quit = True
    window.close()
    db.close()

    reopened, notes2, settings2, backup2 = services(path)
    current_settings, current_warnings = settings2.load()
    second = MainWindow(notes2, settings2, backup2, current_settings, current_warnings)
    qtbot.addWidget(second)
    second.show()
    try:
        saved = notes2.get(note.id)
        assert [item.text for item in saved.checklist] == ["two", "one"]
        assert saved.checklist[0].completed
        exported = tmp_path / "backup.json"
        backup2.export_file(exported)
        notes2.delete(note.id)
        result = backup2.import_file(exported, "overwrite")
        assert result.safety_backup.exists()
        restored = notes2.list_all()[0]
        assert [item.text for item in notes2.get(restored.id).checklist] == ["two", "one"]
    finally:
        second.force_quit = True
        second.close()
        reopened.close()
