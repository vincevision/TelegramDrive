"""Desktop integration: app-menu shortcut, autostart, mount helpers.

Everything here is plain files + subprocesses, so it works the same on
XFCE, GNOME, KDE, MATE and on macOS/Windows (where it degrades to no-ops).
Kept free of tkinter so it can be unit-tested headlessly.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from .utils import expand

APP_ID = "telegramdrive"
APP_NAME = "TelegramDrive"
COMMENT = "Virtual cloud drive backed by your Telegram account"

ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">
  <defs>
    <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#37aee2"/>
      <stop offset="1" stop-color="#1e96c8"/>
    </linearGradient>
  </defs>
  <rect x="4" y="4" width="120" height="120" rx="26" fill="url(#g)"/>
  <path d="M96 40 34 64l16 6 6 20 10-12 16 12 14-50Z" fill="#fff"/>
  <path d="m50 70 34-22-24 30-2 12" fill="#cfe9f5"/>
</svg>
"""


# -- paths ------------------------------------------------------------------
def data_home() -> Path:
    return expand("~/.local/share")


def applications_dir() -> Path:
    return data_home() / "applications"


def icons_dir() -> Path:
    return data_home() / "icons/hicolor/scalable/apps"


def autostart_dir() -> Path:
    return expand("~/.config/autostart")


def shortcut_path() -> Path:
    return applications_dir() / f"{APP_ID}.desktop"


def icon_path() -> Path:
    return icons_dir() / f"{APP_ID}.svg"


def autostart_path() -> Path:
    return autostart_dir() / f"{APP_ID}.desktop"


def cli_path() -> str:
    """Absolute path to the installed `telegramdrive` executable."""
    found = shutil.which(APP_ID)
    if found:
        return found
    candidate = Path(sys.executable).parent / APP_ID
    if candidate.exists():
        return str(candidate)
    return APP_ID


# -- .desktop files ---------------------------------------------------------
def desktop_entry_text(exec_line: str, icon: str | None = None,
                       terminal: bool = False, name: str = APP_NAME) -> str:
    icon = icon or str(icon_path())
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Version=1.0\n"
        f"Name={name}\n"
        f"Comment={COMMENT}\n"
        f"Exec={exec_line}\n"
        f"Icon={icon}\n"
        "Terminal={}\n".format("true" if terminal else "false") +
        "Categories=Utility;FileTools;Network;\n"
        "Keywords=telegram;drive;cloud;backup;sync;\n"
        "StartupNotify=true\n"
    )


def install_shortcut() -> list[Path]:
    """Create the app-menu entry and icon. Returns the files written."""
    icon_path().parent.mkdir(parents=True, exist_ok=True)
    icon_path().write_text(ICON_SVG)
    shortcut_path().parent.mkdir(parents=True, exist_ok=True)
    shortcut_path().write_text(
        desktop_entry_text(f"{cli_path()} gui", icon=str(icon_path()))
    )
    shortcut_path().chmod(0o755)
    _refresh_desktop_database()
    return [shortcut_path(), icon_path()]


def remove_shortcut() -> list[Path]:
    removed = []
    for path in (shortcut_path(), icon_path()):
        if path.exists():
            path.unlink()
            removed.append(path)
    _refresh_desktop_database()
    return removed


def _refresh_desktop_database() -> None:
    updater = shutil.which("update-desktop-database")
    if not updater:
        return
    try:
        subprocess.run([updater, str(applications_dir())], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
    except Exception:  # noqa: BLE001 - cosmetic only
        pass


# -- autostart --------------------------------------------------------------
def enable_autostart(mode: str = "gui") -> Path:
    """Start TelegramDrive when you log in.

    mode="gui"   -> open the control panel (which mounts the drive)
    mode="mount" -> mount in the background, no window
    """
    exec_line = f"{cli_path()} gui" if mode == "gui" else f"{cli_path()} mount"
    autostart_path().parent.mkdir(parents=True, exist_ok=True)
    autostart_path().write_text(
        desktop_entry_text(
            exec_line, icon=str(icon_path()),
            name=f"{APP_NAME} (autostart)",
        )
    )
    autostart_path().chmod(0o755)
    return autostart_path()


def disable_autostart() -> bool:
    if autostart_path().exists():
        autostart_path().unlink()
        return True
    return False


def autostart_mode() -> str | None:
    if not autostart_path().exists():
        return None
    text = autostart_path().read_text()
    return "mount" if text.rstrip().endswith("mount") or " mount\n" in text else "gui"


# -- mounting ---------------------------------------------------------------
def fusermount_bin() -> str | None:
    return shutil.which("fusermount3") or shutil.which("fusermount")


def is_mounted(path: str | Path) -> bool:
    """True when something is mounted on `path` (Linux /proc/self/mounts)."""
    target = str(expand(path))
    try:
        with open("/proc/self/mounts", "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                parts = line.split()
                if len(parts) > 1 and parts[1] == target:
                    return True
    except OSError:
        return False
    return False


def unmount(path: str | Path) -> tuple[bool, str]:
    """Unmount the drive. Returns (ok, message)."""
    target = str(expand(path))
    if not is_mounted(target):
        return True, "already unmounted"
    commands = []
    fusermount = fusermount_bin()
    if fusermount:
        commands.append([fusermount, "-u", target])
    commands.append(["umount", target])
    last = ""
    for cmd in commands:
        if shutil.which(cmd[0]) is None:
            continue
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode == 0:
            return True, f"unmounted {target}"
        last = (proc.stderr or proc.stdout).strip() or f"{cmd[0]} failed"
    return False, last or "no unmount tool available"


def open_path(path: str | Path) -> bool:
    """Open a folder/file in the desktop file manager."""
    target = str(expand(path))
    opener = shutil.which("xdg-open") or shutil.which("open")
    if not opener:
        return False
    try:
        subprocess.Popen([opener, target], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
        return True
    except Exception:  # noqa: BLE001
        return False
