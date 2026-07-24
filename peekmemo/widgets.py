from __future__ import annotations

from datetime import datetime
from functools import partial

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence, QMouseEvent, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QColorDialog, QComboBox, QDialog,
    QDialogButtonBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton,
    QScrollArea, QSlider, QSpinBox, QStackedWidget, QSystemTrayIcon, QTextEdit,
    QToolButton, QVBoxLayout, QWidget,
)

from .backup import BackupFormatError, BackupService
from .docking import EdgeController
from .models import AppSettings, ChecklistItem, CollapseStrategy, DockSide, Note, SortMode, ThemeMode
from .platform import set_autostart
from .repositories import NoteRepository, SettingsRepository, filter_and_sort_notes
from .theme import COLORS


def icon_button(text: str, tooltip: str, parent=None) -> QToolButton:
    button = QToolButton(parent)
    button.setText(text)
    button.setToolTip(tooltip)
    button.setAccessibleName(tooltip)
    button.setAutoRaise(False)
    return button


class Header(QFrame):
    drag_started = Signal(object)
    dragged = Signal(object)
    drag_finished = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("header")
        self._dragging = False
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 2)
        title = QLabel("PeekMemo")
        title.setStyleSheet("font-weight: 700; font-size: 14px")
        layout.addWidget(title)
        layout.addStretch()
        self.settings_button = icon_button("⚙", "설정", self)
        self.collapse_button = icon_button("›", "패널 접기", self)
        layout.addWidget(self.settings_button)
        layout.addWidget(self.collapse_button)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and not self.childAt(event.position().toPoint()):
            self._dragging = True
            self.drag_started.emit(event.globalPosition().toPoint())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            self.dragged.emit(event.globalPosition().toPoint())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            self._dragging = False
            self.drag_finished.emit(event.globalPosition().toPoint())
            event.accept()
            return
        super().mouseReleaseEvent(event)


class NoteCard(QFrame):
    clicked = Signal(int)

    def __init__(self, note: Note, parent=None):
        super().__init__(parent)
        self.note_id = note.id
        self.setObjectName("noteCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(f"QFrame#noteCard {{ border-left: 5px solid {COLORS.get(note.color, COLORS['yellow'])}; }}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 7, 8, 7)
        row = QHBoxLayout()
        title = QLabel(("고정됨 · " if note.pinned else "") + (note.title.strip() or "제목 없음"))
        title.setStyleSheet("font-weight: 600")
        title.setAccessibleName(("고정된 메모 " if note.pinned else "메모 ") + (note.title or "제목 없음"))
        row.addWidget(title)
        layout.addLayout(row)
        preview_text = next((line.strip() for line in note.body.splitlines() if line.strip()), "")
        if note.mode == "checklist":
            preview_text = "체크리스트"
        preview = QLabel(preview_text or "내용 없음")
        preview.setObjectName("muted")
        preview.setWordWrap(False)
        layout.addWidget(preview)
        try:
            modified = datetime.fromisoformat(note.updated_at).astimezone().strftime("%m/%d %H:%M")
        except ValueError:
            modified = note.updated_at
        time_label = QLabel(modified)
        time_label.setObjectName("muted")
        time_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        layout.addWidget(time_label)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.note_id is not None:
            self.clicked.emit(self.note_id)
        super().mousePressEvent(event)


class NotesListPage(QWidget):
    note_opened = Signal(int)
    new_requested = Signal()
    delete_requested = Signal(int)

    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.notes: list[Note] = []
        self.visible_ids: list[int] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 8)
        search_row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("메모 검색")
        self.search.setAccessibleName("메모 검색")
        self.new_button = QPushButton("＋ 새 메모")
        self.new_button.setAccessibleName("새 메모 만들기")
        search_row.addWidget(self.search, 1)
        search_row.addWidget(self.new_button)
        layout.addLayout(search_row)
        sort_row = QHBoxLayout()
        self.sort = QComboBox()
        self.sort.setAccessibleName("정렬 방식")
        self.sort.addItem("최근 수정순", SortMode.MODIFIED.value)
        self.sort.addItem("생성순", SortMode.CREATED.value)
        self.sort.addItem("제목순", SortMode.TITLE.value)
        self.sort.setCurrentIndex(max(0, self.sort.findData(settings.sort_mode.value)))
        self.pin_first = QCheckBox("고정 우선")
        self.pin_first.setChecked(settings.pin_first)
        sort_row.addWidget(self.sort)
        sort_row.addWidget(self.pin_first)
        sort_row.addStretch()
        layout.addLayout(sort_row)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.content = QWidget()
        self.cards = QVBoxLayout(self.content)
        self.cards.setContentsMargins(0, 0, 0, 0)
        self.cards.setSpacing(7)
        self.scroll.setWidget(self.content)
        layout.addWidget(self.scroll, 1)
        self.empty = QLabel("메모가 없습니다.\n새 메모를 만들어 보세요.")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setObjectName("muted")
        layout.addWidget(self.empty)
        self.search.textChanged.connect(self.refresh)
        self.sort.currentIndexChanged.connect(self._sort_changed)
        self.pin_first.toggled.connect(self._pin_changed)
        self.new_button.clicked.connect(self.new_requested)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def set_notes(self, notes: list[Note]) -> None:
        self.notes = notes
        self.refresh()

    def refresh(self) -> None:
        while self.cards.count():
            item = self.cards.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        visible = filter_and_sort_notes(self.notes, self.search.text(), self.sort.currentData(), self.pin_first.isChecked())
        self.visible_ids = [n.id for n in visible if n.id is not None]
        for note in visible:
            card = NoteCard(note)
            card.clicked.connect(self.note_opened)
            self.cards.addWidget(card)
        self.cards.addStretch()
        self.empty.setVisible(not visible)
        self.scroll.setVisible(bool(visible))

    def _sort_changed(self) -> None:
        self.settings.sort_mode = SortMode(self.sort.currentData())
        self.refresh()

    def _pin_changed(self, checked: bool) -> None:
        self.settings.pin_first = checked
        self.refresh()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Delete and self.hasFocus() and self.visible_ids:
            self.delete_requested.emit(self.visible_ids[0])
            event.accept()
            return
        super().keyPressEvent(event)


class ChecklistRow(QWidget):
    changed = Signal()
    delete_requested = Signal(object)

    def __init__(self, item: ChecklistItem, parent=None):
        super().__init__(parent)
        self.model = item
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 2, 2, 2)
        self.check = QCheckBox()
        self.check.setChecked(item.completed)
        self.check.setAccessibleName("완료 상태")
        self.edit = QLineEdit(item.text)
        self.edit.setPlaceholderText("할 일")
        self.edit.setAccessibleName("체크리스트 항목")
        self.delete = icon_button("×", "항목 삭제")
        row.addWidget(self.check)
        row.addWidget(self.edit, 1)
        row.addWidget(self.delete)
        self.check.toggled.connect(self._update)
        self.edit.textChanged.connect(self._update)
        self.delete.clicked.connect(lambda: self.delete_requested.emit(self))
        self._apply_strike()

    def _update(self) -> None:
        self.model.completed = self.check.isChecked()
        self.model.text = self.edit.text()
        self._apply_strike()
        self.changed.emit()

    def _apply_strike(self) -> None:
        font = self.edit.font()
        font.setStrikeOut(self.check.isChecked())
        self.edit.setFont(font)


class EditorPage(QWidget):
    back_requested = Signal()
    delete_requested = Signal(int)
    dirty = Signal()
    mode_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.note: Note | None = None
        self.loading = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 3, 8, 8)
        toolbar = QHBoxLayout()
        self.back = icon_button("←", "목록으로 돌아가기")
        self.mode = QPushButton("체크리스트로 전환")
        self.mode.setAccessibleName("메모 형식 전환")
        self.color = icon_button("●", "메모 색상 선택")
        self.pin = icon_button("핀", "메모 고정")
        self.pin.setCheckable(True)
        self.delete = icon_button("🗑", "메모 삭제")
        toolbar.addWidget(self.back)
        toolbar.addWidget(self.mode)
        toolbar.addStretch()
        toolbar.addWidget(self.color)
        toolbar.addWidget(self.pin)
        toolbar.addWidget(self.delete)
        layout.addLayout(toolbar)
        self.title = QLineEdit()
        self.title.setPlaceholderText("제목")
        self.title.setAccessibleName("메모 제목")
        self.title.setStyleSheet("font-size: 17px; font-weight: 600")
        layout.addWidget(self.title)
        self.content_stack = QStackedWidget()
        self.body = QTextEdit()
        self.body.setPlaceholderText("메모를 입력하세요")
        self.body.setAccessibleName("메모 본문")
        self.content_stack.addWidget(self.body)
        checklist_page = QWidget()
        checklist_layout = QVBoxLayout(checklist_page)
        checklist_layout.setContentsMargins(0, 0, 0, 0)
        self.checklist = QListWidget()
        self.checklist.setAccessibleName("체크리스트")
        self.checklist.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.checklist.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.checklist.model().rowsMoved.connect(lambda *args: self._emit_dirty())
        self.add_item = QPushButton("＋ 항목 추가")
        checklist_layout.addWidget(self.checklist, 1)
        checklist_layout.addWidget(self.add_item)
        self.content_stack.addWidget(checklist_page)
        layout.addWidget(self.content_stack, 1)
        self.modified = QLabel()
        self.modified.setObjectName("muted")
        layout.addWidget(self.modified)
        self.back.clicked.connect(self.back_requested)
        self.delete.clicked.connect(self._delete)
        self.mode.clicked.connect(self.mode_requested)
        self.color.clicked.connect(self._pick_color)
        self.pin.toggled.connect(self._emit_dirty)
        self.title.textChanged.connect(self._emit_dirty)
        self.body.textChanged.connect(self._emit_dirty)
        self.add_item.clicked.connect(lambda: self.add_check_item(ChecklistItem()))

    def load_note(self, note: Note) -> None:
        self.loading = True
        self.note = note
        self.title.setText(note.title)
        self.body.setPlainText(note.body)
        self.pin.setChecked(note.pinned)
        self.pin.setText("고정됨" if note.pinned else "핀")
        self.checklist.clear()
        for item in note.checklist:
            self.add_check_item(item, mark_dirty=False)
        checklist_mode = note.mode == "checklist"
        self.content_stack.setCurrentIndex(1 if checklist_mode else 0)
        self.mode.setText("일반 메모로 전환" if checklist_mode else "체크리스트로 전환")
        self.color.setStyleSheet(f"color: {COLORS.get(note.color, COLORS['yellow'])}; font-size: 18px")
        try:
            value = datetime.fromisoformat(note.updated_at).astimezone().strftime("수정: %Y-%m-%d %H:%M")
        except ValueError:
            value = f"수정: {note.updated_at}"
        self.modified.setText(value)
        self.loading = False

    def collect(self) -> Note | None:
        if not self.note:
            return None
        self.note.title = self.title.text()
        self.note.body = self.body.toPlainText()
        self.note.pinned = self.pin.isChecked()
        items: list[ChecklistItem] = []
        for row in range(self.checklist.count()):
            widget = self.checklist.itemWidget(self.checklist.item(row))
            if isinstance(widget, ChecklistRow):
                widget.model.position = row
                items.append(widget.model)
        self.note.checklist = items
        return self.note

    def add_check_item(self, model: ChecklistItem, mark_dirty: bool = True) -> None:
        item = QListWidgetItem()
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsDragEnabled | Qt.ItemFlag.ItemIsDropEnabled)
        row = ChecklistRow(model)
        row.changed.connect(self._emit_dirty)
        row.delete_requested.connect(self._remove_row)
        item.setSizeHint(QSize(100, 40))
        self.checklist.addItem(item)
        self.checklist.setItemWidget(item, row)
        if mark_dirty:
            row.edit.setFocus()
            self._emit_dirty()

    def _remove_row(self, row_widget: ChecklistRow) -> None:
        for row in range(self.checklist.count()):
            if self.checklist.itemWidget(self.checklist.item(row)) is row_widget:
                self.checklist.takeItem(row)
                self._emit_dirty()
                break

    def _emit_dirty(self, *args) -> None:
        if not self.loading:
            self.pin.setText("고정됨" if self.pin.isChecked() else "핀")
            self.dirty.emit()

    def _delete(self) -> None:
        if self.note and self.note.id:
            self.delete_requested.emit(self.note.id)

    def _pick_color(self) -> None:
        if not self.note:
            return
        names = list(COLORS)
        current = names.index(self.note.color) if self.note.color in names else 0
        self.note.color = names[(current + 1) % len(names)]
        self.color.setStyleSheet(f"color: {COLORS[self.note.color]}; font-size: 18px")
        self._emit_dirty()


class ModeSwitchDialog(QMessageBox):
    KEEP = 1
    CONVERT = 2
    CANCEL = 0

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("메모 형식 전환")
        self.setText("다른 형식으로 전환할 방법을 선택하세요.")
        self.setInformativeText("내용 유지는 두 형식의 내용을 각각 보존합니다. 변환은 현재 내용을 대상 형식으로 복사합니다.")
        self.keep = self.addButton("내용 유지", QMessageBox.ButtonRole.AcceptRole)
        self.convert = self.addButton("현재 내용을 변환", QMessageBox.ButtonRole.ActionRole)
        self.cancel_button = self.addButton("취소", QMessageBox.ButtonRole.RejectRole)

    def choice(self) -> int:
        self.exec()
        if self.clickedButton() is self.keep:
            return self.KEEP
        if self.clickedButton() is self.convert:
            return self.CONVERT
        return self.CANCEL


class SettingsDialog(QDialog):
    settings_applied = Signal()
    quit_requested = Signal()

    def __init__(self, settings: AppSettings, settings_repo: SettingsRepository, backup: BackupService, hotkey_status: str, applied_strategy: CollapseStrategy, parent=None):
        super().__init__(parent)
        self.settings, self.repo, self.backup = settings, settings_repo, backup
        self.setWindowTitle("PeekMemo 설정")
        self.setMinimumWidth(430)
        outer = QVBoxLayout(self)
        form = QFormLayout()
        self.side = QComboBox(); self.side.addItem("오른쪽", "right"); self.side.addItem("왼쪽", "left")
        self.side.setCurrentIndex(self.side.findData(settings.dock_side.value))
        self.strategy = QComboBox(); self.strategy.addItem("자동", "auto"); self.strategy.addItem("위치 이동", "move"); self.strategy.addItem("창 크기 변경", "resize")
        self.strategy.setCurrentIndex(self.strategy.findData(settings.collapse_strategy.value))
        self.reveal = QSpinBox(); self.reveal.setRange(10, 50); self.reveal.setValue(settings.reveal_width); self.reveal.setSuffix(" px")
        self.width = QSpinBox(); self.width.setRange(260, 600); self.width.setValue(settings.panel_width); self.width.setSuffix(" px")
        self.height = QSpinBox(); self.height.setRange(320, 900); self.height.setValue(settings.panel_height); self.height.setSuffix(" px")
        self.delay = QSpinBox(); self.delay.setRange(100, 5000); self.delay.setValue(settings.hide_delay_ms); self.delay.setSuffix(" ms")
        self.animation = QSpinBox(); self.animation.setRange(0, 1000); self.animation.setValue(settings.animation_ms); self.animation.setSuffix(" ms")
        self.opacity = QSpinBox(); self.opacity.setRange(40, 100); self.opacity.setValue(settings.opacity); self.opacity.setSuffix(" %")
        self.theme = QComboBox(); self.theme.addItem("시스템", "system"); self.theme.addItem("라이트", "light"); self.theme.addItem("다크", "dark")
        self.theme.setCurrentIndex(self.theme.findData(settings.theme.value))
        self.auto_hide = QCheckBox("사용"); self.auto_hide.setChecked(settings.auto_hide)
        self.always_top = QCheckBox("사용"); self.always_top.setChecked(settings.always_on_top)
        self.open_last = QCheckBox("사용"); self.open_last.setChecked(settings.open_last_note)
        self.autostart = QCheckBox("Linux 로그인 시 시작"); self.autostart.setChecked(settings.autostart)
        for label, widget in (("도킹 방향", self.side), ("접기 방식", self.strategy), ("노출 폭", self.reveal), ("패널 너비", self.width), ("패널 높이", self.height), ("자동 숨김 지연", self.delay), ("애니메이션", self.animation), ("불투명도", self.opacity), ("테마", self.theme), ("자동 숨김", self.auto_hide), ("항상 위", self.always_top), ("마지막 메모 열기", self.open_last), ("자동 실행", self.autostart)):
            form.addRow(label, widget)
        outer.addLayout(form)
        applied = QLabel("현재 적용 방식: " + ("위치 이동" if applied_strategy == CollapseStrategy.MOVE else "창 크기 변경"))
        applied.setObjectName("muted"); outer.addWidget(applied)
        hotkey = QLabel("전역 단축키 Ctrl+Alt+M: " + (hotkey_status or "확인 중"))
        hotkey.setWordWrap(True); hotkey.setObjectName("muted"); outer.addWidget(hotkey)
        files = QHBoxLayout()
        export = QPushButton("백업 내보내기")
        restore = QPushButton("백업 복원")
        merge = QPushButton("백업 병합")
        files.addWidget(export); files.addWidget(restore); files.addWidget(merge)
        outer.addLayout(files)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        quit_button = QPushButton("앱 종료")
        buttons.addButton(quit_button, QDialogButtonBox.ButtonRole.DestructiveRole)
        outer.addWidget(buttons)
        buttons.accepted.connect(self.apply)
        buttons.rejected.connect(self.reject)
        quit_button.clicked.connect(self.quit_requested)
        export.clicked.connect(self._export)
        restore.clicked.connect(partial(self._restore, "overwrite"))
        merge.clicked.connect(partial(self._restore, "merge"))

    def apply(self) -> None:
        old_autostart = self.settings.autostart
        self.settings.dock_side = DockSide(self.side.currentData())
        self.settings.collapse_strategy = CollapseStrategy(self.strategy.currentData())
        self.settings.reveal_width = self.reveal.value(); self.settings.panel_width = self.width.value(); self.settings.panel_height = self.height.value()
        self.settings.hide_delay_ms = self.delay.value(); self.settings.animation_ms = self.animation.value(); self.settings.opacity = self.opacity.value()
        self.settings.theme = ThemeMode(self.theme.currentData()); self.settings.auto_hide = self.auto_hide.isChecked(); self.settings.always_on_top = self.always_top.isChecked()
        self.settings.open_last_note = self.open_last.isChecked(); self.settings.autostart = self.autostart.isChecked()
        if old_autostart != self.settings.autostart:
            try:
                set_autostart(self.settings.autostart)
            except OSError as exc:
                self.settings.autostart = old_autostart
                QMessageBox.warning(self, "자동 실행 실패", str(exc))
        self.repo.save(self.settings)
        self.settings_applied.emit()
        self.accept()

    def _export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "백업 저장", "peekmemo-backup.json", "JSON (*.json)")
        if path:
            try:
                self.backup.export_file(path)
                QMessageBox.information(self, "백업 완료", "백업 파일을 저장했습니다.")
            except OSError as exc:
                QMessageBox.warning(self, "백업 실패", str(exc))

    def _restore(self, mode: str) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "백업 선택", "", "JSON (*.json)")
        if not path:
            return
        prompt = "현재 메모와 설정을 백업으로 교체합니다." if mode == "overwrite" else "같은 UUID 메모만 백업 내용으로 교체합니다."
        if QMessageBox.question(self, "복원 확인", prompt) != QMessageBox.StandardButton.Yes:
            return
        try:
            self.backup.import_file(path, mode)
            QMessageBox.information(self, "복원 완료", "복원이 완료되었습니다.")
            self.settings_applied.emit()
        except (OSError, ValueError, BackupFormatError) as exc:
            QMessageBox.warning(self, "복원 실패", str(exc))


class MainWindow(QMainWindow):
    def __init__(self, notes: NoteRepository, settings_repo: SettingsRepository, backup: BackupService, settings: AppSettings, settings_warnings: list[str] | None = None):
        super().__init__()
        self.notes_repo, self.settings_repo, self.backup, self.settings = notes, settings_repo, backup, settings
        self.hotkey_status = "확인 중"
        self.note_pinned = False
        self.pending_note_id: int | None = None
        self.force_quit = False
        self.setWindowTitle("PeekMemo")
        flags = Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
        if settings.always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMinimumSize(24, 200)
        root = QWidget(); self.root_layout = QVBoxLayout(root); self.root_layout.setContentsMargins(3, 3, 3, 3)
        self.panel = QFrame(); self.panel.setObjectName("panel")
        panel_layout = QVBoxLayout(self.panel); panel_layout.setContentsMargins(2, 2, 2, 2); panel_layout.setSpacing(0)
        self.header = Header(); panel_layout.addWidget(self.header)
        self.banner = QLabel(); self.banner.setObjectName("banner"); self.banner.setWordWrap(True); self.banner.hide(); panel_layout.addWidget(self.banner)
        self.stack = QStackedWidget(); self.list_page = NotesListPage(settings); self.editor = EditorPage()
        self.stack.addWidget(self.list_page); self.stack.addWidget(self.editor); panel_layout.addWidget(self.stack, 1)
        self.root_layout.addWidget(self.panel); self.setCentralWidget(root)
        self.save_timer = QTimer(self, interval=300, singleShot=True); self.save_timer.timeout.connect(self.flush_save)
        self.edge = EdgeController(self, settings)
        self.edge.dock_changed.connect(lambda *_: self.settings_repo.save(self.settings))
        self.header.drag_started.connect(self.edge.start_drag); self.header.dragged.connect(self.edge.drag); self.header.drag_finished.connect(self.edge.finish_drag)
        self.header.collapse_button.clicked.connect(lambda: self.edge.collapse()); self.header.settings_button.clicked.connect(self.open_settings)
        self.list_page.new_requested.connect(self.create_note); self.list_page.note_opened.connect(self.open_note); self.list_page.delete_requested.connect(self.confirm_delete)
        self.editor.back_requested.connect(self.show_list); self.editor.delete_requested.connect(self.confirm_delete); self.editor.dirty.connect(self.schedule_save); self.editor.mode_requested.connect(self.switch_mode)
        QShortcut(QKeySequence("Ctrl+S"), self, activated=self.flush_save)
        QShortcut(QKeySequence("Escape"), self, activated=self.edge.collapse)
        QShortcut(QKeySequence("Ctrl+W"), self, activated=self.edge.collapse)
        self.reload_notes()
        if settings.open_last_note and settings.last_view == "editor" and settings.last_note_id and notes.get(settings.last_note_id):
            self.open_note(settings.last_note_id)
        else:
            self.show_list(save=False)
        if settings_warnings:
            self.show_banner(" ".join(settings_warnings))

    def set_collapsed_visual(self, collapsed: bool, resize_hit_area: bool = False) -> None:
        """Keep a transparent 24 px hit target while drawing only reveal_width."""
        extra = max(0, 24 - self.settings.reveal_width) if collapsed and resize_hit_area else 0
        if collapsed and self.settings.dock_side == DockSide.RIGHT:
            self.root_layout.setContentsMargins(extra, 0, 0, 0)
        elif collapsed:
            self.root_layout.setContentsMargins(0, 0, extra, 0)
        else:
            self.root_layout.setContentsMargins(3, 3, 3, 3)

    def initialize_position(self) -> None:
        self.edge.place(True)

    def show_banner(self, text: str, timeout: int = 8000) -> None:
        self.banner.setText(text); self.banner.show()
        if timeout:
            QTimer.singleShot(timeout, self.banner.hide)

    def reload_notes(self) -> None:
        self.list_page.set_notes(self.notes_repo.list_all())

    def create_note(self) -> None:
        self.flush_save()
        note = self.notes_repo.create()
        self.reload_notes(); self.open_note(note.id)
        self.editor.title.setFocus()

    def open_note(self, note_id: int) -> None:
        self.flush_save()
        note = self.notes_repo.get(note_id)
        if not note:
            self.show_banner("메모를 찾을 수 없습니다.")
            self.show_list()
            return
        self.editor.load_note(note); self.note_pinned = note.pinned
        self.stack.setCurrentWidget(self.editor)
        self.settings.last_note_id = note.id; self.settings.last_view = "editor"; self.settings_repo.save(self.settings)

    def show_list(self, save: bool = True) -> None:
        if save:
            self.flush_save()
        self.note_pinned = False; self.stack.setCurrentWidget(self.list_page)
        self.settings.last_view = "list"; self.settings_repo.save(self.settings); self.reload_notes()

    def schedule_save(self) -> None:
        note = self.editor.collect()
        if note and note.id:
            self.pending_note_id = note.id
            self.note_pinned = note.pinned
            self.save_timer.start()

    def flush_save(self) -> None:
        if not self.save_timer.isActive() and self.pending_note_id is None:
            return
        self.save_timer.stop()
        note = self.editor.collect()
        expected = self.pending_note_id
        self.pending_note_id = None
        if not note or note.id != expected or not self.notes_repo.save_with_items(note):
            return
        self.reload_notes()

    def switch_mode(self) -> None:
        note = self.editor.collect()
        if not note:
            return
        self.flush_save()
        choice = ModeSwitchDialog(self).choice()
        if choice == ModeSwitchDialog.CANCEL:
            return
        target = "checklist" if note.mode == "text" else "text"
        if choice == ModeSwitchDialog.CONVERT:
            if target == "checklist":
                note.checklist = [ChecklistItem(text=line.strip(), position=i) for i, line in enumerate(note.body.splitlines()) if line.strip()]
            else:
                note.body = "\n".join(item.text for item in sorted(note.checklist, key=lambda i: i.position))
        note.mode = target
        self.editor.load_note(note)
        self.pending_note_id = note.id
        self.flush_save()

    def confirm_delete(self, note_id: int) -> None:
        if QMessageBox.question(self, "메모 삭제", "이 메모를 삭제할까요? 이 작업은 되돌릴 수 없습니다.") != QMessageBox.StandardButton.Yes:
            return
        if self.pending_note_id == note_id:
            self.save_timer.stop(); self.pending_note_id = None
        self.notes_repo.delete(note_id)
        if self.editor.note and self.editor.note.id == note_id:
            self.editor.note = None
        if self.settings.last_note_id == note_id:
            self.settings.last_note_id = None
        self.show_list(save=False)

    def open_settings(self) -> None:
        self.flush_save()
        dialog = SettingsDialog(self.settings, self.settings_repo, self.backup, self.hotkey_status, self.edge.applied_strategy, self)
        dialog.settings_applied.connect(self.apply_settings)
        dialog.quit_requested.connect(self.quit_application)
        dialog.exec()

    def apply_settings(self) -> None:
        refreshed, warnings = self.settings_repo.load()
        for name, value in refreshed.to_dict().items():
            if name in {"dock_side", "theme", "collapse_strategy", "sort_mode"}:
                continue
            setattr(self.settings, name, value)
        self.settings.dock_side = refreshed.dock_side; self.settings.theme = refreshed.theme; self.settings.collapse_strategy = refreshed.collapse_strategy; self.settings.sort_mode = refreshed.sort_mode
        self.edge.applied_strategy = CollapseStrategy.MOVE if self.settings.collapse_strategy == CollapseStrategy.AUTO else self.settings.collapse_strategy
        self.setWindowOpacity(self.settings.opacity / 100)
        flags = Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
        if self.settings.always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags); self.show(); self.edge.place(False)
        QApplication.instance().setStyleSheet(__import__("peekmemo.theme", fromlist=["stylesheet"]).stylesheet(self.settings.theme, QApplication.instance()))
        self.reload_notes()
        if warnings:
            self.show_banner(" ".join(warnings))

    def set_hotkey_status(self, available: bool, reason: str) -> None:
        self.hotkey_status = "사용 가능" if available else f"사용 불가 ({reason})"
        if not available:
            self.show_banner("전역 단축키를 사용할 수 없습니다. 앱은 계속 사용할 수 있습니다.")

    def toggle_panel(self) -> None:
        from .models import PanelState
        if self.edge.state in {PanelState.COLLAPSED, PanelState.COLLAPSING}:
            self.edge.expand(); self.show(); self.raise_(); self.activateWindow()
        else:
            self.edge.collapse()

    def quit_application(self) -> None:
        self.force_quit = True; self.flush_save(); self.settings_repo.save(self.settings)
        QApplication.quit()

    def closeEvent(self, event: QCloseEvent) -> None:
        self.flush_save(); self.settings_repo.save(self.settings)
        if self.force_quit:
            event.accept()
        else:
            event.ignore(); self.edge.collapse()
