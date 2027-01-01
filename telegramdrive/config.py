"""Configuration loading: YAML file + environment overrides."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .utils import expand

DEFAULT_DIR = Path.home() / ".telegramdrive"
DEFAULT_CONFIG = DEFAULT_DIR / "config.yaml"

ENV_MAP = {
    "TELEGRAMDRIVE_API_ID": "api_id",
    "TELEGRAMDRIVE_API_HASH": "api_hash",
    "TELEGRAMDRIVE_PHONE": "phone",
    "TELEGRAMDRIVE_BACKUP_CHAT_ID": "backup_chat_id",
    "TELEGRAMDRIVE_MOUNT_POINT": "mount_point",
    "TELEGRAMDRIVE_MIRROR_DIR": "mirror_dir",
}


@dataclass
class Config:
    api_id: int = 0
    api_hash: str = ""
    phone: str = ""
    backup_chat_id: str = ""
    backup_chat_title: str = "TelegramDrive Backup"
    mount_point: str = "~/TelegramDrive"
    mirror_dir: str = "~/TelegramDrive-mirror"
    cache_dir: str = "~/.telegramdrive/cache"
    db_path: str = "~/.telegramdrive/telegramdrive.db"
    session_file: str = "~/.telegramdrive/telegramdrive.session"
    chunk_size_mb: int = 1900
    stable_seconds: float = 1.5
    poll_interval_seconds: float = 2.0

    # -- derived paths -------------------------------------------------
    @property
    def mount_path(self) -> Path:
        return expand(self.mount_point)

    @property
    def mirror_path(self) -> Path:
        return expand(self.mirror_dir)

    @property
    def cache_path(self) -> Path:
        return expand(self.cache_dir)

    @property
    def db_file(self) -> Path:
        return expand(self.db_path)

    @property
    def session_path(self) -> Path:
        return expand(self.session_file)

    @property
    def is_configured(self) -> bool:
        return bool(self.api_id and self.api_hash)

    def ensure_dirs(self) -> None:
        for p in (self.cache_path, self.db_file.parent, self.session_path.parent):
            p.mkdir(parents=True, exist_ok=True)


def load_config(path: str | Path | None = None) -> Config:
    """Load config from YAML (default ~/.telegramdrive/config.yaml),
    then apply TELEGRAMDRIVE_* environment overrides."""
    cfg_path = expand(path) if path else DEFAULT_CONFIG
    data: dict = {}
    if cfg_path.exists():
        with open(cfg_path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

    # env overrides win over file
    for env, key in ENV_MAP.items():
        if os.environ.get(env):
            data[key] = os.environ[env]

    known = {f for f in Config.__dataclass_fields__}  # type: ignore[attr-defined]
    filtered = {k: v for k, v in data.items() if k in known and v is not None}
    # api_id may arrive as string from env
    if "api_id" in filtered:
        try:
            filtered["api_id"] = int(filtered["api_id"])
        except (TypeError, ValueError):
            filtered["api_id"] = 0
    return Config(**filtered)


def save_config(cfg: Config, path: str | Path | None = None) -> Path:
    cfg_path = expand(path) if path else DEFAULT_CONFIG
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    data = {k: getattr(cfg, k) for k in Config.__dataclass_fields__}  # type: ignore[attr-defined]
    with open(cfg_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, sort_keys=False)
    try:
        os.chmod(cfg_path, 0o600)  # contains api_hash — keep private
    except OSError:
        pass
    return cfg_path


def write_example_config(path: str | Path | None = None) -> Path:
    """Write a starter config with placeholders (used by `telegramdrive init`)."""
    cfg_path = expand(path) if path else DEFAULT_CONFIG
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    if not cfg_path.exists():
        cfg = Config()
        save_config(cfg, cfg_path)
    return cfg_path
