"""Login UX: no stdin prompt outside `login`, friendly invalid-code retries."""
import asyncio

import pytest

from telegramdrive.config import Config
from telegramdrive.metadata import MetadataStore
from telegramdrive.telegram_client import TelegramClient, TelegramDriveError
from telethon.errors import PhoneCodeInvalidError


from telethon.tl import types as tl_types


class FakeTelethon:
    def __init__(self, authorized=False, bad_codes=0, code_type=None):
        self.authorized = authorized
        self.bad_codes = bad_codes
        self.code_type = code_type or tl_types.auth.SentCodeTypeApp(length=5)
        self.sent_codes = 0
        self.signed_in = False

    async def connect(self):
        return None

    async def disconnect(self):
        return None

    async def is_user_authorized(self):
        return self.authorized

    async def send_code_request(self, phone):
        self.sent_codes += 1
        return tl_types.auth.SentCode(
            phone_code_hash="hash", type=self.code_type, timeout=60
        )

    async def sign_in(self, *args, **kwargs):
        if self.bad_codes > 0:
            self.bad_codes -= 1
            raise PhoneCodeInvalidError("invalid")
        self.signed_in = True


def _client(tmp_path, fake, allow_login=False):
    cfg = Config(
        api_id=1, api_hash="hash", phone="+254700000000",
        cache_dir=str(tmp_path / "cache"), db_path=str(tmp_path / "db.sqlite"),
        session_file=str(tmp_path / "session"),
    )
    client = TelegramClient(cfg, MetadataStore(cfg.db_file),
                            allow_interactive_login=allow_login)
    client._client = fake
    return client


def test_connect_without_login_raises_clear_error(tmp_path):
    client = _client(tmp_path, FakeTelethon(authorized=False))
    with pytest.raises(TelegramDriveError, match="login --qr"):
        asyncio.run(client._ensure_authorized())


def test_invalid_code_retries_then_succeeds(tmp_path, monkeypatch):
    fake = FakeTelethon(authorized=False, bad_codes=1)
    client = _client(tmp_path, fake, allow_login=True)
    codes = iter(["1111", "22222"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(codes))
    asyncio.run(client._login_interactive())
    assert fake.sent_codes == 2
    assert fake.signed_in is True


def test_three_bad_codes_gives_friendly_error(tmp_path, monkeypatch):
    fake = FakeTelethon(authorized=False, bad_codes=3)
    client = _client(tmp_path, fake, allow_login=True)
    monkeypatch.setattr("builtins.input", lambda _prompt="": "1111")
    with pytest.raises(TelegramDriveError, match="Login code was rejected 3 times"):
        asyncio.run(client._login_interactive())


def test_login_tells_user_where_code_was_sent(tmp_path, monkeypatch, capsys):
    fake = FakeTelethon(code_type=tl_types.auth.SentCodeTypeSms(length=5))
    client = _client(tmp_path, fake, allow_login=True)
    monkeypatch.setattr("builtins.input", lambda _prompt="": "12345")
    asyncio.run(client._login_interactive())
    out = capsys.readouterr().out
    assert "SMS" in out
    assert "5-digit code" in out


class FakeQR:
    def __init__(self, url="tg://login?token=abc"):
        self.url = url
        self.waited = False

    async def wait(self):
        self.waited = True
        return type("U", (), {"phone": "254700000000"})()


class FakeQRTelethon(FakeTelethon):
    def __init__(self, fail_times=0):
        super().__init__(authorized=False)
        self.fail_times = fail_times
        self.qr_calls = 0

    async def qr_login(self, ignored_ids=None):
        self.qr_calls += 1
        if self.qr_calls <= self.fail_times:
            return type("QR", (), {"url": "tg://login?token=x", "wait": self._expire})()
        return FakeQR()

    async def _expire(self):
        raise asyncio.TimeoutError


def test_qr_login_prints_scannable_code(tmp_path, capsys):
    fake = FakeQRTelethon()
    client = _client(tmp_path, fake, allow_login=False)
    asyncio.run(client.login_qr())
    out = capsys.readouterr().out
    assert "Link Desktop Device" in out
    assert "login-qr.png" in out
    assert fake.qr_calls == 1


def test_qr_login_regenerates_after_expiry(tmp_path):
    fake = FakeQRTelethon(fail_times=1)
    client = _client(tmp_path, fake, allow_login=False)
    asyncio.run(client.login_qr())
    assert fake.qr_calls == 2


def test_logout_removes_session_and_optionally_index(tmp_path):
    from telegramdrive.cli import cmd_logout

    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(
        "api_id: 1\napi_hash: hash\nphone: '+254700000000'\n"
        f"session_file: {tmp_path / 'session'}\n"
        f"db_path: {tmp_path / 'db.sqlite'}\n"
        f"cache_dir: {tmp_path / 'cache'}\n"
    )
    (tmp_path / "session").write_text("x")
    (tmp_path / "db.sqlite").write_text("x")
    (tmp_path / "cache").mkdir()

    args = type("A", (), {"config": str(cfg_file), "reset_index": False})()
    assert cmd_logout(args) == 0
    assert not (tmp_path / "session").exists()
    assert (tmp_path / "db.sqlite").exists()

    args.reset_index = True
    assert cmd_logout(args) == 0
    assert not (tmp_path / "db.sqlite").exists()
    assert not (tmp_path / "cache").exists()


def test_doctor_reports_problems_without_crashing(tmp_path, monkeypatch, capsys):
    from telegramdrive.cli import cmd_doctor

    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("api_id: 0\napi_hash: ''\nphone: '0712'\n"
                        f"session_file: {tmp_path / 's'}\ndb_path: {tmp_path / 'db'}\n"
                        f"cache_dir: {tmp_path / 'c'}\n")
    import socket as _socket

    monkeypatch.setattr(_socket, "create_connection",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("blocked")))

    class Boom(TelegramClient):
        async def _open(self):
            raise OSError("no route")

    monkeypatch.setattr("telegramdrive.telegram_client.TelegramClient", Boom)
    args = type("A", (), {"config": str(cfg_file)})()
    assert cmd_doctor(args) == 1
    out = capsys.readouterr().out
    assert "[FAIL] api_id + api_hash set" in out
    assert "[FAIL] phone in international format" in out
    assert "problem(s) found" in out


def test_connect_with_skip_auth_check_does_not_raise(tmp_path):
    fake = FakeTelethon(authorized=False)
    client = _client(tmp_path, fake)
    client.skip_auth_check = True

    async def fake_open():
        client._client = fake

    client._open = fake_open
    asyncio.run(client.connect())  # must not raise for `login --qr`
    assert client._client is fake


def test_login_qr_path_does_not_require_existing_login(tmp_path, monkeypatch, capsys):
    from telegramdrive import cli

    calls = {}

    class FakeClient:
        def __init__(self, cfg, store, allow_interactive_login=False, skip_auth_check=False):
            calls["skip_auth_check"] = skip_auth_check
            calls["allow_interactive_login"] = allow_interactive_login

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def is_authorized(self):
            return False

        async def login_qr(self):
            calls["qr"] = True

        async def ensure_backup_chat(self):
            return type("C", (), {"title": "TelegramDrive Backup", "id": 1})()

        async def rebuild_index(self):
            return 0

    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("api_id: 1\napi_hash: hash\nphone: '+254700000000'\n"
                        f"session_file: {tmp_path / 's'}\ndb_path: {tmp_path / 'db'}\n"
                        f"cache_dir: {tmp_path / 'c'}\n")
    monkeypatch.setattr("telegramdrive.telegram_client.TelegramClient", FakeClient)
    args = type("A", (), {"config": str(cfg_file), "qr": True})()
    assert cli.cmd_login(args) == 0
    assert calls["qr"] is True
    assert calls["skip_auth_check"] is True
    assert "Backup chat" in capsys.readouterr().out


def test_write_qr_png_is_a_valid_png(tmp_path):
    import struct
    import zlib

    import qrcode

    from telegramdrive.utils import write_qr_png

    q = qrcode.QRCode(border=0)
    q.add_data("tg://login?token=abc")
    q.make(fit=True)
    path = write_qr_png(q.modules, tmp_path / "qr.png", scale=4, border=4)
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", data[16:24])
    assert width == height == (len(q.modules) + 8) * 4
    start = data.index(b"IDAT") + 4
    length = struct.unpack(">I", data[start - 8:start - 4])[0]
    assert len(zlib.decompress(data[start:start + length])) == height * (1 + width)


def test_qr_falls_back_to_png_when_terminal_is_narrow(tmp_path, monkeypatch, capsys):
    fake = FakeQRTelethon()
    client = _client(tmp_path, fake, allow_login=False)
    monkeypatch.setattr("shutil.get_terminal_size",
                        lambda *a: type("T", (), {"columns": 60, "lines": 24})())
    asyncio.run(client.login_qr())
    out = capsys.readouterr().out
    assert "too narrow for a scannable QR" in out
    assert "login-qr.png" in out
    assert "█" not in out


def test_terminal_qr_lines_are_uniform_width():
    """A QR that wraps is unscannable; every line must be the same width."""
    import qrcode

    from telegramdrive.utils import qr_ascii

    q = qrcode.QRCode(border=0)
    q.add_data("tg://login?token=Zm9vYmFyYmF6cXV4MTIzNDU2Nzg5")
    q.make(fit=True)
    lines = qr_ascii(q.modules).splitlines()
    widths = {len(l) for l in lines}
    assert widths == {(len(q.modules) + 8) * 2}
    assert len(lines) == len(q.modules) + 8


class FakeChannelClient(FakeTelethon):
    """Mimics Telethon 1.46: no high-level create_channel helper."""

    def __init__(self, updates_chats=True):
        super().__init__(authorized=True)
        self.updates_chats = updates_chats
        self.requests = []

    async def __call__(self, request):
        self.requests.append(request)
        from telethon.tl import types

        channel = types.Channel(
            id=777, title="TelegramDrive Backup", photo=None,
            date=None, creator=True, left=False, broadcast=True,
            megagroup=False, access_hash=1,
        )
        if self.updates_chats:
            return types.Updates(chats=[channel], users=[], updates=[], date=0, seq=0)
        return types.Updates(chats=[], users=[], updates=[], date=0, seq=0)

    async def get_entity(self, entity):
        return entity


def test_creates_backup_channel_via_raw_api(tmp_path):
    fake = FakeChannelClient()
    client = _client(tmp_path, fake)
    chat = asyncio.run(client._create_backup_channel("TelegramDrive Backup"))
    assert chat.id == 777
    assert type(fake.requests[0]).__name__ == "CreateChannelRequest"
    assert fake.requests[0].title == "TelegramDrive Backup"
    assert fake.requests[0].megagroup is False


def test_channel_creation_error_is_actionable(tmp_path):
    fake = FakeChannelClient(updates_chats=False)
    client = _client(tmp_path, fake)
    with pytest.raises(TelegramDriveError, match="backup_chat_id"):
        asyncio.run(client._create_backup_channel("TelegramDrive Backup"))


def test_ensure_backup_chat_creates_and_saves_id(tmp_path):
    fake = FakeChannelClient()
    fake.dialogs = []

    def iter_dialogs():
        async def gen():
            for d in fake.dialogs:
                yield d
        return gen()

    fake.iter_dialogs = iter_dialogs
    client = _client(tmp_path, fake)
    chat = asyncio.run(client.ensure_backup_chat())
    assert chat.id == 777
    assert client.cfg.backup_chat_id == "777"


def test_stale_backup_chat_id_self_heals(tmp_path):
    """A saved id that no longer resolves must not be fatal."""
    from telethon.tl import types

    fake = FakeChannelClient()

    channel = types.Channel(id=999, title="TelegramDrive Backup", photo=None,
                            date=None, creator=True, left=False, broadcast=True,
                            megagroup=False, access_hash=1)

    async def get_entity(entity):
        if isinstance(entity, types.PeerChannel) and entity.channel_id == 999:
            return channel
        raise ValueError("Cannot find any entity corresponding to %r" % (entity,))

    fake.get_entity = get_entity

    def iter_dialogs():
        async def gen():
            yield type("D", (), {"entity": channel})()
        return gen()

    fake.iter_dialogs = iter_dialogs

    client = _client(tmp_path, fake)
    client.cfg.backup_chat_id = "5937527829"  # bogus, as seen in the wild
    chat = asyncio.run(client.ensure_backup_chat())
    assert chat.id == 999
    assert client.cfg.backup_chat_id == "999"


def test_resolve_chat_tries_peer_channel_forms(tmp_path):
    from telethon.tl import types

    fake = FakeTelethon(authorized=True)
    seen = []

    async def get_entity(entity):
        seen.append(entity)
        if isinstance(entity, types.PeerChannel) and entity.channel_id == 123:
            return "channel-123"
        raise ValueError("nope")

    fake.get_entity = get_entity
    client = _client(tmp_path, fake)
    assert asyncio.run(client._resolve_chat("-100123")) == "channel-123"
    assert types.PeerChannel(123) in seen
    assert asyncio.run(client._resolve_chat("no-such-chat")) is None


def test_resolved_user_entity_is_not_used_as_backup_chat(tmp_path):
    """A bare id can resolve to your own account — that must be rejected."""
    from telethon.tl import types

    fake = FakeChannelClient()
    me = types.User(id=5937527829, first_name="Vincent", access_hash=1)

    async def get_entity(entity):
        if isinstance(entity, types.PeerChannel):
            raise ValueError("no such channel")
        if isinstance(entity, int):
            return me  # resolves to the user's own account
        raise ValueError("nope")

    fake.get_entity = get_entity

    def iter_dialogs():
        async def gen():
            return
            yield  # pragma: no cover
        return gen()

    fake.iter_dialogs = iter_dialogs
    client = _client(tmp_path, fake)
    client.cfg.backup_chat_id = "5937527829"
    chat = asyncio.run(client.ensure_backup_chat())
    # It skipped the user entity and created a real channel instead.
    assert getattr(chat, "title", None) == "TelegramDrive Backup"
    assert chat.id == 777
    assert client.cfg.backup_chat_id == "777"
