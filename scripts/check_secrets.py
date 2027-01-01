#!/usr/bin/env python3
"""Fail if Telegram credentials, sessions or private config leak into the repo.

Modes
-----
check_secrets.py                scan every tracked file (what GitHub shows)
check_secrets.py --staged       scan only what is staged for commit (hook mode)
check_secrets.py --history      scan every commit, ever (CI hardening)

Exit code 0 = clean, 1 = something looked like a real secret.

Placeholders used throughout the docs/tests are allowed on purpose; add new
ones to ALLOWED below rather than loosening the patterns.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

# Values that are documented placeholders, so they are safe to ship.
ALLOWED_API_IDS = {"1234567", "12345", "1234", "1", "0"}
ALLOWED_API_HASHES = {
    "0123456789abcdef0123456789abcdef",
    "abcdef0123456789abcdef0123456789",
    "abc123",
    "hash",
    "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
}
ALLOWED_PHONES = {
    "+254700000000",
    "+254712345678",
    "+10000000000",
    "+15550000000",
    "+1234567890123",
}

# Files that must never be tracked (they hold live credentials or sessions).
FORBIDDEN_NAMES = {"config.yaml", "credentials.json"}
FORBIDDEN_SUFFIXES = (".session", ".session-journal", ".db", ".sqlite3", ".sqlite")

HEX32 = re.compile(r"\b[0-9a-fA-F]{32}\b")
API_HASH_LINE = re.compile(r"""api[_-]?hash["']?\s*[:=]\s*["']?([0-9a-fA-F]{20,64})""")
# Real api_ids have at least 5 digits (short numbers are test values).
API_ID_LINE = re.compile(r"""api[_-]?id["']?\s*[:=]\s*["']?(\d{5,})""")
PHONE_LINE = re.compile(r"""phone["']?\s*[:=]\s*["']?(\+\d{7,15})""")
PHONE_ANY = re.compile(r"(?<![\w+])\+\d{10,15}\b")
SESSION_BLOB = re.compile(r"1BVts[OK][A-Za-z0-9_\-]{16,}")

SKIP_PATHS = {
    "scripts/check_secrets.py",
    "scripts/secret-scan-allowlist.txt",
    ".gitignore",
}

ALLOWLIST_FILE = "scripts/secret-scan-allowlist.txt"


def load_allowlist() -> set[str]:
    """Paths listed in scripts/secret-scan-allowlist.txt are skipped.

    Only test fixtures belong here — it is the scanner's own escape hatch.
    """
    root = repo_root()
    if root is None:
        return set()
    path = root / ALLOWLIST_FILE
    if not path.exists():
        return set()
    allowed = set()
    for line in path.read_text().splitlines():
        entry = line.split("#", 1)[0].strip()
        if entry:
            allowed.add(entry)
    return allowed


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], capture_output=True, text=True, check=False
    ).stdout


def repo_root() -> Path | None:
    out = git("rev-parse", "--show-toplevel").strip()
    return Path(out) if out else None


class Findings:
    def __init__(self) -> None:
        self.items: list[tuple[str, str, str]] = []  # (where, what, value)

    def add(self, where: str, what: str, value: str = "") -> None:
        item = (where, what, value)
        if item not in self.items:
            self.items.append(item)

    def __bool__(self) -> bool:
        return bool(self.items)

    def report(self) -> None:
        for where, what, value in self.items:
            suffix = f"  ({value})" if value else ""
            print(f"  \u274c {what}{suffix}\n     in {where}", file=sys.stderr)


def check_filename(path: str, findings: Findings, where: str = "") -> None:
    name = Path(path).name
    if name in FORBIDDEN_NAMES:
        findings.add(where or path, f"credential file is tracked: {name}")
    if name.endswith(FORBIDDEN_SUFFIXES):
        findings.add(where or path, f"secret/session file is tracked: {name}")


def check_text(text: str, path: str, findings: Findings, where: str = "") -> None:
    where = where or path
    for match in API_HASH_LINE.finditer(text):
        value = match.group(1)
        if value.lower() not in ALLOWED_API_HASHES:
            findings.add(where, "real-looking api_hash", value)

    for match in API_ID_LINE.finditer(text):
        value = match.group(1)
        if value not in ALLOWED_API_IDS:
            findings.add(where, "real-looking api_id", value)

    for match in PHONE_LINE.finditer(text):
        value = match.group(1)
        if value not in ALLOWED_PHONES:
            findings.add(where, "phone number", value)

    for match in PHONE_ANY.finditer(text):
        value = match.group(0)
        if value not in ALLOWED_PHONES:
            findings.add(where, "phone number", value)

    for match in SESSION_BLOB.finditer(text):
        findings.add(where, "Telegram session string", match.group(0)[:12] + "…")


def tracked_files() -> list[str]:
    out = git("ls-files", "-z")
    return [p for p in out.split("\0") if p]


def staged_files() -> list[str]:
    out = git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z")
    return [p for p in out.split("\0") if p]


def scan_worktree(staged_only: bool) -> Findings:
    findings = Findings()
    allow = SKIP_PATHS | load_allowlist()
    files = staged_files() if staged_only else tracked_files()
    for path in files:
        if path in allow:
            continue
        check_filename(path, findings)
        try:
            if staged_only:
                text = git("show", f":{path}")
            else:
                text = Path(path).read_text(errors="replace")
        except (OSError, UnicodeDecodeError):
            continue
        check_text(text, path, findings)
    return findings


def scan_history() -> Findings:
    findings = Findings()
    log = subprocess.run(
        ["git", "log", "--all", "-p", "--pretty=format:commit %H", "--no-color"],
        capture_output=True, text=True, check=False,
    ).stdout
    allow = SKIP_PATHS | load_allowlist()
    commit = "?"
    path = "?"
    for line in log.splitlines():
        if line.startswith("commit "):
            commit = line.split()[1][:12]
            path = "?"
            continue
        if line.startswith("+++ b/"):
            path = line[6:].strip()
            continue
        if line.startswith("+++ /dev/null"):
            path = "?"
            continue
        if not line.startswith("+"):
            continue
        if path in allow:
            continue
        added = line[1:]
        local = Findings()
        check_text(added, f"commit {commit}", local)
        for where, what, value in local.items:
            findings.add(where, what, value)
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scan for leaked Telegram secrets")
    parser.add_argument("--staged", action="store_true",
                        help="only scan files staged for commit")
    parser.add_argument("--history", action="store_true",
                        help="scan every commit in the repository")
    args = parser.parse_args(argv)

    root = repo_root()
    if root is None:
        print("check_secrets: not inside a git repository", file=sys.stderr)
        return 2

    findings = Findings()
    if args.history:
        findings = scan_history()
        scope = "history"
    else:
        findings = scan_worktree(staged_only=args.staged)
        scope = "staged files" if args.staged else "tracked files"

    if findings:
        print(f"TelegramDrive secret scan ({scope}): problems found", file=sys.stderr)
        findings.report()
        print(
            "\nFix: remove the file/value from the commit, rotate the credential at\n"
            "https://my.telegram.org/apps, and keep live values in\n"
            "~/.telegramdrive/config.yaml (gitignored).",
            file=sys.stderr,
        )
        return 1

    print(f"Secret scan ({scope}): clean \u2705")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
