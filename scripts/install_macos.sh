#!/usr/bin/env bash
# TelegramDrive installer — macOS
set -euo pipefail

echo "==> TelegramDrive installer (macOS)"

if ! command -v brew >/dev/null; then
  echo "Installing Homebrew..."
  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
  eval "$(/opt/homebrew/bin/brew shellenv 2>/dev/null || /usr/local/bin/brew shellenv)"
fi

brew install python3 fuse-t

echo "==> Installing macFUSE..."
echo "    If prompted, allow the macFUSE system extension in:"
echo "    System Settings > Privacy & Security > Developer Extensions"
brew install --cask macfuse || echo "    (macFUSE install skipped — install manually from https://macfuse.github.io if needed)"

# Isolated venv (Homebrew Python is externally managed on newer versions)
VENV="$HOME/.telegramdrive/venv"
python3 -m venv "$VENV"
"$VENV/bin/pip" install --upgrade pip -q
"$VENV/bin/pip" install -e . "fusepy>=3.0.1"

mkdir -p "$HOME/.local/bin"
ln -sf "$VENV/bin/telegramdrive" "$HOME/.local/bin/telegramdrive"

"$VENV/bin/telegramdrive" desktop >/dev/null 2>&1 && \
  echo "    Added TelegramDrive to your applications menu."

# PATH for future shells
RC="$HOME/.zshrc"
PATH_LINE='export PATH="$HOME/.local/bin:$PATH"'
if [ -f "$RC" ] && ! grep -qF "$PATH_LINE" "$RC"; then
  printf '\n# Added by TelegramDrive installer\n%s\n' "$PATH_LINE" >> "$RC"
fi

echo
echo "==> Done. If 'telegramdrive' is not found, run:  source ~/.zshrc"
echo
echo "==> Next steps:"
echo "    Easiest: open 'TelegramDrive' from Launchpad/Applications"
echo "             (Settings -> paste api_id/api_hash -> Sign in -> Mount drive)"
echo
echo "    From a terminal:"
echo "    telegramdrive init            # only if you have no config yet"
echo "    telegramdrive login --qr      # scan the QR with your phone"
echo "    telegramdrive mount           # virtual drive at ~/TelegramDrive"
echo "    telegramdrive autostart on    # start it every time you log in"
