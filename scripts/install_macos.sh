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

echo
echo "==> Done. If 'telegramdrive' is not found, run:"
echo "      export PATH=\"\$HOME/.local/bin:\$PATH\"   (add to ~/.zshrc for good)"
echo
echo "==> Next steps:"
echo "    telegramdrive init"
echo "    # edit ~/.telegramdrive/config.yaml with your api_id/api_hash/phone"
echo "    telegramdrive login"
echo "    telegramdrive mount            # virtual drive at ~/TelegramDrive"
echo "    # or, without macFUSE:  telegramdrive mount --mode mirror"
