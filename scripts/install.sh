#!/usr/bin/env bash
# TelegramDrive installer — Linux (Debian/Ubuntu, Fedora, Arch)
set -euo pipefail

echo "==> TelegramDrive installer (Linux)"
echo "    Installing FUSE support + Python package..."

# System deps
if command -v apt-get >/dev/null; then
  sudo apt-get update -qq
  sudo apt-get install -y fuse python3 python3-pip python3-venv
elif command -v dnf >/dev/null; then
  sudo dnf install -y fuse python3 python3-pip
elif command -v pacman >/dev/null; then
  sudo pacman -Sy --noconfirm fuse python python-pip
fi

# Isolated venv (works on PEP 668 distros like Debian 12 / Ubuntu 24.04)
VENV="$HOME/.telegramdrive/venv"
python3 -m venv "$VENV"
"$VENV/bin/pip" install --upgrade pip -q
"$VENV/bin/pip" install -e . "fusepy>=3.0.1"

# Launcher on PATH
mkdir -p "$HOME/.local/bin"
ln -sf "$VENV/bin/telegramdrive" "$HOME/.local/bin/telegramdrive"
export PATH="$HOME/.local/bin:$PATH"

echo
echo "==> Done. If 'telegramdrive' is not found, run:"
echo "      export PATH=\"\$HOME/.local/bin:\$PATH\"   (add to ~/.bashrc for good)"
echo
echo "==> Next steps:"
echo "    telegramdrive init"
echo "    # edit ~/.telegramdrive/config.yaml with your api_id/api_hash/phone"
echo "    telegramdrive login"
echo "    telegramdrive mount            # FUSE virtual drive at ~/TelegramDrive"
echo "    # or, without FUSE:  telegramdrive mount --mode mirror"
echo
echo "    Tip: allow unprivileged FUSE mounts (one-time):"
echo "      sudo modprobe fuse"
