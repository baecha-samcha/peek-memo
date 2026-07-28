import sys
import types

from peekmemo.hotkey import GlobalHotkey


class FakeListener:
    def __init__(self, mapping):
        self.mapping = mapping
        self.alive = True
        self.stopped = False
        self.async_error = None

    def start(self):
        return None

    def is_alive(self):
        return self.alive

    def join(self, timeout=0):
        if self.async_error:
            raise self.async_error

    def stop(self):
        self.stopped = True


def install_fake_pynput(monkeypatch, factory):
    module = types.ModuleType("pynput")
    module.keyboard = types.SimpleNamespace(GlobalHotKeys=factory)
    monkeypatch.setitem(sys.modules, "pynput", module)


def test_hotkey_reports_async_listener_failure(qtbot, monkeypatch):
    holder = {}

    def factory(mapping):
        holder["listener"] = FakeListener(mapping)
        return holder["listener"]

    install_fake_pynput(monkeypatch, factory)
    hotkey = GlobalHotkey()
    states = []
    hotkey.status_changed.connect(lambda available, reason: states.append((available, reason)))
    hotkey.start()
    assert states[-1][0] is True
    holder["listener"].alive = False
    holder["listener"].async_error = PermissionError("backend denied")
    hotkey._check_listener()
    assert states[-1] == (False, "PermissionError: backend denied")
    assert "backend denied" in hotkey.reason


def test_hotkey_constructor_failure_is_nonfatal(qtbot, monkeypatch):
    def factory(mapping):
        raise RuntimeError("unsupported display")

    install_fake_pynput(monkeypatch, factory)
    hotkey = GlobalHotkey()
    states = []
    hotkey.status_changed.connect(lambda available, reason: states.append((available, reason)))
    hotkey.start()
    assert states == [(False, "unsupported display")]
    assert hotkey.listener is None
