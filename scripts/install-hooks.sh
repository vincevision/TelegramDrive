#!/usr/bin/env bash
# Install the bundled git hooks into this clone (.git/hooks).
set -euo pipefail

ROOT=$(git rev-parse --show-toplevel)
HOOKS="$ROOT/.git/hooks"
SRC="$ROOT/scripts/git-hooks"

mkdir -p "$HOOKS"
for hook in "$SRC"/*; do
  name=$(basename "$hook")
  ln -sf "../../scripts/git-hooks/$name" "$HOOKS/$name"
  chmod +x "$hook"
  echo "Installed git hook: $name"
done

echo "Done. Commits now fail if they contain a real api_id/api_hash, phone"
echo "number, session file or config.yaml. Bypass with: git commit --no-verify"
