"""Sync engine — watches a local folder and pushes changes to Telegram.

This powers *mirror mode* (works on every OS with zero drivers):
point it at ~/TelegramDrive-mirror, drop files in, and they appear in
your Telegram backup chat within seconds. It is also the fallback when
FUSE/WinFsp is not installed.

Uses watchdog when available, otherwise a simple polling loop.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from pathlib import Path

from .config import Config
from .metadata import MetadataStore
from .telegram_client import TelegramClient
from .utils import normalize_remote, wait_until_stable

log = logging.getLogger(__name__)


class SyncEngine:
    def __init__(self, cfg: Config, store: MetadataStore, watch_dir: str | Path | None = None):
        self.cfg = cfg
        self.store = store
        self.watch_dir = Path(watch_dir) if watch_dir else cfg.mirror_path
        self.watch_dir.mkdir(parents=True, exist_ok=True)
        self._client: TelegramClient | None = None
        self._stop = threading.Event()
        self._queue: asyncio.Queue | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._observer = None

    # -- one-shot sync -------------------------------------------------
    async def _upload_pending(self, client) -> dict:
        """Upload every new/changed file in watch_dir using an open client."""
        uploaded, skipped = [], []
        for local in sorted(self.watch_dir.rglob("*")):
            if local.is_dir() or local.name.startswith("."):
                continue
            remote = self._remote_for(local)
            before = self.store.get(remote)
            rec = await client.upload_file(local, remote)
            unchanged = (
                before is not None
                and before.telegram_msg_id
                and before.sha256 == rec.sha256
            )
            (skipped if unchanged else uploaded).append(remote)
        return {"uploaded": uploaded, "skipped": skipped}

    async def sync_once(self) -> dict:
        """Upload everything in watch_dir that is new/changed."""
        async with TelegramClient(self.cfg, self.store) as client:
            self._client = client
            if self.store.stats()["files"] == 0:
                await client.rebuild_index()
            return await self._upload_pending(client)

    async def pull_from_telegram(self) -> int:
        """Download the whole drive into watch_dir (first run / new PC)."""
        async with TelegramClient(self.cfg, self.store) as client:
            await client.rebuild_index()
            paths = await client.pull_all(self.watch_dir)
            return len(paths)

    # -- continuous watch ----------------------------------------------
    def _remote_for(self, local: Path) -> str:
        return normalize_remote("/" + local.relative_to(self.watch_dir).as_posix())

    def _schedule(self, coro_fn, *args):
        """Schedule an async upload/delete from a watcher thread."""
        if self._loop is None or not self._loop.is_running():
            return
        asyncio.run_coroutine_threadsafe(coro_fn(*args), self._loop)

    async def _handle_created(self, local: Path) -> None:
        if self._client is None or not local.exists() or local.is_dir():
            return
        stable = await asyncio.to_thread(wait_until_stable, local, self.cfg.stable_seconds)
        if not stable:
            return
        try:
            rec = await self._client.upload_file(local, self._remote_for(local))
            log.info("Synced %s -> %s", local, rec.path)
        except Exception as exc:  # noqa: BLE001
            log.error("Upload failed for %s: %s", local, exc)

    async def _handle_deleted(self, local: Path) -> None:
        if self._client is None:
            return
        remote = self._remote_for(local)
        try:
            await self._client.delete_file(remote)
            log.info("Deleted %s from Telegram", remote)
        except Exception as exc:  # noqa: BLE001
            log.error("Delete failed for %s: %s", remote, exc)

    async def _handle_moved(self, src: Path, dst: Path) -> None:
        await self._handle_deleted(src)
        await self._handle_created(dst)

    def run_forever(self) -> None:
        """Block forever: watch watch_dir and sync changes to Telegram."""
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)

        async def _main():
            async with TelegramClient(self.cfg, self.store) as client:
                self._client = client
                # first run: rebuild the index from Telegram, then upload
                # anything sitting in the mirror folder that isn't there yet
                if self.store.stats()["files"] == 0:
                    await client.rebuild_index()
                pending = await self._upload_pending(client)
                if pending["uploaded"]:
                    log.info("Initial sync uploaded %d file(s)", len(pending["uploaded"]))
                log.info("Watching %s — drop files in and they back up to Telegram", self.watch_dir)
                self._start_watcher()
                while not self._stop.is_set():
                    await asyncio.sleep(0.5)
                self._stop_watcher()

        self._loop.run_until_complete(_main())

    def _start_watcher(self) -> None:
        try:
            from watchdog.events import FileSystemEventHandler
            from watchdog.observers import Observer

            engine = self

            class Handler(FileSystemEventHandler):
                def on_created(self, event):
                    if not event.is_directory:
                        engine._schedule(engine._handle_created, Path(event.src_path))

                def on_modified(self, event):
                    if not event.is_directory:
                        engine._schedule(engine._handle_created, Path(event.src_path))

                def on_deleted(self, event):
                    if not event.is_directory:
                        engine._schedule(engine._handle_deleted, Path(event.src_path))

                def on_moved(self, event):
                    if not event.is_directory:
                        engine._schedule(engine._handle_moved, Path(event.src_path), Path(event.dest_path))

            self._observer = Observer()
            self._observer.schedule(Handler(), str(self.watch_dir), recursive=True)
            self._observer.start()
            log.info("watchdog watcher started")
        except ImportError:
            log.info("watchdog not installed — falling back to polling every %.1fs", self.cfg.poll_interval_seconds)
            self._thread = threading.Thread(target=self._poll_loop, daemon=True)
            self._thread.start()

    def _poll_loop(self) -> None:
        seen: dict[str, tuple[int, float]] = {}
        while not self._stop.is_set():
            current = {}
            for local in self.watch_dir.rglob("*"):
                if local.is_file() and not local.name.startswith("."):
                    st = local.stat()
                    current[str(local)] = (st.st_size, st.st_mtime)
            for path, sig in current.items():
                if seen.get(path) != sig:
                    seen[path] = sig
                    self._schedule(self._handle_created, Path(path))
            for path in list(seen):
                if path not in current:
                    del seen[path]
                    self._schedule(self._handle_deleted, Path(path))
            time.sleep(self.cfg.poll_interval_seconds)

    def _stop_watcher(self) -> None:
        if self._observer:
            self._observer.stop()
            self._observer.join(timeout=2)
            self._observer = None

    def stop(self) -> None:
        self._stop.set()
