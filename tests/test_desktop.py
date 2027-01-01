"""Desktop integration: app-menu shortcut, autostart, unmount helpers."""
from pathlib import Path

import pytest

from telegramdrive import desktop


@pytest.fixture(autouse=True)
def fake_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    return tmp_path


def test_desktop_entry_text_is_valid(fake_home):
    text = desktop.desktop_entry_text("/usr/bin/telegramdrive gui", icon="/tmp/i.svg")
    assert text.startswith("[Desktop Entry]")
    assert "Type=Application" in text
    assert "Exec=/usr/bin/telegramdrive gui" in text
    assert "Icon=/tmp/i.svg" in text
    assert "Terminal=false" in text
    for required in ("Name=", "Categories="):
        assert required in text


def test_install_and_remove_shortcut(fake_home):
    files = desktop.install_shortcut()
    assert all(f.exists() for f in files)
    entry = desktop.shortcut_path()
    assert "telegramdrive gui" in entry.read_text()
    assert desktop.icon_path().exists()
    assert "<svg" in desktop.icon_path().read_text()

    removed = desktop.remove_shortcut()
    assert set(removed) == {entry, desktop.icon_path()}
    assert not entry.exists()


def test_autostart_toggle(fake_home):
    assert desktop.autostart_mode() is None
    path = desktop.enable_autostart("gui")
    assert path.exists()
    assert " gui" in path.read_text()
    assert desktop.autostart_mode() == "gui"

    desktop.enable_autostart("mount")
    assert " mount" in desktop.autostart_path().read_text()

    assert desktop.disable_autostart() is True
    assert desktop.autostart_mode() is None
    assert desktop.disable_autostart() is False


def test_is_mounted_reads_proc_mounts(fake_home, monkeypatch, tmp_path):
    mounts = "proc /proc proc rw 0 0\n/dev/sda1 / ext4 rw 0 0\n"
    monkeypatch.setattr(
        "builtins.open",
        lambda *a, **k: __import__("io").StringIO(mounts),
    )
    assert desktop.is_mounted("/") is True
    assert desktop.is_mounted(tmp_path / "nope") is False


def test_unmount_reports_when_not_mounted(fake_home, monkeypatch):
    monkeypatch.setattr(desktop, "is_mounted", lambda path: False)
    ok, message = desktop.unmount("/tmp/whatever")
    assert ok is True
    assert "already unmounted" in message
