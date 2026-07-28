from __future__ import annotations

from PySide6.QtCore import Qt

from .models import NoteColor, ThemeMode


COLORS = {
    NoteColor.YELLOW.value: "#F7C948",
    NoteColor.ROSE.value: "#F28B82",
    NoteColor.MINT.value: "#81C995",
    NoteColor.BLUE.value: "#8AB4F8",
    NoteColor.VIOLET.value: "#C58AF9",
    NoteColor.GRAY.value: "#BDC1C6",
}


def is_dark_system(app) -> bool:
    """Use the OS color-scheme hint; unknown schemes intentionally mean light."""
    try:
        scheme = app.styleHints().colorScheme()
        return scheme == Qt.ColorScheme.Dark
    except (AttributeError, RuntimeError):
        return False


def stylesheet(mode: ThemeMode, app) -> str:
    dark = mode == ThemeMode.DARK or (mode == ThemeMode.SYSTEM and is_dark_system(app))
    bg, card, text, muted, border, input_bg, selected = (
        ("#17191D", "#22252B", "#F1F3F4", "#AAB0B7", "#3A3F47", "#1C1F24", "#283A55")
        if dark
        else ("#F7F8FA", "#FFFFFF", "#202124", "#687078", "#DADCE0", "#FFFFFF", "#E8F0FE")
    )
    return f"""
    QWidget {{ color: {text}; font-family: 'Segoe UI', 'Noto Sans', sans-serif; font-size: 13px; }}
    #panel {{ background: {bg}; border: 1px solid {border}; border-radius: 14px; }}
    #header {{ background: transparent; }}
    QLineEdit, QTextEdit, QListWidget, QComboBox, QSpinBox {{ background: {input_bg}; border: 1px solid {border}; border-radius: 8px; padding: 6px; selection-background-color: #4C8BF5; selection-color: white; }}
    QLineEdit:focus, QTextEdit:focus, QListWidget:focus, QComboBox:focus, QSpinBox:focus {{ border: 2px solid #4C8BF5; }}
    QPushButton, QToolButton {{ background: {card}; border: 1px solid {border}; border-radius: 8px; padding: 6px; }}
    QPushButton:hover, QToolButton:hover {{ border-color: #4C8BF5; }}
    QPushButton:focus, QToolButton:focus, QCheckBox:focus {{ border: 2px solid #4C8BF5; outline: none; }}
    QPushButton:checked, QToolButton:checked {{ background: #D7E6FF; color: #174EA6; border-color: #4C8BF5; }}
    QMenu {{ background: {card}; border: 1px solid {border}; padding: 4px; }}
    QMenu::item {{ padding: 7px 18px 7px 8px; }}
    QMenu::item:selected {{ background: {selected}; }}
    QScrollBar:vertical {{ width: 8px; background: transparent; }}
    QScrollBar::handle:vertical {{ background: {muted}; border-radius: 4px; min-height: 24px; }}
    #noteCard {{ background: {card}; border: 1px solid {border}; border-radius: 10px; }}
    #noteCard[selected="true"] {{ background: {selected}; border: 2px solid #4C8BF5; }}
    #muted {{ color: {muted}; }}
    #banner {{ background: #FFF3CD; color: #664D03; border-radius: 6px; padding: 5px; }}
    """
