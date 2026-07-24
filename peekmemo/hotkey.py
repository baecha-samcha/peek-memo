from __future__ import annotations

import logging

from PySide6.QtCore import QObject, Signal


class GlobalHotkey(QObject):
    activated = Signal()
    status_changed = Signal(bool, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.listener = None
        self.reason = ""

    def start(self) -> None:
        try:
            from pynput import keyboard

            self.listener = keyboard.GlobalHotKeys({"<ctrl>+<alt>+m": self.activated.emit})
            self.listener.start()
            self.status_changed.emit(True, "Ctrl+Alt+M 사용 가능")
        except Exception as exc:
            self.reason = str(exc)
            logging.getLogger(__name__).warning("Global hotkey unavailable: %s", exc)
            self.status_changed.emit(False, self.reason)

    def stop(self) -> None:
        if self.listener:
            try:
                self.listener.stop()
            finally:
                self.listener = None

