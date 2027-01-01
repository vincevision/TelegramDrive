"""Virtual filesystem — makes TelegramDrive appear as a real drive.

Three modes, one core:

1. **FUSE (Linux) / macFUSE (macOS)** via fusepy — mount at ~/TelegramDrive,
   browse/edit in Finder/Files like a normal folder.
2. **WinFsp (Windows)** via winfspy — mount as a drive letter (e.g. T:).
3. **Mirror (every OS, no driver)** — a plain folder watched by SyncEngine.
   Always available; use this if you don't want to install a filesystem driver.

The pure-Python `VirtualFS` core below is fully testable without any
filesystem driver installed; the FUSE/WinFsp adapters are thin wrappers.
"""

from __future__ import annotations

import errno
import logging
import os
import stat
import time
from pathlib import Path

from .config import Config
from .metadata import FileRecord, MetadataStore
from .utils import normalize_remote, remote_name, remote_parent

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Pure-Python core (no FUSE dependency)
# ---------------------------------------------------------------------------
class VirtualFS:
    """File tree backed by the SQLite index + on-disk cache.

    Reads download from Telegram on first access and cache locally.
    Writes buffer to the cache file and upload to Telegram on close/flush.
    """

    def __init__(self, cfg: Config, store: MetadataStore, client_factory=None):
        self.cfg = cfg
        self.store = store
        # client_factory returns a connected, *synchronous* client proxy
        # exposing upload_file/download_file/delete_file.
        self.client = client_factory() if client_factory else None
        self.cache = cfg.cache_path
        self.cache.mkdir(parents=True, exist_ok=True)
        self._open: dict[int, dict] = {}  # fh -> {path, flags, dirty}
        self._next_fh = 1

    # -- path helpers --------------------------------------------------
    def _cache_file(self, path: str) -> Path:
        return self.cache / normalize_remote(path).lstrip("/")

    def download_sync(self, path: str) -> Path:
        """Download from Telegram if not already cached. Returns cache path."""
        cache_file = self._cache_file(path)
        if cache_file.exists():
            return cache_file
        if self.client is None:
            raise FileNotFoundError(errno.ENOENT, "Not cached and no Telegram client", path)
        self.client.download_file(path, cache_file)
        return cache_file

    def upload_sync(self, path: str) -> None:
        cache_file = self._cache_file(path)
        if not cache_file.exists() or self.client is None:
            return
        self.client.upload_file(cache_file, path)

    def _refresh_meta(self, path: str) -> None:
        """Update the index entry's size/mtime from the cache file."""
        rec = self.store.get(path)
        cache_file = self._cache_file(path)
        if rec is None or not cache_file.exists():
            return
        st = cache_file.stat()
        rec.size = st.st_size
        rec.mtime = st.st_mtime
        rec.sha256 = ""
        self.store.upsert(rec)

    # -- operations used by every adapter ------------------------------
    def getattr(self, path: str) -> dict:
        path = normalize_remote(path)
        rec = self.store.get(path)
        if rec is None:
            raise FileNotFoundError(errno.ENOENT, "No such file", path)
        now = time.time()
        return {
            "st_mode": (stat.S_IFDIR | 0o755) if rec.is_dir else (stat.S_IFREG | 0o644),
            "st_ino": abs(hash(path)) % (2**63),
            "st_nlink": 1,
            "st_uid": os.getuid() if hasattr(os, "getuid") else 0,
            "st_gid": os.getgid() if hasattr(os, "getgid") else 0,
            "st_size": 0 if rec.is_dir else rec.size,
            "st_atime": rec.mtime or now,
            "st_mtime": rec.mtime or now,
            "st_ctime": rec.created_at or now,
        }

    def readdir(self, path: str) -> list[str]:
        path = normalize_remote(path)
        rec = self.store.get(path)
        if rec is None:
            raise FileNotFoundError(errno.ENOENT, "No such directory", path)
        if not rec.is_dir:
            raise NotADirectoryError(errno.ENOTDIR, "Not a directory", path)
        return [r.name for r in self.store.list_dir(path)]

    def create(self, path: str, is_dir: bool = False) -> None:
        path = normalize_remote(path)
        self.store.ensure_dir(remote_parent(path))
        if is_dir:
            self.store.ensure_dir(path)
        else:
            if self.store.get(path) is None:
                self.store.upsert(
                    FileRecord(path=path, name=remote_name(path), size=0, mtime=time.time())
                )
            cache_file = self._cache_file(path)
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.touch(exist_ok=True)

    def open(self, path: str, flags: int) -> int:
        path = normalize_remote(path)
        rec = self.store.get(path)
        if rec is None:
            if flags & os.O_CREAT:
                self.create(path)
            else:
                raise FileNotFoundError(errno.ENOENT, "No such file", path)
        fh = self._next_fh
        self._next_fh += 1
        self._open[fh] = {"path": path, "flags": flags, "dirty": False}
        return fh

    def read_path(self, path: str, offset: int, size: int) -> bytes:
        """Read a range of a file by path (used by the WinFsp adapter)."""
        cache_file = self.download_sync(path)
        with open(cache_file, "rb") as f:
            f.seek(offset)
            return f.read(size)

    def read(self, fh: int, offset: int, size: int) -> bytes:
        info = self._open.get(fh)
        if info is None:
            raise OSError(errno.EBADF, "Bad file handle")
        return self.read_path(info["path"], offset, size)

    def write(self, fh: int, offset: int, data: bytes) -> int:
        info = self._open.get(fh)
        if info is None:
            raise OSError(errno.EBADF, "Bad file handle")
        cache_file = self._cache_file(info["path"])
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        with open(cache_file, "r+b" if cache_file.exists() else "w+b") as f:
            f.seek(offset)
            f.write(data)
        info["dirty"] = True
        self._refresh_meta(info["path"])
        return len(data)

    def truncate(self, path: str, length: int) -> None:
        path = normalize_remote(path)
        cache_file = self.download_sync(path)
        with open(cache_file, "r+b") as f:
            f.truncate(length)
        self._refresh_meta(path)
        self.upload_sync(path)

    def flush(self, fh: int) -> None:
        info = self._open.get(fh)
        if info and info["dirty"]:
            self._refresh_meta(info["path"])
            try:
                self.upload_sync(info["path"])
                info["dirty"] = False
            except Exception as exc:  # noqa: BLE001
                log.error("Upload on flush failed for %s: %s", info["path"], exc)

    def release(self, fh: int) -> None:
        info = self._open.pop(fh, None)
        if info:
            if info["dirty"]:
                self._refresh_meta(info["path"])
                try:
                    self.upload_sync(info["path"])
                except Exception as exc:  # noqa: BLE001
                    log.error("Upload on close failed for %s: %s", info["path"], exc)

    def unlink(self, path: str) -> None:
        path = normalize_remote(path)
        rec = self.store.get(path)
        if rec is None:
            raise FileNotFoundError(errno.ENOENT, "No such file", path)
        if rec.is_dir:
            raise IsADirectoryError(errno.EISDIR, "Is a directory", path)
        if self.client is not None:
            self.client.delete_file(path)
        else:
            self.store.delete(path)
        self._cache_file(path).unlink(missing_ok=True)

    def mkdir(self, path: str) -> None:
        self.create(path, is_dir=True)

    def rmdir(self, path: str) -> None:
        path = normalize_remote(path)
        if self.store.list_dir(path):
            raise OSError(errno.ENOTEMPTY, "Directory not empty", path)
        self.store.delete(path)

    def rename(self, old: str, new: str) -> None:
        old = normalize_remote(old)
        new = normalize_remote(new)
        rec = self.store.get(old)
        if rec is None:
            raise FileNotFoundError(errno.ENOENT, "No such file", old)
        self.store.ensure_dir(remote_parent(new))
        if self.client is not None:
            cache_file = self.download_sync(old)
            self.client.upload_file(cache_file, new)
            self.client.delete_file(old)
        else:
            self.store.delete(old)
            rec.path = new
            rec.name = remote_name(new)
            self.store.upsert(rec)
        old_cache = self._cache_file(old)
        new_cache = self._cache_file(new)
        if old_cache.exists():
            new_cache.parent.mkdir(parents=True, exist_ok=True)
            old_cache.rename(new_cache)


# ---------------------------------------------------------------------------
# FUSE adapter (Linux / macOS)
# ---------------------------------------------------------------------------
def mount_fuse(cfg: Config, store: MetadataStore, client_factory=None, mountpoint: str | None = None):
    try:
        import fuse  # fusepy
    except ImportError as exc:
        raise RuntimeError(
            "fusepy is not installed. Install it with: pip install fusepy\n"
            "Linux: also install the fuse package (apt install fuse / dnf install fuse).\n"
            "macOS: install macFUSE from https://macfuse.github.io\n"
            "Or use mirror mode instead: telegramdrive mount --mode mirror"
        ) from exc

    vfs = VirtualFS(cfg, store, client_factory)
    mp = mountpoint or str(cfg.mount_path)
    Path(mp).mkdir(parents=True, exist_ok=True)

    class TelegramDriveOperations(fuse.Operations):
        def getattr(self, path, fh=None):
            return vfs.getattr(path)

        def readdir(self, path, fh=None):
            return [".", ".."] + vfs.readdir(path)

        def open(self, path, flags):
            return vfs.open(path, flags)

        def read(self, path, size, offset, fh):
            return vfs.read(fh, offset, size)

        def write(self, path, data, offset, fh):
            return vfs.write(fh, offset, data)

        def flush(self, path, fh):
            vfs.flush(fh)
            return 0

        def release(self, path, fh):
            vfs.release(fh)

        def create(self, path, mode, fi=None):
            vfs.create(path)
            return vfs.open(path, os.O_RDWR)

        def unlink(self, path):
            vfs.unlink(path)

        def mkdir(self, path, mode):
            vfs.mkdir(path)

        def rmdir(self, path):
            vfs.rmdir(path)

        def rename(self, old, new):
            vfs.rename(old, new)

        def truncate(self, path, length, fh=None):
            vfs.truncate(path, length)

    log.info("Mounting TelegramDrive (FUSE) at %s — Ctrl+C to unmount", mp)
    fuse.FUSE(TelegramDriveOperations(), mp, foreground=True)


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------
def mount(cfg: Config, store: MetadataStore, mode: str = "auto",
          client_factory=None, mountpoint: str | None = None) -> None:
    import platform

    if mode == "mirror":
        from .sync_engine import SyncEngine

        engine = SyncEngine(cfg, store, watch_dir=mountpoint or cfg.mirror_path)
        log.info("Mirror mode: %s is your drive — files there auto-backup to Telegram", engine.watch_dir)
        engine.run_forever()
        return

    system = platform.system()
    if mode == "auto":
        mode = "winfsp" if system == "Windows" else "fuse"

    if mode == "fuse":
        mount_fuse(cfg, store, client_factory, mountpoint)
    elif mode == "winfsp":
        from .winfsp_fs import mount_winfsp

        mount_winfsp(cfg, store, client_factory, mountpoint)
    else:
        raise ValueError(f"Unknown mount mode: {mode!r} (use auto, fuse, winfsp or mirror)")
