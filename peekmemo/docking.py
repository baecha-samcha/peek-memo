from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPoint, QPropertyAnimation, QRect, QTimer, Signal
from PySide6.QtGui import QGuiApplication

from .models import CollapseStrategy, DockSide, PanelState


MIN_HIT_WIDTH = 24


@dataclass(frozen=True)
class DockPositions:
    expanded_x: int
    collapsed_x: int


def calculate_dock_positions(screen_left: int, screen_width: int, panel_width: int, reveal_width: int, side: DockSide) -> DockPositions:
    right = screen_left + screen_width
    if side == DockSide.RIGHT:
        return DockPositions(right - panel_width, right - reveal_width)
    return DockPositions(screen_left, screen_left - panel_width + reveal_width)


def clamp_y(y: int, screen_top: int, screen_height: int, panel_height: int) -> int:
    return max(screen_top, min(y, screen_top + max(0, screen_height - panel_height)))


def choose_screen(screens: list[tuple[str, QRect]], saved_name: str, pointer: QPoint | None = None) -> tuple[str, QRect]:
    for name, rect in screens:
        if name == saved_name:
            return name, rect
    if pointer:
        return min(screens, key=lambda pair: _distance_to_rect(pointer, pair[1]))
    return screens[0]


def _distance_to_rect(point: QPoint, rect: QRect) -> int:
    dx = max(rect.left() - point.x(), 0, point.x() - rect.right())
    dy = max(rect.top() - point.y(), 0, point.y() - rect.bottom())
    return dx * dx + dy * dy


class EdgeController(QObject):
    state_changed = Signal(object)
    strategy_changed = Signal(object)
    dock_changed = Signal(str, object, int)

    def __init__(self, window, settings):
        super().__init__(window)
        self.window = window
        self.settings = settings
        self.state = PanelState.COLLAPSED
        self.applied_strategy = CollapseStrategy.MOVE if settings.collapse_strategy == CollapseStrategy.AUTO else settings.collapse_strategy
        self.animation = QPropertyAnimation(window, b"pos", self)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.animation.finished.connect(self._animation_finished)
        self.hide_timer = QTimer(self, singleShot=True)
        self.hide_timer.timeout.connect(lambda: self.collapse(suppress_expand=False))
        self.suppress_hover_expand = False
        self.drag_offset: QPoint | None = None
        window.installEventFilter(self)

    def screen(self):
        screens = QGuiApplication.screens()
        saved = next((s for s in screens if s.name() == self.settings.screen_name), None)
        return saved or self.window.screen() or QGuiApplication.primaryScreen()

    def place(self, collapsed: bool = True) -> None:
        screen = self.screen()
        rect = screen.availableGeometry()
        self.settings.screen_name = screen.name()
        y = clamp_y(self.settings.dock_y, rect.top(), rect.height(), self.settings.panel_height)
        self.settings.dock_y = y
        pos = calculate_dock_positions(rect.left(), rect.width(), self.settings.panel_width, self.settings.reveal_width, self.settings.dock_side)
        if self.applied_strategy == CollapseStrategy.RESIZE:
            width = max(MIN_HIT_WIDTH, self.settings.reveal_width) if collapsed else self.settings.panel_width
            x = rect.right() - width + 1 if self.settings.dock_side == DockSide.RIGHT else rect.left()
            self.window.setGeometry(x, y, width, self.settings.panel_height)
        else:
            self.window.resize(self.settings.panel_width, self.settings.panel_height)
            self.window.move(pos.collapsed_x if collapsed else pos.expanded_x, y)
        if hasattr(self.window, "set_collapsed_visual"):
            self.window.set_collapsed_visual(collapsed, self.applied_strategy == CollapseStrategy.RESIZE)
        self.state = PanelState.COLLAPSED if collapsed else PanelState.EXPANDED
        self.state_changed.emit(self.state)

    def expand(self) -> None:
        self.hide_timer.stop()
        if self.state in {PanelState.EXPANDED, PanelState.DRAGGING}:
            return
        self._animate(False)

    def collapse(self, suppress_expand: bool = True) -> None:
        self.hide_timer.stop()
        if self.state == PanelState.COLLAPSED:
            return
        if suppress_expand:
            self.suppress_hover_expand = True
            QTimer.singleShot(max(100, self.settings.animation_ms + 100), self._allow_hover_expand)
        self._animate(True)

    def _allow_hover_expand(self) -> None:
        self.suppress_hover_expand = False

    def schedule_collapse(self) -> None:
        if self.settings.auto_hide and not getattr(self.window, "note_pinned", False) and self.state == PanelState.EXPANDED:
            self.hide_timer.start(self.settings.hide_delay_ms)

    def _animate(self, collapsed: bool) -> None:
        self.animation.stop()
        if not collapsed and hasattr(self.window, "set_collapsed_visual"):
            self.window.set_collapsed_visual(False, self.applied_strategy == CollapseStrategy.RESIZE)
        screen_rect = self.screen().availableGeometry()
        y = clamp_y(self.window.y(), screen_rect.top(), screen_rect.height(), self.settings.panel_height)
        pos = calculate_dock_positions(screen_rect.left(), screen_rect.width(), self.settings.panel_width, self.settings.reveal_width, self.settings.dock_side)
        self.animation.setDuration(self.settings.animation_ms)
        if self.applied_strategy == CollapseStrategy.RESIZE:
            self.animation.setPropertyName(b"geometry")
            width = max(MIN_HIT_WIDTH, self.settings.reveal_width) if collapsed else self.settings.panel_width
            x = screen_rect.right() - width + 1 if self.settings.dock_side == DockSide.RIGHT else screen_rect.left()
            target = QRect(x, y, width, self.settings.panel_height)
            self.animation.setStartValue(self.window.geometry())
        else:
            self.animation.setPropertyName(b"pos")
            target = QPoint(pos.collapsed_x if collapsed else pos.expanded_x, y)
            self.animation.setStartValue(self.window.pos())
        self.animation.setEndValue(target)
        self.state = PanelState.COLLAPSING if collapsed else PanelState.EXPANDING
        self.state_changed.emit(self.state)
        if self.settings.animation_ms == 0:
            if self.applied_strategy == CollapseStrategy.RESIZE:
                self.window.setGeometry(target)
            else:
                self.window.move(target)
            self._animation_finished()
        else:
            self.animation.start()

    def _animation_finished(self) -> None:
        if self.state == PanelState.EXPANDING:
            self.state = PanelState.EXPANDED
            if self.settings.collapse_strategy == CollapseStrategy.AUTO and self.applied_strategy == CollapseStrategy.MOVE:
                expected = calculate_dock_positions(self.screen().availableGeometry().left(), self.screen().availableGeometry().width(), self.settings.panel_width, self.settings.reveal_width, self.settings.dock_side).expanded_x
                if abs(self.window.x() - expected) > 8:
                    self.applied_strategy = CollapseStrategy.RESIZE
                    self.strategy_changed.emit(self.applied_strategy)
                    self.place(False)
        elif self.state == PanelState.COLLAPSING:
            self.state = PanelState.COLLAPSED
            if hasattr(self.window, "set_collapsed_visual"):
                self.window.set_collapsed_visual(True, self.applied_strategy == CollapseStrategy.RESIZE)
        self.state_changed.emit(self.state)

    def start_drag(self, global_position: QPoint) -> None:
        self.animation.stop()
        self.state = PanelState.DRAGGING
        self.drag_offset = global_position - self.window.pos()

    def drag(self, global_position: QPoint) -> None:
        if self.drag_offset is not None:
            self.window.move(self.window.x(), global_position.y() - self.drag_offset.y())

    def finish_drag(self, global_position: QPoint) -> None:
        screens = QGuiApplication.screens()
        screen = min(screens, key=lambda s: _distance_to_rect(global_position, s.availableGeometry()))
        rect = screen.availableGeometry()
        self.settings.dock_side = DockSide.LEFT if abs(global_position.x() - rect.left()) <= abs(global_position.x() - rect.right()) else DockSide.RIGHT
        self.settings.screen_name = screen.name()
        self.settings.dock_y = clamp_y(self.window.y(), rect.top(), rect.height(), self.settings.panel_height)
        self.drag_offset = None
        self.dock_changed.emit(screen.name(), self.settings.dock_side, self.settings.dock_y)
        self.place(False)

    def eventFilter(self, watched, event):
        if watched is self.window:
            if event.type() == QEvent.Type.Enter:
                self.hide_timer.stop()
                if not self.suppress_hover_expand:
                    self.expand()
            elif event.type() == QEvent.Type.Leave:
                self.schedule_collapse()
        return super().eventFilter(watched, event)
