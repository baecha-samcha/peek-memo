import sys

from peekmemo.paths import resource_path
from peekmemo.platform import autostart_path, set_autostart


def test_linux_autostart_is_quoted_atomic_and_removable(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config root"))
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python folder" / "python"))
    monkeypatch.setattr(sys, "argv", [str(tmp_path / "app folder" / "app.py")])
    set_autostart(True)
    path = autostart_path()
    content = path.read_text(encoding="utf-8")
    assert f'"{sys.executable.replace(chr(92), chr(92) * 2)}"' in content
    assert f'"{sys.argv[0].replace(chr(92), chr(92) * 2)}"' in content
    assert list(path.parent.glob("peekmemo-*")) == []
    set_autostart(False)
    assert not path.exists()


def test_source_resource_path_resolves_icon():
    assert resource_path("assets/peekmemo.svg").is_file()
