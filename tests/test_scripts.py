"""Sanity checks for bundled shell/PList installers."""
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_shell_scripts_syntax():
    bash = shutil.which("bash")
    if not bash:
        return
    for script in ROOT.glob("scripts/*.sh"):
        result = subprocess.run([bash, "-n", str(script)], capture_output=True, text=True)
        assert result.returncode == 0, f"{script.name}: {result.stderr}"


def test_launchd_plist_valid():
    import plistlib

    with open(ROOT / "scripts" / "com.telegramdrive.plist", "rb") as f:
        plist = plistlib.load(f)
    assert plist["Label"] == "com.telegramdrive"


def test_installer_detects_libfuse_portably():
    """libfuse check must not depend on `ldconfig` being on PATH."""
    text = Path("scripts/install.sh").read_text()
    assert "have_libfuse2()" in text
    assert 'ctypes.CDLL("libfuse.so.2")' in text
    assert "/sbin/ldconfig" in text


def test_linux_installer_installs_tk_and_shortcut():
    text = Path("scripts/install.sh").read_text()
    assert "python3-tk" in text
    assert "telegramdrive\" desktop" in text or "telegramdrive\" desktop" in text


def test_windows_installers_create_start_menu_shortcut():
    ps1 = Path("scripts/install.ps1").read_text()
    assert "TelegramDrive.lnk" in ps1
    bat = Path("scripts/install.bat").read_text()
    assert "TelegramDrive.lnk" in bat


def test_macos_installer_installs_shortcut_and_path():
    text = Path("scripts/install_macos.sh").read_text()
    assert "telegramdrive\" desktop" in text
    assert ".zshrc" in text


def test_installer_launches_app_and_supports_no_launch():
    text = Path("scripts/install.sh").read_text()
    assert "--no-launch" in text
    assert "NO_LAUNCH" in text
    assert "Opening TelegramDrive" in text
    # only launches when a graphical session exists
    assert 'DISPLAY' in text and 'WAYLAND_DISPLAY' in text
