from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QActionGroup, QDropEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QLabel,
)

from .models import ChecklistItem, NOTE_COLOR_NAMES, Note, NoteColor, NoteMode
from .theme import COLORS
from .ui_common import icon_button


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
        QWidget.setTabOrder(self.check, self.edit)
        QWidget.setTabOrder(self.edit, self.delete)

    def _update(self) -> None:
        self.model.completed = self.check.isChecked()
        self.model.text = self.edit.text()
        self._apply_strike()
        self.changed.emit()

    def _apply_strike(self) -> None:
        font = self.edit.font()
        font.setStrikeOut(self.check.isChecked())
        self.edit.setFont(font)


class ChecklistListWidget(QListWidget):
    """Internal-move list that explicitly keeps each row widget attached."""

    reordered = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)

    def move_row(self, source: int, target: int) -> bool:
        if source < 0 or source >= self.count() or target < 0 or target >= self.count() or source == target:
            return False
        item = self.item(source)
        widget = self.itemWidget(item)
        self.removeItemWidget(item)
        item = self.takeItem(source)
        self.insertItem(target, item)
        if widget is not None:
            self.setItemWidget(item, widget)
        self.setCurrentItem(item)
        self.reordered.emit()
        return True

    def dropEvent(self, event: QDropEvent) -> None:
        if event.source() is not self or self.currentRow() < 0:
            super().dropEvent(event)
            return
        source = self.currentRow()
        index = self.indexAt(event.position().toPoint())
        if not index.isValid():
            target = self.count() - 1
        else:
            target = index.row()
            rect = self.visualRect(index)
            if event.position().y() > rect.center().y():
                target += 1
        if source < target:
            target -= 1
        target = max(0, min(self.count() - 1, target))
        moved = self.move_row(source, target)
        if moved:
            event.acceptProposedAction()
        else:
            event.ignore()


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
        self.mode.setToolTip("일반 메모와 체크리스트 형식 전환")
        self.mode.setAccessibleName("메모 형식 전환")
        self.color = icon_button("● 노랑", "메모 색상 선택")
        self.color_menu = QMenu(self.color)
        self.color_menu.setAccessibleName("메모 색상 선택 목록")
        self.color_group = QActionGroup(self.color_menu)
        self.color_group.setExclusive(True)
        self.color_actions = {}
        for color in NoteColor:
            action = self.color_menu.addAction(f"● {NOTE_COLOR_NAMES[color]}")
            action.setCheckable(True)
            action.setToolTip(f"메모 색상을 {NOTE_COLOR_NAMES[color]}으로 변경")
            action.triggered.connect(lambda checked=False, selected=color: self.choose_color(selected))
            self.color_group.addAction(action)
            self.color_actions[color] = action
        self.color.setMenu(self.color_menu)
        self.color.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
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
        self.checklist = ChecklistListWidget()
        self.checklist.setAccessibleName("체크리스트")
        self.checklist.reordered.connect(self._emit_dirty)
        self.add_item = QPushButton("＋ 항목 추가")
        self.add_item.setToolTip("새 체크리스트 항목 추가")
        self.add_item.setAccessibleName("체크리스트 항목 추가")
        checklist_layout.addWidget(self.checklist, 1)
        checklist_layout.addWidget(self.add_item)
        self.content_stack.addWidget(checklist_page)
        layout.addWidget(self.content_stack, 1)
        self.modified = QLabel()
        self.modified.setObjectName("muted")
        self.modified.setAccessibleName("마지막 수정 시각")
        layout.addWidget(self.modified)
        self.back.clicked.connect(self.back_requested)
        self.delete.clicked.connect(self._delete)
        self.mode.clicked.connect(self.mode_requested)
        self.pin.toggled.connect(self._emit_dirty)
        self.title.textChanged.connect(self._emit_dirty)
        self.body.textChanged.connect(self._emit_dirty)
        self.add_item.clicked.connect(lambda: self.add_check_item(ChecklistItem()))
        QWidget.setTabOrder(self.back, self.mode)
        QWidget.setTabOrder(self.mode, self.color)
        QWidget.setTabOrder(self.color, self.pin)
        QWidget.setTabOrder(self.pin, self.delete)
        QWidget.setTabOrder(self.delete, self.title)
        QWidget.setTabOrder(self.title, self.body)

    def load_note(self, note: Note) -> None:
        self.loading = True
        self.note = note
        self.title.setText(note.title)
        self.body.setPlainText(note.body)
        self.pin.setChecked(note.pinned)
        self.pin.setText("고정됨" if note.pinned else "핀")
        self.pin.setAccessibleName("메모 고정 해제" if note.pinned else "메모 고정")
        self.checklist.clear()
        for item in note.checklist:
            self.add_check_item(item, mark_dirty=False)
        checklist_mode = note.mode == NoteMode.CHECKLIST
        self.content_stack.setCurrentIndex(1 if checklist_mode else 0)
        QWidget.setTabOrder(self.title, self.checklist if checklist_mode else self.body)
        QWidget.setTabOrder(self.checklist, self.add_item)
        self.mode.setText("일반 메모로 전환" if checklist_mode else "체크리스트로 전환")
        self._update_color_ui()
        self.update_modified(note.updated_at)
        self.loading = False

    def update_modified(self, updated_at: str) -> None:
        try:
            value = datetime.fromisoformat(updated_at).astimezone().strftime("수정: %Y-%m-%d %H:%M:%S")
        except ValueError:
            value = f"수정: {updated_at}"
        self.modified.setText(value)

    def collect(self) -> Note | None:
        if not self.note:
            return None
        self.note.title = self.title.text()
        self.note.body = self.body.toPlainText()
        self.note.pinned = self.pin.isChecked()
        items: list[ChecklistItem] = []
        for row_index in range(self.checklist.count()):
            widget = self.checklist.itemWidget(self.checklist.item(row_index))
            if isinstance(widget, ChecklistRow):
                widget.model.position = row_index
                items.append(widget.model)
        self.note.checklist = items
        return self.note

    def add_check_item(self, model: ChecklistItem, mark_dirty: bool = True) -> None:
        item = QListWidgetItem()
        item.setFlags(
            item.flags()
            | Qt.ItemFlag.ItemIsDragEnabled
            | Qt.ItemFlag.ItemIsDropEnabled
            | Qt.ItemFlag.ItemIsSelectable
        )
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
        for row_index in range(self.checklist.count()):
            item = self.checklist.item(row_index)
            if self.checklist.itemWidget(item) is row_widget:
                self.checklist.removeItemWidget(item)
                self.checklist.takeItem(row_index)
                row_widget.deleteLater()
                self._emit_dirty()
                break

    def _emit_dirty(self, *args) -> None:
        if not self.loading:
            self.pin.setText("고정됨" if self.pin.isChecked() else "핀")
            self.pin.setAccessibleName("메모 고정 해제" if self.pin.isChecked() else "메모 고정")
            self.dirty.emit()

    def _delete(self) -> None:
        if self.note and self.note.id:
            self.delete_requested.emit(self.note.id)

    def choose_color(self, color: NoteColor | str) -> None:
        if not self.note:
            return
        chosen = NoteColor(color)
        if NoteColor(self.note.color) == chosen:
            return
        self.note.color = chosen
        self._update_color_ui()
        self._emit_dirty()

    def _update_color_ui(self) -> None:
        if not self.note:
            return
        color = NoteColor(self.note.color)
        name = NOTE_COLOR_NAMES[color]
        self.color.setText(f"● {name}")
        self.color.setStyleSheet(f"color: {COLORS[color.value]}; font-size: 14px")
        self.color.setAccessibleName(f"메모 색상 선택, 현재 {name}")
        self.color.setToolTip(f"메모 색상 선택 (현재 {name})")
        for candidate, action in self.color_actions.items():
            action.setChecked(candidate == color)

    def _pick_color(self) -> None:
        self.color_menu.popup(self.color.mapToGlobal(QPoint(0, self.color.height())))


class ModeSwitchDialog(QMessageBox):
    KEEP = 1
    CONVERT = 2
    CANCEL = 0

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("메모 형식 전환")
        self.setText("다른 형식으로 전환할 방법을 선택하세요.")
        self.setInformativeText(
            "내용 유지는 두 형식의 내용을 각각 보존합니다. 변환은 현재 내용을 대상 형식으로 교체합니다."
        )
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
