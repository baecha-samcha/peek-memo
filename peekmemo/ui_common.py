from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QAbstractButton, QFrame, QHBoxLayout, QLabel, QToolButton


def icon_button(text: str, tooltip: str, parent=None) -> QToolButton:
    button = QToolButton(parent)
    button.setText(text)
    button.setToolTip(tooltip)
    button.setAccessibleName(tooltip)
    button.setAutoRaise(False)
    button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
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
        self.settings_button = icon_button("⚙", "설정 열기", self)
        self.collapse_button = icon_button("›", "패널 접기", self)
        layout.addWidget(self.settings_button)
        layout.addWidget(self.collapse_button)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        child = self.childAt(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and not isinstance(child, QAbstractButton):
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
