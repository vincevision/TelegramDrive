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
