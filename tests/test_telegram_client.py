"""Telegram backend logic with a fake Telethon client (no network)."""
import asyncio
from types import SimpleNamespace

from telegramdrive.config import Config
from telegramdrive.metadata import MetadataStore
from telegramdrive.telegram_client import TelegramClient
from telegramdrive.utils import caption_for


class FakeTelethon:
    def __init__(self, messages):
        self._messages = messages  # newest first

    async def connect(self):
        return None

    async def disconnect(self):
        return None

    async def is_user_authorized(self):
        return True

    async def get_entity(self, _id):
        return SimpleNamespace(id=-100123, title="TelegramDrive Backup")

    async def iter_dialogs(self):
        return []

    async def iter_messages(self, _chat):
        for m in self._messages:
            yield m


def _make_client(tmp_path, messages):
    cfg = Config(
        api_id=1, api_hash="hash", backup_chat_id="-100123",
        cache_dir=str(tmp_path / "cache"), db_path=str(tmp_path / "db.sqlite"),
        session_file=str(tmp_path / "session"),
    )
    store = MetadataStore(cfg.db_file)
    client = TelegramClient(cfg, store)
    client._client = FakeTelethon(messages)
    return client, store


def test_rebuild_index_single_file(tmp_path):
    msg = SimpleNamespace(id=7, caption=caption_for("/docs/hello.txt", "abc", 12, 100.0), text=None)
    client, store = _make_client(tmp_path, [msg])
    n = asyncio.run(client.rebuild_index())
    assert n == 1
    rec = store.get("/docs/hello.txt")
    assert rec.sha256 == "abc" and rec.size == 12
    assert rec.telegram_msg_id == 7 and rec.telegram_file_id == "7"
    assert store.get("/docs").is_dir is True


def test_rebuild_index_multipart_grouping(tmp_path):
    cap = caption_for("/big.zip", "digest", 5_000_000_000, 100.0)
    messages = [
        SimpleNamespace(id=12, caption=caption_for("/big.zip.part2of2", "digest", 5_000_000_000, 100.0), text=None),
        SimpleNamespace(id=11, caption=caption_for("/big.zip.part1of2", "digest", 5_000_000_000, 100.0), text=None),
        SimpleNamespace(id=10, caption=cap, text=None),
        SimpleNamespace(id=9, caption="not a caption", text=None),
    ]
    client, store = _make_client(tmp_path, messages)
    n = asyncio.run(client.rebuild_index())
    assert n == 1
    rec = store.get("/big.zip")
    assert rec is not None
    assert rec.telegram_file_id == "11,12"
    assert rec.sha256 == "digest"
    assert store.get("/big.zip.part1of2") is None


def test_rebuild_index_clears_stale_entries(tmp_path):
    client, store = _make_client(tmp_path, [])
    store.upsert(__import__("telegramdrive.metadata", fromlist=["FileRecord"]).FileRecord(
        path="/gone.txt", name="gone.txt", size=3, telegram_msg_id=99
    ))
    assert asyncio.run(client.rebuild_index()) == 0
    assert store.get("/gone.txt") is None


def test_upload_sends_explicit_filename_attribute(tmp_path):
    """Telegram must show the drive name, not our temp part file name."""
    import asyncio

    from telethon.tl import types as tl_types

    from telegramdrive.config import Config
    from telegramdrive.metadata import MetadataStore
    from telegramdrive.telegram_client import TelegramClient

    cfg = Config(api_id=1, api_hash="h", cache_dir=str(tmp_path / "c"),
                 db_path=str(tmp_path / "db"), session_file=str(tmp_path / "s"))
    store = MetadataStore(cfg.db_file)
    client = TelegramClient(cfg, store)

    sent = {}

    class FakeMsg:
        id = 11

    class FakeTL:
        async def send_file(self, chat, path, **kw):
            sent.setdefault("attributes", kw.get("attributes"))
            sent.setdefault("caption", kw.get("caption"))
            return FakeMsg()

    async def fake_chat():
        return "chat"

    async def fake_delete(msg_id):
        return None

    client._client = FakeTL()
    client.ensure_backup_chat = fake_chat
    client._delete_message = fake_delete

    src = tmp_path / "WhatsApp Image 2027-01-01 at 16.27.16 (4).jpeg"
    src.write_bytes(b"x" * 1024)

    asyncio.run(client.upload_file(str(src), "/WhatsApp Image 2027-01-01 at 16.27.16 (4).jpeg"))

    attrs = sent["attributes"]
    names = [a.file_name for a in attrs if isinstance(a, tl_types.DocumentAttributeFilename)]
    assert names == ["WhatsApp Image 2027-01-01 at 16.27.16 (4).jpeg"]
    assert sent["caption"].splitlines()[0] == "/WhatsApp Image 2027-01-01 at 16.27.16 (4).jpeg"
