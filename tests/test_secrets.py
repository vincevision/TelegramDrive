"""The secret scanner must catch real leaks and ignore placeholders."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_secrets.py"


def run(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=cwd, capture_output=True, text=True,
    )


def git_repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.email", "t@e.st"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.name", "Test"], check=True)
    return tmp_path


def commit(repo: Path, message: str = "fixture") -> None:
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", message], check=True)


def test_clean_repo_passes(tmp_path):
    repo = git_repo(tmp_path)
    (repo / "config.example.yaml").write_text(
        "api_id: 1234567\n"
        'api_hash: "0123456789abcdef0123456789abcdef"\n'
        'phone: "+254700000000"\n'
    )
    commit(repo)
    result = run(repo)
    assert result.returncode == 0, result.stderr
    assert "clean" in result.stdout


def test_real_api_hash_is_caught(tmp_path):
    repo = git_repo(tmp_path)
    (repo / "notes.txt").write_text("api_hash: 9f8e7d6c5b4a39281706f5e4d3c2b1a0\n")
    commit(repo)
    result = run(repo)
    assert result.returncode == 1
    assert "api_hash" in result.stderr


def test_real_api_id_and_phone_are_caught(tmp_path):
    repo = git_repo(tmp_path)
    (repo / "conf.yaml").write_text("api_id: 9876543\nphone: \"+254799887766\"\n")
    commit(repo)
    result = run(repo)
    assert result.returncode == 1
    assert "api_id" in result.stderr
    assert "phone" in result.stderr


def test_tracked_session_and_config_files_are_caught(tmp_path):
    repo = git_repo(tmp_path)
    (repo / "telegramdrive.session").write_text("1BVtsOKdeadbeefdeadbeefdeadbeef\n")
    (repo / "config.yaml").write_text("api_id: 1234\n")
    commit(repo)
    result = run(repo)
    assert result.returncode == 1
    assert ".session" in result.stderr or "session" in result.stderr
    assert "config.yaml" in result.stderr


def test_staged_mode_ignores_unstaged_secrets(tmp_path):
    repo = git_repo(tmp_path)
    (repo / "ok.txt").write_text("hello\n")
    commit(repo)
    (repo / "dirty.txt").write_text("api_hash: " + "a" * 32 + "\n")
    # not staged on purpose
    result = run(repo, "--staged")
    assert result.returncode == 0, result.stderr


def test_staged_mode_catches_staged_secret(tmp_path):
    repo = git_repo(tmp_path)
    (repo / "leak.txt").write_text("api_hash: " + "b" * 32 + "\n")
    subprocess.run(["git", "-C", str(repo), "add", "leak.txt"], check=True)
    result = run(repo, "--staged")
    assert result.returncode == 1


def test_history_mode_scans_old_commits(tmp_path):
    repo = git_repo(tmp_path)
    (repo / "leak.txt").write_text("api_hash: " + "c" * 32 + "\n")
    commit(repo)
    (repo / "leak.txt").unlink()
    commit(repo, "remove leak")
    assert run(repo).returncode == 0          # working tree is clean now
    assert run(repo, "--history").returncode == 1  # but history is not


def test_allowlist_skips_fixture_files(tmp_path):
    """The scanner's own fixtures are allowlisted via a tracked file."""
    repo = git_repo(tmp_path)
    (repo / "scripts").mkdir()
    (repo / "scripts" / "secret-scan-allowlist.txt").write_text(
        "# reason\ntests/fake_secret_fixture.py\n"
    )
    (repo / "tests").mkdir()
    (repo / "tests" / "fake_secret_fixture.py").write_text(
        "api_hash: " + "d" * 32 + "\n"
    )
    commit(repo)
    assert run(repo).returncode == 0


def test_this_repository_is_clean():
    """The project itself must pass its own scan."""
    repo_root = SCRIPT.parents[1]
    result = run(repo_root, "--history")
    assert result.returncode == 0, result.stderr
