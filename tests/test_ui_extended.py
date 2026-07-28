from PySide6.QtCore import Qt

from peekmemo.models import ChecklistItem, Note, NoteColor
from peekmemo.ui_editor import ChecklistRow
from peekmemo.ui_list import NotesListPage
from peekmemo.widgets import MainWindow


def make_window(store, qtbot):
    _, notes, settings_repo, backup = store
    settings, warnings = settings_repo.load()
    window = MainWindow(notes, settings_repo, backup, settings, warnings)
    qtbot.addWidget(window)
    window.show()
    return window, notes


def test_bare_delete_requires_real_list_selection(qtbot):
    from peekmemo.models import AppSettings

    page = NotesListPage(AppSettings())
    qtbot.addWidget(page)
    page.set_notes([Note(id=1, title="first"), Note(id=2, title="second")])
    deleted = []
    page.delete_requested.connect(deleted.append)
    page.show()
    page.setFocus()
    qtbot.keyClick(page, Qt.Key.Key_Delete)
    assert deleted == []
    qtbot.keyClick(page, Qt.Key.Key_Down)
    selected = page.selected_note_id
    qtbot.keyClick(page.card_by_id[selected], Qt.Key.Key_Delete)
    assert deleted == [selected]
    page.search.setFocus()
    qtbot.keyClick(page.search, Qt.Key.Key_Delete)
    assert deleted == [selected]


def test_empty_list_and_empty_search_have_distinct_messages(qtbot):
    from peekmemo.models import AppSettings

    page = NotesListPage(AppSettings())
    qtbot.addWidget(page)
    page.set_notes([])
    assert "메모가 없습니다" in page.empty.text()
    page.set_notes([Note(id=1, title="exists")])
    page.search.setText("missing")
    assert "검색 결과가 없습니다" in page.empty.text()


def test_color_menu_names_check_and_accessibility(store, qtbot):
    window, notes = make_window(store, qtbot)
    note = notes.create(Note(color=NoteColor.YELLOW))
    window.open_note(note.id)
    assert len(window.editor.color_actions) == 6
    assert window.editor.color_actions[NoteColor.YELLOW].isChecked()
    window.editor.choose_color(NoteColor.VIOLET)
    assert "보라" in window.editor.color.text()
    assert "보라" in window.editor.color.accessibleName()
    window.flush_save()
    assert notes.get(note.id).color == NoteColor.VIOLET


def test_checklist_move_keeps_widgets_and_saves_contiguous_positions(store, qtbot):
    window, notes = make_window(store, qtbot)
    note = notes.create(
        Note(
            mode="checklist",
            checklist=[ChecklistItem(text="a"), ChecklistItem(text="b"), ChecklistItem(text="c")],
        )
    )
    window.open_note(note.id)
    widgets = {
        window.editor.checklist.itemWidget(window.editor.checklist.item(row))
        for row in range(window.editor.checklist.count())
    }
    assert window.editor.checklist.move_row(0, 2)
    assert all(
        isinstance(window.editor.checklist.itemWidget(window.editor.checklist.item(row)), ChecklistRow)
        for row in range(3)
    )
    assert {
        window.editor.checklist.itemWidget(window.editor.checklist.item(row))
        for row in range(3)
    } == widgets
    window.flush_save()
    saved = notes.get(note.id)
    assert [item.text for item in saved.checklist] == ["b", "c", "a"]
    assert [item.position for item in saved.checklist] == [0, 1, 2]


def test_save_failure_keeps_editor_usable_and_retries(store, qtbot, monkeypatch):
    window, notes = make_window(store, qtbot)
    note = notes.create(Note(title="old"))
    window.open_note(note.id)
    window.editor.title.setText("new")
    real_save = notes.save_with_items
    calls = 0

    def fail_once(value):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise OSError("disk unavailable")
        return real_save(value)

    monkeypatch.setattr(notes, "save_with_items", fail_once)
    assert window.flush_save() is False
    assert window.pending_note_id == note.id
    assert window.editor.title.text() == "new"
    assert window.flush_save() is True
    assert notes.get(note.id).title == "new"


def test_save_updates_time_without_moving_cursor(store, qtbot):
    window, notes = make_window(store, qtbot)
    note = notes.create(Note(body="abcdef"))
    window.open_note(note.id)
    window.editor.body.setFocus()
    focus_before = window.editor.body.hasFocus()
    cursor = window.editor.body.textCursor()
    cursor.setPosition(3)
    window.editor.body.setTextCursor(cursor)
    window.editor.body.insertPlainText("X")
    assert window.flush_save()
    assert window.editor.body.hasFocus() == focus_before
    assert window.editor.body.textCursor().position() == 4
    assert "수정:" in window.editor.modified.text()
