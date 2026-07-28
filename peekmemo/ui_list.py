from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .models import AppSettings, NOTE_COLOR_NAMES, Note, NoteColor, SortMode
from .repositories import filter_and_sort_notes
from .theme import COLORS


class NoteCard(QFrame):
    clicked = Signal(int)

    def __init__(self, note: Note, parent=None):
        super().__init__(parent)
        self.note_id = note.id
        self.setObjectName("noteCard")
        self.setProperty("selected", False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        color = NoteColor(note.color)
        color_name = NOTE_COLOR_NAMES[color]
        self.setStyleSheet(
            f"QFrame#noteCard {{ border-left: 5px solid {COLORS[color.value]}; }}"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 7, 8, 7)
        title_text = note.title.strip() or "제목 없음"
        title = QLabel(("📌 " if note.pinned else "") + title_text)
        title.setStyleSheet("font-weight: 600")
        layout.addWidget(title)

        if note.mode == "checklist" and note.checklist:
            first = note.checklist[0]
            preview_text = ("☑ " if first.completed else "☐ ") + (first.text.strip() or "빈 항목")
        elif note.mode == "checklist":
            preview_text = "체크리스트 항목 없음"
        else:
            preview_text = next((line.strip() for line in note.body.splitlines() if line.strip()), "내용 없음")
        preview = QLabel(preview_text)
        preview.setObjectName("muted")
        preview.setWordWrap(False)
        layout.addWidget(preview)

        metadata = QLabel(f"색상: {color_name} · {'핀 고정' if note.pinned else '고정 안 됨'}")
        metadata.setObjectName("muted")
        layout.addWidget(metadata)
        try:
            modified = datetime.fromisoformat(note.updated_at).astimezone().strftime("%m/%d %H:%M")
        except ValueError:
            modified = note.updated_at
        time_label = QLabel(modified)
        time_label.setObjectName("muted")
        time_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        layout.addWidget(time_label)
        self.setAccessibleName(
            f"{'고정된 ' if note.pinned else ''}메모, {title_text}, {color_name}, {preview_text}, 수정 {modified}"
        )

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)
        if selected:
            self.setAccessibleDescription("선택됨")
        else:
            self.setAccessibleDescription("")

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.note_id is not None:
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self.clicked.emit(self.note_id)
            event.accept()
            return
        super().mousePressEvent(event)


class NotesListPage(QWidget):
    note_opened = Signal(int)
    new_requested = Signal()
    delete_requested = Signal(int)
    preferences_changed = Signal()

    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.notes: list[Note] = []
        self.visible_ids: list[int] = []
        self.card_by_id: dict[int, NoteCard] = {}
        self.selected_note_id: int | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 8)
        search_row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("메모 검색")
        self.search.setAccessibleName("메모 검색")
        self.new_button = QPushButton("＋ 새 메모")
        self.new_button.setToolTip("새 메모 만들기")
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
        self.pin_first.setAccessibleName("고정된 메모 먼저 표시")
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
        self.empty = QLabel()
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setObjectName("muted")
        layout.addWidget(self.empty)
        self.search.textChanged.connect(self.refresh)
        self.sort.currentIndexChanged.connect(self._sort_changed)
        self.pin_first.toggled.connect(self._pin_changed)
        self.new_button.clicked.connect(self.new_requested)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        QWidget.setTabOrder(self.search, self.new_button)
        QWidget.setTabOrder(self.new_button, self.sort)
        QWidget.setTabOrder(self.sort, self.pin_first)

    def set_notes(self, notes: list[Note]) -> None:
        self.notes = notes
        self.refresh()

    def refresh(self) -> None:
        while self.cards.count():
            item = self.cards.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        visible = filter_and_sort_notes(
            self.notes, self.search.text(), self.sort.currentData(), self.pin_first.isChecked()
        )
        self.visible_ids = [note.id for note in visible if note.id is not None]
        self.card_by_id = {}
        if self.selected_note_id not in self.visible_ids:
            self.selected_note_id = None
        for note in visible:
            card = NoteCard(note)
            if note.id is not None:
                self.card_by_id[note.id] = card
            card.clicked.connect(self._activate_card)
            card.installEventFilter(self)
            card.set_selected(note.id == self.selected_note_id)
            self.cards.addWidget(card)
        focus_widgets = [self.pin_first, *self.card_by_id.values()]
        for first, second in zip(focus_widgets, focus_widgets[1:]):
            QWidget.setTabOrder(first, second)
        self.cards.addStretch()
        if not self.notes:
            self.empty.setText("메모가 없습니다.\n새 메모를 만들어 보세요.")
        else:
            self.empty.setText("검색 결과가 없습니다.\n다른 검색어를 입력해 보세요.")
        self.empty.setVisible(not visible)
        self.scroll.setVisible(bool(visible))

    def select_note(self, note_id: int | None, focus: bool = True) -> None:
        if note_id not in self.visible_ids:
            note_id = None
        self.selected_note_id = note_id
        for card_id, card in self.card_by_id.items():
            card.set_selected(card_id == note_id)
        if focus and note_id is not None:
            self.card_by_id[note_id].setFocus(Qt.FocusReason.OtherFocusReason)

    def _activate_card(self, note_id: int) -> None:
        self.select_note(note_id, focus=False)
        self.note_opened.emit(note_id)

    def _sort_changed(self) -> None:
        data = self.sort.currentData()
        if data is None:
            return
        self.settings.sort_mode = SortMode(data)
        self.refresh()
        self.preferences_changed.emit()

    def _pin_changed(self, checked: bool) -> None:
        self.settings.pin_first = checked
        self.refresh()
        self.preferences_changed.emit()

    def _navigate(self, offset: int) -> None:
        if not self.visible_ids:
            return
        if self.selected_note_id not in self.visible_ids:
            index = 0 if offset >= 0 else len(self.visible_ids) - 1
        else:
            index = max(0, min(len(self.visible_ids) - 1, self.visible_ids.index(self.selected_note_id) + offset))
        self.select_note(self.visible_ids[index])

    def _handle_key(self, event: QKeyEvent) -> bool:
        if event.key() in {Qt.Key.Key_Down, Qt.Key.Key_Right}:
            self._navigate(1)
            return True
        if event.key() in {Qt.Key.Key_Up, Qt.Key.Key_Left}:
            self._navigate(-1)
            return True
        if event.key() in {Qt.Key.Key_Return, Qt.Key.Key_Enter} and self.selected_note_id is not None:
            self.note_opened.emit(self.selected_note_id)
            return True
        if event.key() == Qt.Key.Key_Delete and self.selected_note_id is not None:
            self.delete_requested.emit(self.selected_note_id)
            return True
        return False

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self._handle_key(event):
            event.accept()
            return
        super().keyPressEvent(event)

    def eventFilter(self, watched, event):
        if watched in self.card_by_id.values():
            if event.type() == QEvent.Type.FocusIn:
                self.select_note(watched.note_id, focus=False)
            elif event.type() == QEvent.Type.KeyPress and self._handle_key(event):
                event.accept()
                return True
        return super().eventFilter(watched, event)
