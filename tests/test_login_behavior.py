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
    with pytest.raises(TelegramDriveError, match="`telegramdrive login` first"):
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
