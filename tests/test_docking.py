from PySide6.QtCore import QPoint, QRect

from peekmemo.docking import MIN_HIT_WIDTH, calculate_dock_positions, choose_screen, clamp_y
from peekmemo.models import DockSide


def test_left_and_right_formulas_with_negative_monitor():
    left = calculate_dock_positions(-1920, 1920, 300, 20, DockSide.LEFT)
    right = calculate_dock_positions(-1920, 1920, 300, 20, DockSide.RIGHT)
    assert left.expanded_x == -1920 and left.collapsed_x == -2200
    assert right.expanded_x == -300 and right.collapsed_x == -20


def test_y_clamps_to_safe_area():
    assert clamp_y(-100, 10, 800, 420) == 10
    assert clamp_y(900, 10, 800, 420) == 390
    assert clamp_y(100, 10, 800, 900) == 10


def test_choose_saved_screen_and_removed_fallback():
    screens = [("one", QRect(0, 0, 100, 100)), ("two", QRect(100, 0, 100, 100))]
    assert choose_screen(screens, "two")[0] == "two"
    assert choose_screen(screens, "missing")[0] == "one"
    assert choose_screen(screens, "missing", QPoint(190, 50))[0] == "two"
    assert MIN_HIT_WIDTH >= 24

