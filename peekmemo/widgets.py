from __future__ import annotations

import logging
from dataclasses import fields

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QCloseEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QMainWindow, QMessageBox, QStackedWidget, QVBoxLayout, QWidget

from .backup import BackupService
from .docking import EdgeController
from .models import AppSettings, ChecklistItem, CollapseStrategy, NoteMode, PanelState
from .repositories import NoteRepository, SettingsRepository
from .theme import stylesheet
from .ui_common import Header, icon_button
from .ui_editor import ChecklistListWidget, ChecklistRow, EditorPage, ModeSwitchDialog
from .ui_list import NoteCard, NotesListPage
from .ui_settings import SettingsDialog

__all__ = [
    "MainWindow",
    "Header",
    "NoteCard",
    "NotesListPage",
    "ChecklistRow",
    "ChecklistListWidget",
    "EditorPage",
    "ModeSwitchDialog",
    "SettingsDialog",
    "icon_button",
]


class MainWindow(QMainWindow):
    def __init__(
        self,
        notes: NoteRepository,
        settings_repo: SettingsRepository,
        backup: BackupService,
        settings: AppSettings,
        settings_warnings: list[str] | None = None,
    ):
        super().__init__()
        self.notes_repo = notes
        self.settings_repo = settings_repo
        self.backup = backup
        self.settings = settings
        self.hotkey_status = "확인 중"
        self.note_pinned = False
        self.pending_note_id: int | None = None
        self.force_quit = False
        self.tray_available = False
        self._banner_token = 0
        self.setWindowTitle("PeekMemo")
        flags = Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
        if settings.always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMinimumSize(24, 200)
        root = QWidget()
        self.root_layout = QVBoxLayout(root)
        self.root_layout.setContentsMargins(3, 3, 3, 3)
        self.panel = QFrame()
        self.panel.setObjectName("panel")
        panel_layout = QVBoxLayout(self.panel)
        panel_layout.setContentsMargins(2, 2, 2, 2)
        panel_layout.setSpacing(0)
        self.header = Header()
        panel_layout.addWidget(self.header)
        self.banner = QLabel()
        self.banner.setObjectName("banner")
        self.banner.setAccessibleName("상태 알림")
        self.banner.setWordWrap(True)
        self.banner.hide()
        panel_layout.addWidget(self.banner)
        self.stack = QStackedWidget()
        self.list_page = NotesListPage(settings)
        self.editor = EditorPage()
        self.stack.addWidget(self.list_page)
        self.stack.addWidget(self.editor)
        panel_layout.addWidget(self.stack, 1)
        QWidget.setTabOrder(self.header.settings_button, self.header.collapse_button)
        QWidget.setTabOrder(self.header.collapse_button, self.list_page.search)
        self.root_layout.addWidget(self.panel)
        self.setCentralWidget(root)
        self.save_timer = QTimer(self, interval=300, singleShot=True)
        self.save_timer.timeout.connect(self.flush_save)
        self.edge = EdgeController(self, settings)
        self.edge.dock_changed.connect(lambda *_: self._save_settings("도킹 위치"))
        self.header.drag_started.connect(self.edge.start_drag)
        self.header.dragged.connect(self.edge.drag)
        self.header.drag_finished.connect(self.edge.finish_drag)
        self.header.collapse_button.clicked.connect(lambda: self.edge.collapse())
        self.header.settings_button.clicked.connect(self.open_settings)
        self.list_page.new_requested.connect(self.create_note)
        self.list_page.note_opened.connect(self.open_note)
        self.list_page.delete_requested.connect(self.confirm_delete)
        self.list_page.preferences_changed.connect(lambda: self._save_settings("목록 설정"))
        self.editor.back_requested.connect(self.show_list)
        self.editor.delete_requested.connect(self.confirm_delete)
        self.editor.dirty.connect(self.schedule_save)
        self.editor.mode_requested.connect(self.switch_mode)
        self.save_shortcut = QShortcut(QKeySequence("Ctrl+S"), self, activated=self.flush_save)
        self.escape_shortcut = QShortcut(QKeySequence("Escape"), self, activated=self.edge.collapse)
        self.close_shortcut = QShortcut(QKeySequence("Ctrl+W"), self, activated=self.edge.collapse)
        self.reload_notes()
        try:
            last_exists = bool(settings.last_note_id and notes.get(settings.last_note_id))
        except Exception as exc:
            logging.getLogger(__name__).exception("Failed to load last note")
            last_exists = False
            self.show_banner(f"마지막 메모를 읽지 못했습니다: {exc}", timeout=0)
        if settings.open_last_note and settings.last_view == "editor" and last_exists:
            self.open_note(settings.last_note_id)
        else:
            self.show_list(save=False)
        if settings_warnings:
            self.show_banner(" ".join(settings_warnings))

    def set_tray_available(self, available: bool) -> None:
        self.tray_available = available

    def set_collapsed_visual(self, collapsed: bool, resize_hit_area: bool = False) -> None:
        """Draw only reveal_width while retaining a transparent 24 px hit target."""
        extra = max(0, 24 - self.settings.reveal_width) if collapsed and resize_hit_area else 0
        if collapsed and self.settings.dock_side.value == "right":
            self.root_layout.setContentsMargins(extra, 0, 0, 0)
        elif collapsed:
            self.root_layout.setContentsMargins(0, 0, extra, 0)
        else:
            self.root_layout.setContentsMargins(3, 3, 3, 3)

    def initialize_position(self) -> None:
        self.edge.place(True)

    def show_banner(self, text: str, timeout: int = 8000) -> None:
        self._banner_token += 1
        token = self._banner_token
        self.banner.setText(text)
        self.banner.show()
        if timeout:
            QTimer.singleShot(timeout, lambda: self._hide_banner(token))

    def _hide_banner(self, token: int) -> None:
        if token == self._banner_token:
            self.banner.hide()

    def _save_settings(self, context: str = "설정") -> bool:
        try:
            self.settings_repo.save(self.settings)
            return True
        except Exception as exc:
            logging.getLogger(__name__).exception("Failed to save settings (%s)", context)
            self.show_banner(f"{context}을(를) 저장하지 못했습니다. 앱은 계속 사용할 수 있습니다: {exc}", timeout=0)
            return False

    def reload_notes(self) -> bool:
        try:
            self.list_page.set_notes(self.notes_repo.list_all())
            return True
        except Exception as exc:
            logging.getLogger(__name__).exception("Failed to list notes")
            self.show_banner(f"메모 목록을 읽지 못했습니다. 앱은 계속 사용할 수 있습니다: {exc}", timeout=0)
            return False

    def create_note(self) -> None:
        if not self.flush_save():
            return
        try:
            note = self.notes_repo.create()
        except Exception as exc:
            logging.getLogger(__name__).exception("Failed to create note")
            self.show_banner(f"새 메모를 저장하지 못했습니다: {exc}", timeout=0)
            return
        self.reload_notes()
        self.open_note(note.id)
        self.editor.title.setFocus()

    def open_note(self, note_id: int | None) -> None:
        if note_id is None or not self.flush_save():
            return
        try:
            note = self.notes_repo.get(note_id)
        except Exception as exc:
            logging.getLogger(__name__).exception("Failed to open note %s", note_id)
            self.show_banner(f"메모를 읽지 못했습니다: {exc}", timeout=0)
            return
        if not note:
            self.show_banner("메모를 찾을 수 없습니다.")
            self.show_list()
            return
        self.editor.load_note(note)
        self.note_pinned = note.pinned
        self.stack.setCurrentWidget(self.editor)
        self.settings.last_note_id = note.id
        self.settings.last_view = "editor"
        self._save_settings("마지막 메모")

    def show_list(self, save: bool = True) -> None:
        if save and not self.flush_save():
            return
        self.note_pinned = False
        self.stack.setCurrentWidget(self.list_page)
        self.settings.last_view = "list"
        self._save_settings("마지막 화면")
        self.reload_notes()

    def schedule_save(self) -> None:
        note = self.editor.collect()
        if note and note.id:
            self.pending_note_id = note.id
            self.note_pinned = note.pinned
            self.save_timer.start()

    def flush_save(self) -> bool:
        if not self.save_timer.isActive() and self.pending_note_id is None:
            return True
        self.save_timer.stop()
        note = self.editor.collect()
        expected = self.pending_note_id
        if not note or note.id != expected:
            self.pending_note_id = None
            return True
        try:
            saved = self.notes_repo.save_with_items(note)
        except Exception as exc:
            logging.getLogger(__name__).exception("Failed to save note %s", expected)
            # Keep the pending ID so Ctrl+S or a later edit can retry.
            self.pending_note_id = expected
            self.show_banner(f"메모를 저장하지 못했습니다. 내용을 유지한 채 다시 시도할 수 있습니다: {exc}", timeout=0)
            return False
        if not saved:
            # A delayed callback for a deleted note is intentionally ignored.
            self.pending_note_id = None
            return True
        self.pending_note_id = None
        self.editor.update_modified(note.updated_at)
        self.reload_notes()
        return True

    def switch_mode(self) -> None:
        note = self.editor.collect()
        if not note or not self.flush_save():
            return
        choice = ModeSwitchDialog(self).choice()
        if choice == ModeSwitchDialog.CANCEL:
            return
        target = NoteMode.CHECKLIST if note.mode == NoteMode.TEXT else NoteMode.TEXT
        if choice == ModeSwitchDialog.CONVERT:
            if target == NoteMode.CHECKLIST:
                # Replace only the target representation; body remains available
                # when the user later returns to text mode.
                note.checklist = [
                    ChecklistItem(text=line.strip(), position=index)
                    for index, line in enumerate(line for line in note.body.splitlines() if line.strip())
                ]
            else:
                # Replace only text body; checklist remains stored independently.
                note.body = "\n".join(
                    item.text for item in sorted(note.checklist, key=lambda item: item.position)
                )
        note.mode = target
        self.editor.load_note(note)
        self.pending_note_id = note.id
        self.flush_save()

    def confirm_delete(self, note_id: int) -> None:
        if (
            QMessageBox.question(
                self, "메모 삭제", "이 메모를 삭제할까요? 이 작업은 되돌릴 수 없습니다."
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        was_pending = self.pending_note_id == note_id
        if was_pending:
            self.save_timer.stop()
        try:
            deleted = self.notes_repo.delete(note_id)
        except Exception as exc:
            logging.getLogger(__name__).exception("Failed to delete note %s", note_id)
            self.show_banner(f"메모를 삭제하지 못했습니다: {exc}", timeout=0)
            if was_pending:
                self.save_timer.start()
            return
        if not deleted:
            if was_pending:
                self.save_timer.start()
            return
        if was_pending:
            self.pending_note_id = None
        if self.editor.note and self.editor.note.id == note_id:
            self.editor.note = None
        if self.settings.last_note_id == note_id:
            self.settings.last_note_id = None
        self.list_page.select_note(None, focus=False)
        self.show_list(save=False)

    def open_settings(self) -> None:
        if not self.flush_save():
            return
        dialog = SettingsDialog(
            self.settings,
            self.settings_repo,
            self.backup,
            self.hotkey_status,
            self.edge.applied_strategy,
            self,
        )
        dialog.settings_applied.connect(self.apply_settings)
        dialog.quit_requested.connect(self.quit_application)
        dialog.exec()

    def apply_settings(self) -> None:
        try:
            refreshed, warnings = self.settings_repo.load()
        except Exception as exc:
            logging.getLogger(__name__).exception("Failed to reload settings")
            self.show_banner(f"설정을 다시 읽지 못했습니다: {exc}", timeout=0)
            return
        for field in fields(AppSettings):
            setattr(self.settings, field.name, getattr(refreshed, field.name))
        self.edge.applied_strategy = (
            CollapseStrategy.MOVE
            if self.settings.collapse_strategy == CollapseStrategy.AUTO
            else self.settings.collapse_strategy
        )
        self.setWindowOpacity(self.settings.opacity / 100)
        flags = Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
        if self.settings.always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.show()
        self.edge.place(False)
        app = QApplication.instance()
        app.setStyleSheet(stylesheet(self.settings.theme, app))
        self.reload_notes()
        if self.stack.currentWidget() is self.editor and self.editor.note:
            refreshed_note = self.notes_repo.get(self.editor.note.id)
            if refreshed_note:
                self.editor.load_note(refreshed_note)
            else:
                self.show_list(save=False)
        if warnings:
            self.show_banner(" ".join(warnings))

    def set_hotkey_status(self, available: bool, reason: str) -> None:
        self.hotkey_status = "사용 가능" if available else f"사용 불가 ({reason})"
        if not available:
            self.show_banner(
                f"전역 단축키를 사용할 수 없습니다 ({reason}). 앱은 계속 사용할 수 있습니다."
            )

    def toggle_panel(self) -> None:
        if self.edge.state in {PanelState.COLLAPSED, PanelState.COLLAPSING}:
            self.show()
            self.edge.hover_blocked_until_leave = False
            self.edge.hover_guard_timer.stop()
            self.edge.expand()
            self.raise_()
            self.activateWindow()
        else:
            self.edge.collapse()

    def quit_application(self) -> None:
        self.force_quit = True
        self.flush_save()
        self._save_settings("종료 전 설정")
        QApplication.quit()

    def closeEvent(self, event: QCloseEvent) -> None:
        saved = self.flush_save()
        if not saved and not self.force_quit:
            event.ignore()
            return
        self._save_settings("창 닫기 전 설정")
        if self.force_quit or not self.tray_available:
            event.accept()
        else:
            event.ignore()
            self.edge.collapse()
