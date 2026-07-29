from PySide6.QtCore import QEvent, QObject, QRect, Signal
from PySide6.QtWidgets import QApplication

from peekmemo.docking import (
    MIN_HIT_WIDTH,
    calculate_move_geometries,
    calculate_resize_geometries,
    visible_and_hit_width,
    ScreenRegistry,
)
from peekmemo.models import CollapseStrategy, DockSide, PanelState
from peekmemo.widgets import MainWindow


def make_window(store, qtbot):
    _, notes, settings_repo, backup = store
    settings, warnings = settings_repo.load()
    window = MainWindow(notes, settings_repo, backup, settings, warnings)
    qtbot.addWidget(window)
    window.show()
    return window


def test_move_and_resize_geometry_separate_visual_from_hit_width():
    move = calculate_move_geometries(-1920, -100, 1920, 1080, 300, 420, 10, DockSide.RIGHT, 900)
    assert move.expanded.x == -300 and move.collapsed.x == -10
    assert move.expanded.y == 560
    resize = calculate_resize_geometries(-1920, -100, 1920, 1080, 300, 420, 10, DockSide.LEFT, -500)
    assert resize.collapsed == resize.collapsed.__class__(-1920, -100, MIN_HIT_WIDTH, 420)
    assert resize.visual_width == 10 and resize.hit_width == MIN_HIT_WIDTH
    assert visible_and_hit_width(40) == (40, 40)


def test_auto_strategy_falls_back_after_window_manager_correction(store, qtbot, monkeypatch):
    window = make_window(store, qtbot)
    window.settings.collapse_strategy = CollapseStrategy.AUTO
    window.edge.applied_strategy = CollapseStrategy.MOVE
    real_set_geometry = window.setGeometry

    def corrected(rect):
        if window.edge.applied_strategy == CollapseStrategy.MOVE:
            real_set_geometry(QRect(rect.x() + 100, rect.y(), rect.width(), rect.height()))
        else:
            real_set_geometry(rect)

    monkeypatch.setattr(window, "setGeometry", corrected)
    window.edge.hover_blocked_until_leave = True
    window.edge.place(True)
    qtbot.waitUntil(lambda: window.edge.applied_strategy == CollapseStrategy.RESIZE)
    assert window.edge.state == PanelState.COLLAPSED
    assert window.width() == max(MIN_HIT_WIDTH, window.settings.reveal_width)


def test_manual_collapse_wins_until_pointer_leaves(store, qtbot):
    window = make_window(store, qtbot)
    window.settings.animation_ms = 0
    window.edge.place(False)
    window.edge.collapse()
    assert window.edge.state == PanelState.COLLAPSED
    QApplication.sendEvent(window, QEvent(QEvent.Type.Enter))
    assert window.edge.state == PanelState.COLLAPSED
    QApplication.sendEvent(window, QEvent(QEvent.Type.Leave))
    QApplication.sendEvent(window, QEvent(QEvent.Type.Enter))
    assert window.edge.state == PanelState.COLLAPSED
    qtbot.waitUntil(lambda: not window.edge.hover_guard_timer.isActive(), timeout=1000)
    QApplication.sendEvent(window, QEvent(QEvent.Type.Leave))
    QApplication.sendEvent(window, QEvent(QEvent.Type.Enter))
    assert window.edge.state == PanelState.EXPANDED


def test_collapse_button_does_not_bounce_open_from_synthetic_hover(store, qtbot):
    window = make_window(store, qtbot)
    window.settings.animation_ms = 40
    window.edge.place(False)
    window.header.collapse_button.click()
    QApplication.sendEvent(window, QEvent(QEvent.Type.Leave))
    QApplication.sendEvent(window, QEvent(QEvent.Type.Enter))
    qtbot.wait(100)
    assert window.edge.state == PanelState.COLLAPSED


def test_screen_registry_tracks_new_and_removed_screen_signals(qtbot):
    class FakeScreen(QObject):
        geometryChanged = Signal(QRect)
        availableGeometryChanged = Signal(QRect)

        def __init__(self, name):
            super().__init__()
            self._name = name

        def name(self):
            return self._name

        def availableGeometry(self):
            return QRect(0, 0, 100, 100)

    class FakeApp(QObject):
        screenAdded = Signal(object)
        screenRemoved = Signal(object)

        def __init__(self, screens):
            super().__init__()
            self._screens = screens

        def screens(self):
            return self._screens

    first = FakeScreen("first")
    app = FakeApp([first])
    registry = ScreenRegistry(app)
    changes = []
    registry.changed.connect(lambda: changes.append(True))
    first.geometryChanged.emit(QRect(0, 0, 200, 200))
    second = FakeScreen("second")
    app._screens.append(second)
    app.screenAdded.emit(second)
    second.availableGeometryChanged.emit(QRect(0, 0, 300, 300))
    app._screens.remove(second)
    app.screenRemoved.emit(second)
    count_after_remove = len(changes)
    second.geometryChanged.emit(QRect(0, 0, 400, 400))
    assert len(changes) == count_after_remove
    assert registry.entries()[0][0] == "first"
