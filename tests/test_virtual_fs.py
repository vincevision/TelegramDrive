"""VirtualFS core logic — no FUSE driver or Telegram needed."""
import os

import pytest

from telegramdrive.config import Config
from telegramdrive.fuse_fs import VirtualFS
from telegramdrive.metadata import FileRecord, MetadataStore


@pytest.fixture
def vfs(tmp_path):
    cfg = Config(cache_dir=str(tmp_path / "cache"), db_path=str(tmp_path / "db.sqlite"))
    store = MetadataStore(cfg.db_file)
    return VirtualFS(cfg, store, client_factory=None)


def test_create_write_read(vfs):
    vfs.create("/hello.txt")
    fh = vfs.open("/hello.txt", os.O_RDWR)
    vfs.write(fh, 0, b"hello drive")
    vfs.release(fh)
    fh2 = vfs.open("/hello.txt", os.O_RDONLY)
    assert vfs.read(fh2, 0, 100) == b"hello drive"
    vfs.release(fh2)


def test_readdir_and_getattr(vfs):
    vfs.create("/docs", is_dir=True)
    vfs.create("/docs/a.txt")
    assert "a.txt" in vfs.readdir("/docs")
    assert vfs.getattr("/docs/a.txt")["st_size"] == 0


def test_unlink_and_rmdir(vfs):
    vfs.create("/x.txt")
    vfs.unlink("/x.txt")
    with pytest.raises(FileNotFoundError):
        vfs.getattr("/x.txt")
    vfs.mkdir("/empty")
    vfs.rmdir("/empty")


def test_rename(vfs):
    vfs.create("/old.txt")
    fh = vfs.open("/old.txt", os.O_RDWR)
    vfs.write(fh, 0, b"data")
    vfs.release(fh)
    vfs.rename("/old.txt", "/new.txt")
    assert vfs.store.get("/new.txt") is not None
