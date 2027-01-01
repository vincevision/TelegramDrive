#!/usr/bin/env bash
# TelegramDrive installer — Linux (Debian/Ubuntu/Kali, Fedora, Arch)
# Usage: bash scripts/install.sh [--skip-system-deps]
set -euo pipefail

SKIP_SYS=0
NO_LAUNCH=0
for arg in "$@"; do
  case "$arg" in
    --skip-system-deps) SKIP_SYS=1 ;;
    --no-launch) NO_LAUNCH=1 ;;
    -h|--help)
      echo "Usage: bash scripts/install.sh [--skip-system-deps] [--no-launch]"
      echo "  --skip-system-deps  do not apt/dnf/pacman install anything"
      echo "  --no-launch         do not open the app when the install finishes"
      exit 0 ;;
    *) echo "Unknown option: $arg" >&2; exit 2 ;;
  esac
done

echo "==> TelegramDrive installer (Linux)"

# A prior interrupted apt/dpkg run blocks *all* new installs. Detect it up
# front and give an actionable fix instead of failing with a cryptic apt error.
if command -v dpkg >/dev/null 2>&1; then
  if sudo dpkg --audit 2>/dev/null | grep -q . || \
     find /var/lib/dpkg/updates -maxdepth 1 -type f ! -name '*.dummy' 2>/dev/null | grep -q .; then
    echo >&2
    echo "ERROR: This system's dpkg database is in an interrupted state." >&2
    echo "       (A previous apt/package install did not finish — this is not TelegramDrive.)" >&2
    echo >&2
    echo "Fix it first, then re-run this installer:" >&2
    echo "    sudo dpkg --configure -a" >&2
    echo "    bash scripts/install.sh" >&2
    exit 1
  fi
fi

if [ "$SKIP_SYS" -eq 0 ]; then
  echo "    Installing FUSE support + Python package..."

  if command -v apt-get >/dev/null 2>&1; then
    # Debian / Ubuntu / Kali — pick package names that exist on this release.
    # fusepy (FUSE 2 bindings) needs libfuse.so.2: on Debian 13/Kali 2026 that
    # is libfuse2t64; older releases call it libfuse2.
    apt_pick() {
      for candidate in "$@"; do
        if apt-cache show "$candidate" >/dev/null 2>&1; then
          printf '%s' "$candidate"
          return 0
        fi
      done
      return 1
    }
    PKGS=(python3 python3-pip python3-venv python3-tk)
    for candidate in fuse3 fuse; do
      if apt_pick "$candidate"; then PKGS+=("$candidate"); break; fi
    done
    for candidate in libfuse2t64 libfuse2 libfuse-dev; do
      if apt_pick "$candidate"; then PKGS+=("$candidate"); break; fi
    done
    sudo apt-get update
    sudo apt-get install -y "${PKGS[@]}"
  elif command -v dnf >/dev/null 2>&1; then
    sudo dnf install -y fuse fuse-libs python3 python3-pip
  elif command -v pacman >/dev/null 2>&1; then
    sudo pacman -Sy --noconfirm fuse2 python python-pip
  else
    echo "WARNING: Unsupported package manager; assuming Python + FUSE are installed." >&2
  fi
else
  echo "    Skipping system dependencies (--skip-system-deps)."
fi

# Isolated venv: avoids PEP 668 'externally-managed-environment' errors and
# recovers cleanly if the system Python was upgraded since the last install.
VENV="$HOME/.telegramdrive/venv"
echo "    Setting up Python environment at $VENV"
rm -rf "$VENV"
python3 -m venv "$VENV"
"$VENV/bin/pip" install --upgrade pip -q
"$VENV/bin/pip" install -e . "fusepy>=3.0.1"

# Launcher on PATH
mkdir -p "$HOME/.local/bin"
ln -sf "$VENV/bin/telegramdrive" "$HOME/.local/bin/telegramdrive"

# Make ~/.local/bin persistent so the command works in new terminals too
RC="${HOME}/.bashrc"
case "${SHELL:-}" in
  */zsh) RC="${HOME}/.zshrc" ;;
  */fish) RC="${HOME}/.config/fish/config.fish" ;;
esac
PATH_LINE='export PATH="$HOME/.local/bin:$PATH"'
case "$RC" in *fish) PATH_LINE='set -gx PATH $HOME/.local/bin $PATH' ;; esac
case "$RC" in
  *.bashrc|*.zshrc) [ -f "$RC" ] || touch "$RC" ;;
esac
if [ -f "$RC" ] && ! grep -qF "$PATH_LINE" "$RC"; then
  printf '\n# TelegramDrive CLI\n%s\n' "$PATH_LINE" >> "$RC"
  echo "    Added ~/.local/bin to PATH in $RC"
fi
export PATH="$HOME/.local/bin:$PATH"

# Warn about missing FUSE runtime rather than failing silently at mount time.
# Detection is deliberately tolerant: `ldconfig` is not always on a user's PATH
# and some systems only ship the versioned file under /usr/lib/<triplet>.
have_libfuse2() {
  for ldconfig_bin in ldconfig /sbin/ldconfig /usr/sbin/ldconfig; do
    if command -v "$ldconfig_bin" >/dev/null 2>&1; then
      "$ldconfig_bin" -p 2>/dev/null | grep -q 'libfuse\.so\.2' && return 0
      break
    fi
  done
  "$VENV/bin/python" -c 'import ctypes; ctypes.CDLL("libfuse.so.2")' >/dev/null 2>&1 && return 0
  find /usr/lib /lib /usr/local/lib -maxdepth 3 -name 'libfuse.so.2*' 2>/dev/null | grep -q . && return 0
  return 1
}
if ! have_libfuse2; then
  echo >&2
  echo "WARNING: libfuse.so.2 was not found. Virtual FUSE mounting may fail." >&2
  echo "         Install it with: sudo apt install libfuse2t64  (or libfuse2)" >&2
  echo "         Mirror mode works without it: telegramdrive mount --mode mirror" >&2
fi
if [ ! -e /dev/fuse ]; then
  echo "WARNING: /dev/fuse missing — try: sudo modprobe fuse" >&2
fi

"$VENV/bin/telegramdrive" --help >/dev/null

# App-menu shortcut so the drive can be used without a terminal.
if "$VENV/bin/python" -c 'import tkinter' >/dev/null 2>&1; then
  "$VENV/bin/telegramdrive" desktop >/dev/null 2>&1 &&
    echo "    Added 'TelegramDrive' to your applications menu."
else
  echo "NOTE: tkinter is missing, so the desktop panel is unavailable."
  echo "      Install it with: sudo apt install python3-tk"
  echo "      (the terminal commands keep working either way)"
fi

echo
echo "==> Done! Verified: OK"
echo
if [ -f "$RC" ] && grep -qF "$PATH_LINE" "$RC"; then
  echo "If 'telegramdrive' is not found right now, run:  source $RC"
fi
echo
echo "==> Next steps:"
echo "    Easiest: open 'TelegramDrive' from your applications menu"
echo "             (Settings -> paste api_id/api_hash -> Sign in -> Mount drive)"
echo
echo "    From a terminal:"
echo "    telegramdrive init            # only if you have no config yet"
echo "    telegramdrive login --qr      # scan the QR with your phone"
echo "    telegramdrive mount           # FUSE drive at ~/TelegramDrive"
echo "    telegramdrive autostart on    # start it every time you log in"

# Open the app right away so it is obvious the install worked.
if [ "$NO_LAUNCH" -eq 0 ] && [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] \
   && "$VENV/bin/python" -c 'import tkinter' >/dev/null 2>&1; then
  echo
  echo "==> Opening TelegramDrive…"
  nohup "$VENV/bin/telegramdrive" gui >/dev/null 2>&1 &
elif [ "$NO_LAUNCH" -eq 0 ]; then
  echo
  echo "==> No graphical session detected, so the app was not opened."
  echo "    Log in and open 'TelegramDrive' from your applications menu."
fi
