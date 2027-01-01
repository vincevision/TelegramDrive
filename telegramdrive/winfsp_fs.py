"""Windows virtual drive adapter via WinFsp (https://winfsp.dev) + winfspy.

WinFsp is a free, stable Windows filesystem driver that lets a Python
process expose a virtual drive letter (e.g. T:) in Explorer. It is the
recommended way to get a *real* drive on Windows; mirror mode needs no
driver at all.

This module imports cleanly on any OS (winfspy is only required to mount).
"""

from __future__ import annotations

import errno
import logging
import stat
import threading
import time
from functools import wraps
from pathlib import Path, PureWindowsPath
from typing import Any

from .config import Config
from .fuse_fs import VirtualFS
from .metadata import MetadataStore
from .utils import normalize_remote, remote_name, remote_parent

log = logging.getLogger(__name__)

try:
    from winfspy import (
        BaseFileContext,
        BaseFileSystemOperations,
        CREATE_FILE_CREATE_OPTIONS,
        FILE_ATTRIBUTE,
        FileSystem,
        NTStatusAccessDenied,
        NTStatusDirectoryNotEmpty,
        NTStatusNotADirectory,
        NTStatusObjectNameCollision,
        NTStatusObjectNameNotFound,
    )
    from winfspy.plumbing.security_descriptor import SecurityDescriptor
    from winfspy.plumbing.win32_filetime import filetime_now

    WINFPY_AVAILABLE = True
except ImportError:  # pragma: no cover — winfspy only installs on Windows
    WINFPY_AVAILABLE = False

    class BaseFileContext:  # type: ignore[no-redef]
        pass

    class BaseFileSystemOperations:  # type: ignore[no-redef]
        pass

    class _Status(Exception):
        pass

    (
        NTStatusAccessDenied,
        NTStatusDirectoryNotEmpty,
        NTStatusNotADirectory,
        NTStatusObjectNameCollision,
        NTStatusObjectNameNotFound,
    ) = (_Status,) * 5

    class _Attr:
        FILE_ATTRIBUTE_DIRECTORY = 0x10
        FILE_ATTRIBUTE_ARCHIVE = 0x20
        INVALID_FILE_ATTRIBUTES = 0xFFFFFFFF

    FILE_ATTRIBUTE = _Attr()  # type: ignore[assignment]
    CREATE_FILE_CREATE_OPTIONS = _Attr()  # type: ignore[assignment]
    SecurityDescriptor = None  # type: ignore[assignment]
    filetime_now = lambda: 0  # noqa: E731


FSP_CLEANUP_DELETE = 0x01
SD_STRING = "O:BAG:BAD:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;FA;;;WD)"
UNIX_EPOCH_TO_FILETIME = 11644473600 * 10_000_000


def _to_filetime(unix_ts: float) -> int:
    return int(unix_ts * 10_000_000) + UNIX_EPOCH_TO_FILETIME


def _remote_of(file_name: str) -> str:
    """Convert a WinFsp path ('\\docs\\a.txt') to a drive path ('/docs/a.txt')."""
    return normalize_remote(str(file_name).replace("\\", "/"))


def _operation(fn):
    """Serialize WinFsp callbacks and log failures (unhandled errors become
    STATUS_UNEXPECTED_IO_ERROR inside winfspy)."""
    name = fn.__name__

    @wraps(fn)
    def wrapper(self, *args, **kwargs):
        with self._lock:
            try:
                return fn(self, *args, **kwargs)
            except Exception:
                log.exception("WinFsp operation %s failed: %r", name, args[:2])
                raise

    return wrapper


class _Context(BaseFileContext):
    def __init__(self, path: str, is_dir: bool, security_descriptor):
        self.path = path
        self.is_dir = is_dir
        self.security_descriptor = security_descriptor
        self.dirty = False


class TelegramDriveOperations(BaseFileSystemOperations):
    """Exposes the pure-Python VirtualFS to Windows via WinFsp."""

    def __init__(self, cfg: Config, store: MetadataStore, client_factory=None):
        super().__init__()
        self.vfs = VirtualFS(cfg, store, client_factory)
        self._lock = threading.Lock()
        self._volume_info = {
            "total_size": 1024**4,
            "free_size": 1024**4,
            "volume_label": "TelegramDrive",
        }
        self._sd = (
            SecurityDescriptor.from_string(SD_STRING)
            if WINFPY_AVAILABLE and SecurityDescriptor is not None
            else None
        )

    def _file_info(self, path: str) -> dict[str, Any]:
        attr = self.vfs.getattr(path)
        is_dir = stat.S_ISDIR(attr["st_mode"])
        now = filetime_now()
        mtime = _to_filetime(attr["st_mtime"]) if attr["st_mtime"] else now
        ctime = _to_filetime(attr["st_ctime"]) if attr["st_ctime"] else now
        return {
            "file_attributes": (
                FILE_ATTRIBUTE.FILE_ATTRIBUTE_DIRECTORY
                if is_dir
                else FILE_ATTRIBUTE.FILE_ATTRIBUTE_ARCHIVE
            ),
            "allocation_size": attr["st_size"],
            "file_size": attr["st_size"],
            "creation_time": ctime,
            "last_access_time": mtime,
            "last_write_time": mtime,
            "change_time": now,
            "index_number": attr["st_ino"],
        }

    @_operation
    def get_volume_info(self) -> dict:
        return self._volume_info

    @_operation
    def set_volume_label(self, volume_label: str) -> None:
        self._volume_info["volume_label"] = volume_label

    @_operation
    def get_security_by_name(self, file_name: str):
        path = _remote_of(file_name)
        info = self._file_info(path)
        return info["file_attributes"], self._sd.handle, self._sd.size

    @_operation
    def create(self, file_name, create_options, granted_access, file_attributes,
               security_descriptor, allocation_size):
        path = _remote_of(file_name)
        parent = remote_parent(path)
        if self.vfs.store.get(parent) is None:
            raise NTStatusObjectNameNotFound()
        is_dir = bool(create_options & CREATE_FILE_CREATE_OPTIONS.FILE_DIRECTORY_FILE)
        if self.vfs.store.get(path) is not None:
            raise NTStatusObjectNameCollision()
        self.vfs.create(path, is_dir=is_dir)
        return _Context(path, is_dir, self._sd)

    @_operation
    def open(self, file_name, create_options, granted_access):
        path = _remote_of(file_name)
        rec = self.vfs.store.get(path)
        if rec is None:
            raise NTStatusObjectNameNotFound()
        return _Context(path, bool(rec.is_dir), self._sd)

    @_operation
    def get_security(self, file_context):
        return file_context.security_descriptor

    @_operation
    def get_file_info(self, file_context):
        return self._file_info(file_context.path)

    @_operation
    def set_basic_info(self, file_context, file_attributes, creation_time,
                       last_access_time, last_write_time, change_time, file_info):
        return self._file_info(file_context.path)

    @_operation
    def set_file_size(self, file_context, new_size, set_allocation_size):
        if not set_allocation_size:
            cache = self.vfs._cache_file(file_context.path)
            cache.parent.mkdir(parents=True, exist_ok=True)
            with open(cache, "w+b") as f:
                f.truncate(new_size)
            self.vfs._refresh_meta(file_context.path)
            file_context.dirty = True

    @_operation
    def overwrite(self, file_context, file_attributes, replace_file_attributes, allocation_size):
        cache = self.vfs._cache_file(file_context.path)
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(b"")
        self.vfs._refresh_meta(file_context.path)
        file_context.dirty = True

    @_operation
    def can_delete(self, file_context, file_name: str) -> None:
        path = _remote_of(file_name)
        if self.vfs.store.get(path) is None:
            raise NTStatusObjectNameNotFound()
        if self.vfs.store.list_dir(path):
            raise NTStatusDirectoryNotEmpty()

    @_operation
    def read_directory(self, file_context, marker):
        path = file_context.path
        if not file_context.is_dir:
            raise NTStatusNotADirectory()
        entries = []
        if path != "/":
            parent_info = self._file_info(remote_parent(path))
            entries.append({"file_name": ".", **self._file_info(path)})
            entries.append({"file_name": "..", **parent_info})
        for rec in self.vfs.store.list_dir(path):
            entries.append({"file_name": rec.name, **self._file_info(rec.path)})
        entries.sort(key=lambda e: e["file_name"])
        if marker is None:
            return entries
        for i, entry in enumerate(entries):
            if entry["file_name"] == marker:
                return entries[i + 1 :]
        return []

    @_operation
    def get_dir_info_by_name(self, file_context, file_name):
        path = normalize_remote(file_context.path.rstrip("/") + "/" + file_name)
        if self.vfs.store.get(path) is None:
            raise NTStatusObjectNameNotFound()
        return {"file_name": file_name, **self._file_info(path)}

    @_operation
    def read(self, file_context, offset, length):
        return self.vfs.read_path(file_context.path, offset, length)

    @_operation
    def write(self, file_context, buffer, offset, write_to_end_of_file, constrained_io):
        cache = self.vfs._cache_file(file_context.path)
        cache.parent.mkdir(parents=True, exist_ok=True)
        with open(cache, "r+b" if cache.exists() else "w+b") as f:
            f.seek(offset)
            f.write(buffer)
        self.vfs._refresh_meta(file_context.path)
        file_context.dirty = True
        return len(buffer)

    @_operation
    def rename(self, file_context, file_name, new_file_name, replace_if_exists):
        old = _remote_of(file_name)
        new = _remote_of(new_file_name)
        if self.vfs.store.get(old) is None:
            raise NTStatusObjectNameNotFound()
        if self.vfs.store.get(new) and not replace_if_exists:
            raise NTStatusObjectNameCollision()
        self.vfs.rename(old, new)
        file_context.path = new

    @_operation
    def cleanup(self, file_context, file_name, flags) -> None:
        if flags & FSP_CLEANUP_DELETE:
            rec = self.vfs.store.get(file_context.path)
            if rec and rec.is_dir and self.vfs.store.list_dir(file_context.path):
                raise NTStatusDirectoryNotEmpty()
            if rec:
                if rec.is_dir:
                    self.vfs.rmdir(file_context.path)
                else:
                    self.vfs.unlink(file_context.path)
            file_context.dirty = False
        elif file_context.dirty:
            self.vfs.upload_sync(file_context.path)
            file_context.dirty = False

    @_operation
    def flush(self, file_context) -> None:
        if file_context.dirty:
            self.vfs.upload_sync(file_context.path)
            file_context.dirty = False


def mount_winfsp(cfg: Config, store: MetadataStore, client_factory=None,
                 mountpoint: str | None = None) -> None:
    if not WINFPY_AVAILABLE:
        raise RuntimeError(
            "winfspy is not installed. Install WinFsp (https://winfsp.dev) and run:\n"
            "    pip install winfspy\n"
            "Or use mirror mode instead: telegramdrive mount --mode mirror"
        )
    mp = mountpoint or str(cfg.mount_path)
    Path(mp).parent.mkdir(parents=True, exist_ok=True)
    is_drive = len(mp) == 2 and mp[1] == ":"  # e.g. "T:"
    operations = TelegramDriveOperations(cfg, store, client_factory)
    fs = FileSystem(
        mp,
        operations,
        sector_size=512,
        sectors_per_allocation_unit=1,
        volume_creation_time=filetime_now(),
        file_info_timeout=1000,
        case_sensitive_search=0,
        case_preserved_names=1,
        unicode_on_disk=1,
        persistent_acls=1,
        post_cleanup_when_modified_only=1,
        um_file_context_is_user_context2=1,
        file_system_name="TelegramDrive",
        reject_irp_prior_to_transact0=not is_drive,
    )
    log.info("Mounting TelegramDrive (WinFsp) at %s — Ctrl+C to unmount", mp)
    fs.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        log.info("Unmounting %s", mp)
    finally:
        fs.stop()
