from __future__ import annotations

import logging

from PySide6.QtCore import QObject, QTimer, Signal


class GlobalHotkey(QObject):
    activated = Signal()
    status_changed = Signal(bool, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.listener = None
        self.reason = ""
        self.monitor = QTimer(self, interval=1000)
        self.monitor.timeout.connect(self._check_listener)

    def start(self) -> None:
        self.stop()
        try:
            from pynput import keyboard

            listener = keyboard.GlobalHotKeys({"<ctrl>+<alt>+m": self.activated.emit})
            self.listener = listener
            listener.start()
            if hasattr(listener, "is_alive") and not listener.is_alive():
                raise RuntimeError("전역키 리스너가 시작 직후 종료되었습니다.")
            self.reason = ""
            self.monitor.start()
            self.status_changed.emit(True, "Ctrl+Alt+M 사용 가능")
        except Exception as exc:
            self._disable(str(exc) or exc.__class__.__name__)

    def _check_listener(self) -> None:
        if self.listener is None:
            self.monitor.stop()
            return
        try:
            alive = not hasattr(self.listener, "is_alive") or self.listener.is_alive()
        except Exception as exc:
            self._disable(f"리스너 상태 확인 실패: {exc}")
            return
        if not alive:
            reason = "전역키 리스너가 비동기적으로 종료되었습니다."
            try:
                join = getattr(self.listener, "join", None)
                if callable(join):
                    join(timeout=0)
            except Exception as exc:
                reason = f"{exc.__class__.__name__}: {exc}"
            self._disable(reason)

    def _disable(self, reason: str) -> None:
        listener, self.listener = self.listener, None
        self.monitor.stop()
        if listener is not None:
            try:
                listener.stop()
            except Exception:
                logging.getLogger(__name__).exception("Failed to stop global hotkey listener")
        self.reason = reason
        logging.getLogger(__name__).warning("Global hotkey unavailable: %s", reason)
        self.status_changed.emit(False, reason)

    def stop(self) -> None:
        self.monitor.stop()
        listener, self.listener = self.listener, None
        if listener is not None:
            try:
                listener.stop()
            except Exception:
                logging.getLogger(__name__).exception("Failed to stop global hotkey listener")
