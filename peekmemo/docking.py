from __future__ import annotations

from dataclasses import dataclass
from functools import partial

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPoint, QPropertyAnimation, QRect, QTimer, Signal
from PySide6.QtGui import QCursor, QGuiApplication

from .models import CollapseStrategy, DockSide, PanelState


MIN_HIT_WIDTH = 24


@dataclass(frozen=True, slots=True)
class DockPositions:
    expanded_x: int
    collapsed_x: int


@dataclass(frozen=True, slots=True)
class RectGeometry:
    x: int
    y: int
    width: int
    height: int

    def to_qrect(self) -> QRect:
        return QRect(self.x, self.y, self.width, self.height)


@dataclass(frozen=True, slots=True)
class DockGeometries:
    expanded: RectGeometry
    collapsed: RectGeometry
    visual_width: int
    hit_width: int


def visible_and_hit_width(reveal_width: int) -> tuple[int, int]:
    if type(reveal_width) is not int or reveal_width < 1:
        raise ValueError("reveal_width must be a positive integer")
    return reveal_width, max(MIN_HIT_WIDTH, reveal_width)


def calculate_dock_positions(
    screen_left: int,
    screen_width: int,
    panel_width: int,
    reveal_width: int,
    side: DockSide,
) -> DockPositions:
    right = screen_left + screen_width
    if DockSide(side) == DockSide.RIGHT:
        return DockPositions(right - panel_width, right - reveal_width)
    return DockPositions(screen_left, screen_left - panel_width + reveal_width)


def calculate_move_geometries(
    screen_left: int,
    screen_top: int,
    screen_width: int,
    screen_height: int,
    panel_width: int,
    panel_height: int,
    reveal_width: int,
    side: DockSide,
    y: int,
) -> DockGeometries:
    safe_y = clamp_y(y, screen_top, screen_height, panel_height)
    positions = calculate_dock_positions(screen_left, screen_width, panel_width, reveal_width, side)
    visual, hit = visible_and_hit_width(reveal_width)
    return DockGeometries(
        RectGeometry(positions.expanded_x, safe_y, panel_width, panel_height),
        RectGeometry(positions.collapsed_x, safe_y, panel_width, panel_height),
        visual,
        hit,
    )


def calculate_resize_geometries(
    screen_left: int,
    screen_top: int,
    screen_width: int,
    screen_height: int,
    panel_width: int,
    panel_height: int,
    reveal_width: int,
    side: DockSide,
    y: int,
) -> DockGeometries:
    safe_y = clamp_y(y, screen_top, screen_height, panel_height)
    right = screen_left + screen_width
    visual, hit = visible_and_hit_width(reveal_width)
    expanded_x = right - panel_width if DockSide(side) == DockSide.RIGHT else screen_left
    collapsed_x = right - hit if DockSide(side) == DockSide.RIGHT else screen_left
    return DockGeometries(
        RectGeometry(expanded_x, safe_y, panel_width, panel_height),
        RectGeometry(collapsed_x, safe_y, hit, panel_height),
        visual,
        hit,
    )


def calculate_dock_geometries(
    screen_left: int,
    screen_top: int,
    screen_width: int,
    screen_height: int,
    panel_width: int,
    panel_height: int,
    reveal_width: int,
    side: DockSide,
    strategy: CollapseStrategy,
    y: int,
) -> DockGeometries:
    function = calculate_resize_geometries if CollapseStrategy(strategy) == CollapseStrategy.RESIZE else calculate_move_geometries
    return function(
        screen_left,
        screen_top,
        screen_width,
        screen_height,
        panel_width,
        panel_height,
        reveal_width,
        side,
        y,
    )


def clamp_y(y: int, screen_top: int, screen_height: int, panel_height: int) -> int:
    return max(screen_top, min(y, screen_top + max(0, screen_height - panel_height)))


def choose_screen(
    screens: list[tuple[str, QRect]], saved_name: str, pointer: QPoint | None = None
) -> tuple[str, QRect]:
    if not screens:
        raise ValueError("screens must not be empty")
    for name, rect in screens:
        if name == saved_name:
            return name, rect
    if pointer is not None:
        return min(screens, key=lambda pair: _distance_to_rect(pointer, pair[1]))
    return screens[0]


def _distance_to_rect(point: QPoint, rect: QRect) -> int:
    dx = max(rect.left() - point.x(), 0, point.x() - rect.right())
    dy = max(rect.top() - point.y(), 0, point.y() - rect.bottom())
    return dx * dx + dy * dy


class ScreenRegistry(QObject):
    changed = Signal()

    def __init__(self, app: QGuiApplication | None = None, parent: QObject | None = None):
        super().__init__(parent)
        self.app = app or QGuiApplication.instance()
        self._registered: set[object] = set()
        if self.app is not None:
            self.app.screenAdded.connect(self._screen_added)
            self.app.screenRemoved.connect(self._screen_removed)
            for screen in self.app.screens():
                self._register(screen)

    def _register(self, screen) -> None:
        if screen in self._registered:
            return
        self._registered.add(screen)
        screen.geometryChanged.connect(self.changed)
        screen.availableGeometryChanged.connect(self.changed)

    def _screen_added(self, screen) -> None:
        self._register(screen)
        self.changed.emit()

    def _screen_removed(self, screen) -> None:
        self._registered.discard(screen)
        for signal in (screen.geometryChanged, screen.availableGeometryChanged):
            try:
                signal.disconnect(self.changed)
            except (RuntimeError, TypeError):
                pass
        self.changed.emit()

    def entries(self) -> list[tuple[str, QRect]]:
        if self.app is None:
            return []
        return [(screen.name(), screen.availableGeometry()) for screen in self.app.screens()]


class EdgeController(QObject):
    state_changed = Signal(object)
    strategy_changed = Signal(object)
    dock_changed = Signal(str, object, int)

    def __init__(self, window, settings):
        super().__init__(window)
        self.window = window
        self.settings = settings
        self.state = PanelState.COLLAPSED
        self.applied_strategy = (
            CollapseStrategy.MOVE
            if settings.collapse_strategy == CollapseStrategy.AUTO
            else settings.collapse_strategy
        )
        self.animation = QPropertyAnimation(window, b"pos", self)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._finished_slot = None
        self._transition_token = 0
        self._target_collapsed = True
        self._deadline_transition: tuple[int, bool, RectGeometry] | None = None
        self.transition_deadline = QTimer(self, singleShot=True)
        self.transition_deadline.timeout.connect(self._finish_at_deadline)
        self._pending_verification: tuple[int, bool, RectGeometry] | None = None
        self.verify_timer = QTimer(self, singleShot=True)
        self.verify_timer.timeout.connect(self._run_pending_verification)
        self.hide_timer = QTimer(self, singleShot=True)
        self.hide_timer.timeout.connect(lambda: self.collapse(suppress_expand=False))
        self.hover_blocked_until_leave = False
        self.hover_guard_timer = QTimer(self, singleShot=True)
        self.hover_guard_timer.timeout.connect(self._release_manual_hover_guard)
        self.drag_offset: QPoint | None = None
        self.registry = ScreenRegistry(parent=self)
        self.registry.changed.connect(self.handle_screens_changed)
        window.installEventFilter(self)

    def screen(self):
        screens = QGuiApplication.screens()
        if not screens:
            return QGuiApplication.primaryScreen()
        saved = next((screen for screen in screens if screen.name() == self.settings.screen_name), None)
        if saved is not None:
            return saved
        pointer = QCursor.pos()
        _, chosen_rect = choose_screen(
            [(screen.name(), screen.availableGeometry()) for screen in screens], "", pointer
        )
        chosen = next((screen for screen in screens if screen.availableGeometry() == chosen_rect), None)
        return chosen or QGuiApplication.primaryScreen() or screens[0]

    def _geometries(self, y: int | None = None) -> DockGeometries:
        screen = self.screen()
        rect = screen.availableGeometry()
        return calculate_dock_geometries(
            rect.left(),
            rect.top(),
            rect.width(),
            rect.height(),
            self.settings.panel_width,
            self.settings.panel_height,
            self.settings.reveal_width,
            self.settings.dock_side,
            self.applied_strategy,
            self.settings.dock_y if y is None else y,
        )

    def _cancel_transition(self) -> int:
        self._transition_token += 1
        self.transition_deadline.stop()
        self._deadline_transition = None
        self.verify_timer.stop()
        self._pending_verification = None
        self.animation.stop()
        if self._finished_slot is not None:
            try:
                self.animation.finished.disconnect(self._finished_slot)
            except (RuntimeError, TypeError):
                pass
            self._finished_slot = None
        return self._transition_token

    def place(self, collapsed: bool = True) -> None:
        self.hide_timer.stop()
        token = self._cancel_transition()
        screen = self.screen()
        if screen is None:
            return
        self.settings.screen_name = screen.name()
        geometries = self._geometries()
        target = geometries.collapsed if collapsed else geometries.expanded
        self.settings.dock_y = target.y
        self.window.setGeometry(target.to_qrect())
        if hasattr(self.window, "set_collapsed_visual"):
            self.window.set_collapsed_visual(collapsed, self.applied_strategy == CollapseStrategy.RESIZE)
        self._target_collapsed = collapsed
        self.state = PanelState.COLLAPSED if collapsed else PanelState.EXPANDED
        self.state_changed.emit(self.state)
        if self.settings.collapse_strategy == CollapseStrategy.AUTO and self.applied_strategy == CollapseStrategy.MOVE:
            self._schedule_move_verification(token, collapsed, target)

    def _schedule_move_verification(self, token: int, collapsed: bool, target: RectGeometry) -> None:
        self._pending_verification = (token, collapsed, target)
        self.verify_timer.start(0)

    def _run_pending_verification(self) -> None:
        if self._pending_verification is None:
            return
        token, collapsed, target = self._pending_verification
        self._pending_verification = None
        self._verify_move_result(token, collapsed, target)

    def expand(self) -> None:
        self.hide_timer.stop()
        if self.hover_blocked_until_leave or self.state in {PanelState.EXPANDED, PanelState.DRAGGING}:
            return
        self._animate(False)

    def collapse(self, suppress_expand: bool = True) -> None:
        self.hide_timer.stop()
        if suppress_expand:
            # Geometry changes during collapse generate synthetic Leave/Enter
            # events on some window managers. Keep manual collapse authoritative
            # through that transition; clearing the guard never expands by itself.
            self.hover_blocked_until_leave = True
            self.hover_guard_timer.start(max(300, self.settings.animation_ms + 250))
        if self.state == PanelState.COLLAPSED:
            return
        self._animate(True)

    def _release_manual_hover_guard(self) -> None:
        self.hover_blocked_until_leave = False

    def schedule_collapse(self) -> None:
        if (
            self.settings.auto_hide
            and not getattr(self.window, "note_pinned", False)
            and self.state in {PanelState.EXPANDED, PanelState.EXPANDING}
        ):
            self.hide_timer.start(self.settings.hide_delay_ms)

    def _animate(self, collapsed: bool) -> None:
        token = self._cancel_transition()
        self._target_collapsed = collapsed
        if not collapsed and hasattr(self.window, "set_collapsed_visual"):
            self.window.set_collapsed_visual(False, self.applied_strategy == CollapseStrategy.RESIZE)
        geometries = self._geometries(self.window.y())
        target_geometry = geometries.collapsed if collapsed else geometries.expanded
        self.animation.setDuration(self.settings.animation_ms)
        if self.applied_strategy == CollapseStrategy.RESIZE:
            self.animation.setPropertyName(b"geometry")
            self.animation.setStartValue(self.window.geometry())
            self.animation.setEndValue(target_geometry.to_qrect())
        else:
            self.animation.setPropertyName(b"pos")
            self.animation.setStartValue(self.window.pos())
            self.animation.setEndValue(QPoint(target_geometry.x, target_geometry.y))
        self.state = PanelState.COLLAPSING if collapsed else PanelState.EXPANDING
        self.state_changed.emit(self.state)
        if self.settings.animation_ms == 0:
            self.window.setGeometry(target_geometry.to_qrect())
            self._animation_finished(token, collapsed, target_geometry)
            return
        slot = partial(self._animation_finished, token, collapsed, target_geometry)
        self._finished_slot = slot
        self.animation.finished.connect(slot)
        self.animation.start()
        # Some offscreen/composited backends deliver QPropertyAnimation.finished
        # late. A token-guarded deadline makes the state transition deterministic
        # without creating a second animation.
        self._deadline_transition = (token, collapsed, target_geometry)
        self.transition_deadline.start(self.settings.animation_ms + 1)

    def _finish_at_deadline(self) -> None:
        if self._deadline_transition is None:
            return
        token, collapsed, target = self._deadline_transition
        self._deadline_transition = None
        if token != self._transition_token or collapsed != self._target_collapsed:
            return
        if self.state not in {PanelState.EXPANDING, PanelState.COLLAPSING}:
            return
        self.animation.stop()
        self.window.setGeometry(target.to_qrect())
        self._animation_finished(token, collapsed, target)

    def _animation_finished(self, token: int, collapsed: bool, target: RectGeometry) -> None:
        if token != self._transition_token or collapsed != self._target_collapsed:
            return
        self.transition_deadline.stop()
        self._deadline_transition = None
        if self._finished_slot is not None:
            try:
                self.animation.finished.disconnect(self._finished_slot)
            except (RuntimeError, TypeError):
                pass
            self._finished_slot = None
        self.state = PanelState.COLLAPSED if collapsed else PanelState.EXPANDED
        if collapsed and hasattr(self.window, "set_collapsed_visual"):
            self.window.set_collapsed_visual(True, self.applied_strategy == CollapseStrategy.RESIZE)
        self.state_changed.emit(self.state)
        if self.settings.collapse_strategy == CollapseStrategy.AUTO and self.applied_strategy == CollapseStrategy.MOVE:
            self._schedule_move_verification(token, collapsed, target)

    def _verify_move_result(self, token: int, collapsed: bool, expected: RectGeometry) -> None:
        if token != self._transition_token or collapsed != self._target_collapsed:
            return
        actual = self.window.geometry()
        if abs(actual.x() - expected.x) <= 8 and abs(actual.y() - expected.y) <= 8:
            return
        self.applied_strategy = CollapseStrategy.RESIZE
        self.strategy_changed.emit(self.applied_strategy)
        self.place(collapsed)

    def handle_screens_changed(self) -> None:
        if self.state == PanelState.DRAGGING:
            return
        collapsed = self._target_collapsed or self.state in {PanelState.COLLAPSED, PanelState.COLLAPSING}
        self.place(collapsed)
        self.dock_changed.emit(self.settings.screen_name, self.settings.dock_side, self.settings.dock_y)

    def start_drag(self, global_position: QPoint) -> None:
        self.hide_timer.stop()
        self._cancel_transition()
        self.state = PanelState.DRAGGING
        self.state_changed.emit(self.state)
        self.drag_offset = global_position - self.window.pos()

    def drag(self, global_position: QPoint) -> None:
        if self.drag_offset is not None:
            self.window.move(self.window.x(), global_position.y() - self.drag_offset.y())

    def finish_drag(self, global_position: QPoint) -> None:
        screens = QGuiApplication.screens()
        if not screens:
            return
        screen = min(screens, key=lambda candidate: _distance_to_rect(global_position, candidate.availableGeometry()))
        rect = screen.availableGeometry()
        self.settings.dock_side = (
            DockSide.LEFT
            if abs(global_position.x() - rect.left()) <= abs(global_position.x() - rect.right())
            else DockSide.RIGHT
        )
        self.settings.screen_name = screen.name()
        self.settings.dock_y = clamp_y(self.window.y(), rect.top(), rect.height(), self.settings.panel_height)
        self.drag_offset = None
        self._target_collapsed = False
        self.dock_changed.emit(screen.name(), self.settings.dock_side, self.settings.dock_y)
        self.place(False)

    def eventFilter(self, watched, event):
        if watched is self.window:
            if event.type() == QEvent.Type.Enter:
                self.hide_timer.stop()
                if not self.hover_blocked_until_leave:
                    self.expand()
            elif event.type() == QEvent.Type.Leave:
                self.schedule_collapse()
        return super().eventFilter(watched, event)
