from PySide6.QtCore import Qt

from peekmemo.models import ChecklistItem, Note, PanelState
from peekmemo.widgets import MainWindow, ModeSwitchDialog


def make_window(store, qtbot):
    _, notes, settings_repo, backup = store
    settings, warnings = settings_repo.load()
    window = MainWindow(notes, settings_repo, backup, settings, warnings)
    qtbot.addWidget(window)
    window.show()
    return window, notes


def test_list_editor_navigation_and_debounced_save(store, qtbot):
    window, notes = make_window(store, qtbot)
    window.create_note()
    assert window.stack.currentWidget() is window.editor
    window.editor.title.setText("saved title")
    window.editor.body.setPlainText("saved body")
    qtbot.wait(360)
    assert notes.get(window.editor.note.id).title == "saved title"
    window.show_list()
    assert window.stack.currentWidget() is window.list_page
    window.open_note(notes.list_all()[0].id)
    assert window.editor.body.toPlainText() == "saved body"


def test_switch_mode_keep_and_convert(store, qtbot, monkeypatch):
    window, notes = make_window(store, qtbot)
    note = notes.create(Note(body="one\n\ntwo", checklist=[ChecklistItem(text="preserved")]))
    window.open_note(note.id)
    monkeypatch.setattr(ModeSwitchDialog, "choice", lambda self: ModeSwitchDialog.KEEP)
    window.switch_mode()
    kept = notes.get(note.id)
    assert kept.mode == "checklist" and kept.body == "one\n\ntwo" and kept.checklist[0].text == "preserved"
    window.switch_mode()
    window.switch_mode()
    monkeypatch.setattr(ModeSwitchDialog, "choice", lambda self: ModeSwitchDialog.CONVERT)
    # currently checklist after three transitions; convert to text
    window.switch_mode()
    assert notes.get(note.id).body == "preserved"


def test_switch_mode_cancel(store, qtbot, monkeypatch):
    window, notes = make_window(store, qtbot)
    note = notes.create(Note(body="unchanged"))
    window.open_note(note.id)
    monkeypatch.setattr(ModeSwitchDialog, "choice", lambda self: ModeSwitchDialog.CANCEL)
    window.switch_mode()
    assert notes.get(note.id).mode == "text"


def test_flush_before_navigation_and_close(store, qtbot):
    window, notes = make_window(store, qtbot)
    first = notes.create(Note(title="first")); second = notes.create(Note(title="second"))
    window.open_note(first.id)
    window.editor.title.setText("flushed")
    window.open_note(second.id)
    assert notes.get(first.id).title == "flushed"
    window.editor.title.setText("closing")
    window.force_quit = True
    window.close()
    assert notes.get(second.id).title == "closing"


def test_delete_cancels_pending_save(store, qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    window, notes = make_window(store, qtbot)
    note = notes.create(Note(title="delete")); window.open_note(note.id)
    window.editor.title.setText("late")
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.Yes)
    window.confirm_delete(note.id)
    qtbot.wait(350)
    assert notes.get(note.id) is None


def test_pin_blocks_timer_but_escape_style_collapse_does_not(store, qtbot):
    window, _ = make_window(store, qtbot)
    window.settings.animation_ms = 0
    window.edge.place(False)
    window.note_pinned = True
    window.edge.schedule_collapse()
    assert not window.edge.hide_timer.isActive()
    window.edge.collapse()
    assert window.edge.state == PanelState.COLLAPSED


def test_fast_animation_reversal(store, qtbot):
    window, _ = make_window(store, qtbot)
    window.settings.animation_ms = 80
    window.edge.place(True)
    window.edge.expand()
    window.edge.collapse()
    qtbot.wait(100)
    assert window.edge.state == PanelState.COLLAPSED

