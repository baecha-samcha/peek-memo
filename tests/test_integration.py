from peekmemo.backup import BackupService
from peekmemo.database import Database
from peekmemo.repositories import NoteRepository, SettingsRepository
from peekmemo.widgets import MainWindow


def test_create_edit_shutdown_relaunch_persists(tmp_path, qtbot):
    path = tmp_path / "integration.db"
    db = Database(path).open()
    notes = NoteRepository(db); settings_repo = SettingsRepository(db)
    settings, warnings = settings_repo.load()
    first = MainWindow(notes, settings_repo, BackupService(db, notes, settings_repo), settings, warnings)
    qtbot.addWidget(first); first.show()
    first.create_note()
    note_id = first.editor.note.id
    first.editor.title.setText("재실행 뒤에도 유지")
    first.editor.body.setPlainText("오프라인 저장 내용")
    first.force_quit = True; first.close(); db.close()

    reopened = Database(path).open()
    notes2 = NoteRepository(reopened); settings2 = SettingsRepository(reopened)
    loaded_settings, loaded_warnings = settings2.load()
    second = MainWindow(notes2, settings2, BackupService(reopened, notes2, settings2), loaded_settings, loaded_warnings)
    qtbot.addWidget(second); second.show()
    try:
        assert second.stack.currentWidget() is second.editor
        assert second.editor.note.id == note_id
        assert second.editor.title.text() == "재실행 뒤에도 유지"
        assert second.editor.body.toPlainText() == "오프라인 저장 내용"
    finally:
        second.force_quit = True; second.close(); reopened.close()

