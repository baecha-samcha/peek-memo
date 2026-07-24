from __future__ import annotations

from PySide6.QtGui import QColor, QPalette

from .models import ThemeMode


COLORS = {
    "yellow": "#F7C948", "rose": "#F28B82", "mint": "#81C995",
    "blue": "#8AB4F8", "violet": "#C58AF9", "gray": "#BDC1C6",
}


def is_dark_system(app) -> bool:
    return app.palette().color(QPalette.ColorRole.Window).lightness() < 128


def stylesheet(mode: ThemeMode, app) -> str:
    dark = mode == ThemeMode.DARK or (mode == ThemeMode.SYSTEM and is_dark_system(app))
    bg, card, text, muted, border, input_bg = (
        ("#17191D", "#22252B", "#F1F3F4", "#AAB0B7", "#3A3F47", "#1C1F24") if dark else
        ("#F7F8FA", "#FFFFFF", "#202124", "#687078", "#DADCE0", "#FFFFFF")
    )
    return f"""
    QWidget {{ color: {text}; font-family: 'Segoe UI', 'Noto Sans'; font-size: 13px; }}
    #panel {{ background: {bg}; border: 1px solid {border}; border-radius: 14px; }}
    #header {{ background: transparent; }}
    QLineEdit, QTextEdit, QListWidget, QComboBox, QSpinBox {{ background: {input_bg}; border: 1px solid {border}; border-radius: 8px; padding: 6px; }}
    QLineEdit:focus, QTextEdit:focus, QListWidget:focus, QComboBox:focus {{ border: 2px solid #4C8BF5; }}
    QPushButton, QToolButton {{ background: {card}; border: 1px solid {border}; border-radius: 8px; padding: 6px; }}
    QPushButton:hover, QToolButton:hover {{ border-color: #4C8BF5; }}
    QPushButton:checked, QToolButton:checked {{ background: #D7E6FF; color: #174EA6; border-color: #4C8BF5; }}
    QScrollBar:vertical {{ width: 8px; background: transparent; }}
    QScrollBar::handle:vertical {{ background: {muted}; border-radius: 4px; min-height: 24px; }}
    #noteCard {{ background: {card}; border: 1px solid {border}; border-radius: 10px; }}
    #muted {{ color: {muted}; }}
    #banner {{ background: #FFF3CD; color: #664D03; border-radius: 6px; padding: 5px; }}
    """
