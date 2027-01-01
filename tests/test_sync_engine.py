"""SyncEngine with a fake Telegram client — proves drop-file -> backup flow."""
import asyncio
from pathlib import Path

from telegramdrive.config import Config
from telegramdrive.metadata import MetadataStore
from telegramdrive.sync_engine import SyncEngine
from telegramdrive.utils import sha256_of_file


class FakeTelegramClient:
    """Records uploads/deletes instead of talking to Telegram."""

    def __init__(self, cfg, store):
        self.cfg = cfg
        self.store = store
        self.uploaded = []
        self.deleted = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return None

    async def rebuild_index(self):
        return 0

    async def upload_file(self, local_path, remote_path=None):
        from telegramdrive.metadata import FileRecord
        from telegramdrive.utils import guess_mime, normalize_remote

        local = Path(local_path)
        remote = normalize_remote(remote_path or ("/" + local.name))
        rec = FileRecord(
            path=remote, name=local.name, size=local.stat().st_size,
            mime=guess_mime(remote), sha256=sha256_of_file(local),
            telegram_msg_id=len(self.uploaded) + 1,
        )
        self.store.upsert(rec)
        self.uploaded.append(remote)
        return rec

    async def delete_file(self, remote_path):
        self.deleted.append(remote_path)
        return self.store.delete(remote_path)


def test_sync_once_uploads_new_files(tmp_path, monkeypatch):
    cfg = Config(
        cache_dir=str(tmp_path / "cache"),
        db_path=str(tmp_path / "db.sqlite"),
        mirror_dir=str(tmp_path / "mirror"),
    )
    store = MetadataStore(cfg.db_file)
    mirror = tmp_path / "mirror"
    mirror.mkdir(parents=True)
    (mirror / "note.txt").write_text("hello backup")
    (mirror / "docs").mkdir()
    (mirror / "docs" / "a.pdf").write_bytes(b"%PDF-fake")

    engine = SyncEngine(cfg, store, watch_dir=mirror)
    fake = FakeTelegramClient(cfg, store)
    monkeypatch.setattr("telegramdrive.sync_engine.TelegramClient", lambda c, s: fake)

    result = asyncio.run(engine.sync_once())
    assert set(fake.uploaded) == {"/note.txt", "/docs/a.pdf"}
    assert store.get("/note.txt") is not None
    assert store.stats()["files"] == 2
