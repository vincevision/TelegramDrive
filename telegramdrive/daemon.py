"""Run TelegramDrive as a background daemon (sync watcher + optional mount).

Usage: python -m telegramdrive.daemon [--mirror-dir DIR]
On Linux use the bundled systemd unit; on macOS the launchd plist;
on Windows run `telegramdrive sync --watch` from Task Scheduler / NSSM.
See docs/ for per-OS instructions.
"""

from __future__ import annotations

import argparse
import logging

from .config import load_config
from .metadata import MetadataStore
from .sync_engine import SyncEngine

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def main() -> int:
    ap = argparse.ArgumentParser(description="TelegramDrive sync daemon")
    ap.add_argument("--config", default=None)
    ap.add_argument("--mirror-dir", default=None)
    args = ap.parse_args()

    cfg = load_config(args.config)
    cfg.ensure_dirs()
    store = MetadataStore(cfg.db_file)
    engine = SyncEngine(cfg, store, watch_dir=args.mirror_dir or cfg.mirror_path)
    try:
        engine.run_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
