"""Telegram backend — the actual cloud storage.

Uses Telethon (MTProto) rather than the Bot API so files up to ~2 GB
(free accounts) / 4 GB (Premium) work, and you log in as *yourself* —
no bot token, no 20 MB Bot API limit.

Every uploaded file carries a tiny JSON caption:
    {"td":1,"path":"/docs/a.pdf","sha256":"...","size":123,"mtime":...}
That caption is what lets TelegramDrive rebuild the whole drive index
from Telegram alone on a new PC.
"""

from __future__ import annotations

import asyncio
import getpass
import logging
import os
import re
import tempfile
from pathlib import Path

from telethon import TelegramClient as _TelethonClient
from telethon.errors import (
    ApiIdInvalidError,
    FloodWaitError,
    PhoneCodeInvalidError,
    SessionPasswordNeededError,
)
from telethon.tl import types as tl_types

from .config import Config
from .metadata import FileRecord, MetadataStore
from .utils import (
    caption_for,
    guess_mime,
    join_parts,
    normalize_remote,
    parse_caption,
    remote_name,
    remote_parent,
    safe_filename,
    sha256_of_file,
    split_parts,
    write_part,
)

log = logging.getLogger(__name__)
PART_RE = re.compile(r"^(?P<base>.*)\.part(?P<idx>\d+)of(?P<total>\d+)$")


class TelegramDriveError(RuntimeError):
    pass


class TelegramClient:
    def __init__(self, cfg: Config, store: MetadataStore, progress=None,
                 allow_interactive_login: bool = False,
                 skip_auth_check: bool = False):
        if not cfg.is_configured:
            raise TelegramDriveError(
                "api_id/api_hash not set. Run `telegramdrive init` and fill in "
                "values from https://my.telegram.org/apps"
            )
        cfg.ensure_dirs()
        self.cfg = cfg
        self.store = store
        self.progress = progress  # callable(done, total) or None
        self.allow_interactive_login = allow_interactive_login
        # Set when the caller is about to log in itself (e.g. `login --qr`).
        self.skip_auth_check = skip_auth_check
        self._client: _TelethonClient | None = None
        self._chat = None  # resolved backup chat entity

    # -- lifecycle -----------------------------------------------------
    async def _open(self) -> None:
        """Create the Telethon client and connect, without logging in."""
        self._client = _TelethonClient(
            str(self.cfg.session_path), self.cfg.api_id, self.cfg.api_hash
        )
        await self._client.connect()

    async def connect(self) -> None:
        await self._open()
        if not self.skip_auth_check:
            await self._ensure_authorized()

    async def is_authorized(self) -> bool:
        """True if the saved session is already logged in (no prompt)."""
        if self._client is None:
            await self._open()
        assert self._client is not None
        try:
            return bool(await self._client.is_user_authorized())
        except Exception:  # noqa: BLE001 - treat any failure as "not logged in"
            return False

    async def _ensure_authorized(self) -> None:
        assert self._client is not None
        if await self._client.is_user_authorized():
            return
        if not self.allow_interactive_login:
            raise TelegramDriveError(
                "Not logged in to Telegram yet.\n"
                "Fix it in one step:  telegramdrive login --qr\n"
                "  (prints a QR code — scan it with the Telegram app on your phone)"
            )
        await self._login_interactive()

    async def _login_interactive(self) -> None:
        assert self._client is not None
        phone = self.cfg.phone or input("Telegram phone (e.g. +254700000000): ").strip()
        self.cfg.phone = phone
        for attempt in range(3):
            try:
                sent = await self._client.send_code_request(phone)
            except FloodWaitError as e:
                wait = int(getattr(e, "seconds", 30))
                raise TelegramDriveError(
                    f"Telegram throttled login codes — wait {wait} seconds "
                    f"before trying `telegramdrive login` again."
                ) from None

            code_type = type(sent.type).__name__
            length = getattr(sent.type, "length", 5)
            if isinstance(sent.type, (tl_types.auth.SentCodeTypeApp,)) or "App" in code_type:
                where = (
                    "your Telegram app — open the chat named 'Telegram' "
                    "(check Archived chats and notifications too)"
                )
            elif "Sms" in code_type or "Call" in code_type:
                where = "SMS / phone call to your phone number"
            else:
                where = "your Telegram app or SMS"
            print(f"Telegram sent a {length}-digit code to {where}.")
            if isinstance(sent.type, tl_types.auth.SentCodeTypeSms):
                print(
                    "  Not receiving SMS? Use `telegramdrive login --qr` to sign in "
                    "by scanning a QR code with your Telegram app (no SMS needed)."
                )
            code = input(f"Enter the {length}-digit code: ").strip()
            try:
                await self._client.sign_in(phone, code)
            except PhoneCodeInvalidError:
                remaining = 2 - attempt
                if remaining:
                    print(
                        f"Invalid code. Telegram sends a 5-digit code inside the "
                        f"Telegram app (not SMS). A fresh code has been sent — "
                        f"{remaining} attempt(s) left."
                    )
                    continue
                raise TelegramDriveError(
                    "Login code was rejected 3 times. Run `telegramdrive login` "
                    "again and copy the latest 5-digit code from the Telegram app."
                ) from None
            except SessionPasswordNeededError:
                pw = getpass.getpass("Two-step verification password: ")
                await self._client.sign_in(password=pw)
            break
        log.info("Logged in to Telegram as %s", phone)

    async def login_qr(self) -> None:
        """Log in by displaying a QR code to scan with an already-logged-in
        Telegram app — no SMS or login code required."""
        assert self._client is not None
        png_path = self.cfg.session_path.parent / "login-qr.png"
        for attempt in range(5):
            try:
                qr = await self._client.qr_login()
            except ApiIdInvalidError:
                raise TelegramDriveError(
                    "Telegram rejected your api_id/api_hash. Re-create the app at "
                    "https://my.telegram.org/apps and update ~/.telegramdrive/config.yaml."
                ) from None

            art = None
            png_ready = False
            try:
                import qrcode

                q = qrcode.QRCode(border=0)
                q.add_data(qr.url)
                q.make(fit=True)
                from .utils import qr_ascii, write_qr_png

                write_qr_png(q.modules, png_path)
                png_ready = True
                import shutil as _shutil

                cols = _shutil.get_terminal_size((80, 24)).columns
                needed = (len(q.modules) + 8) * 2
                if cols >= needed:
                    art = qr_ascii(q.modules)
            except ImportError:
                print("The `qrcode` package is missing. Re-run:")
                print("  bash scripts/install.sh --skip-system-deps")
            except Exception:  # noqa: BLE001 - never block login on rendering
                pass

            print()
            print("=" * 70)
            print("SCAN THIS with your phone:")
            print("  Telegram → Settings → Devices → Link Desktop Device")
            print("=" * 70)
            if art:
                print(art)
            elif png_ready:
                print("Your terminal is too narrow for a scannable QR, so scan the")
                print(f"image file instead: {png_path}")
            else:
                print("Could not render a QR code here. Install the dependency with:")
                print("  bash scripts/install.sh --skip-system-deps")
            if art and png_ready:
                print(f"Same code as an image file (fallback): {png_path}")
            print("The code expires after ~60 seconds; a fresh one appears automatically.")
            self._auto_open(png_path)
            print("Waiting for your confirmation in Telegram (Ctrl+C to cancel)...")

            try:
                user = await qr.wait()
            except asyncio.TimeoutError:
                print(f"QR code expired (attempt {attempt + 1}/5) — here is a fresh one...")
                continue
            except SessionPasswordNeededError:
                pw = getpass.getpass("Two-step verification password: ")
                await self._client.sign_in(password=pw)
                user = await self._client.get_me()
            log.info("Logged in to Telegram as %s", getattr(user, "phone", "") or "QR login")
            return
        raise TelegramDriveError(
            "QR login timed out 5 times. Make sure the phone that scans it is logged in "
            "to Telegram, then try `telegramdrive login --qr` again."
        )

    def _auto_open(self, path) -> None:
        """Best-effort: open the QR image in the desktop viewer."""
        import os
        import shutil
        import subprocess

        if os.environ.get("TELEGRAMDRIVE_NO_OPEN"):
            return
        if not Path(path).exists():
            return
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            return
        opener = shutil.which("xdg-open") or shutil.which("open")
        if not opener:
            return
        try:
            subprocess.Popen([opener, str(path)], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            print("Opened the QR image in your image viewer.")
        except Exception:  # noqa: BLE001 - purely cosmetic
            pass

    async def disconnect(self) -> None:
        if self._client:
            await self._client.disconnect()
            self._client = None

    async def __aenter__(self):
        await self.connect()
        return self

    async def __aexit__(self, *exc):
        await self.disconnect()

    # -- backup chat ---------------------------------------------------
    async def _resolve_chat(self, ref: str):
        """Turn a stored id/@username into an entity, trying the usual forms.

        Channel ids are ambiguous: configs may hold the raw id, the `-100…`
        form shown in Telegram links, or a username. Never raises — returns
        None when nothing matches.
        """
        assert self._client is not None
        from telethon.tl import types

        ref = str(ref).strip()
        candidates: list = []
        digits = ref.lstrip("-")
        if digits.isdigit():
            number = int(digits)
            if ref.startswith("-100"):
                candidates.append(types.PeerChannel(int(ref[4:])))
            if ref.startswith("-"):
                candidates.append(int(ref))
            candidates.append(types.PeerChannel(number))
            candidates.append(number)
        else:
            candidates.append(ref)

        for candidate in candidates:
            try:
                return await self._client.get_entity(candidate)
            except Exception:  # noqa: BLE001 - try the next shape
                continue
        return None

    async def ensure_backup_chat(self):
        """Resolve the backup chat, creating it if needed.

        Preference: configured id/username -> existing channel with our
        title -> create a new private channel 'TelegramDrive Backup'.
        """
        assert self._client is not None
        if self._chat is not None:
            return self._chat

        if self.cfg.backup_chat_id:
            chat = await self._resolve_chat(self.cfg.backup_chat_id)
            # A User entity (e.g. your own account) is never the backup store;
            # only chats and channels have a title.
            if chat is not None and getattr(chat, "title", None):
                self._chat = chat
                return self._chat
            log.warning(
                "Saved backup chat %r no longer exists or is not accessible — "
                "searching your chats for %r instead.",
                self.cfg.backup_chat_id, self.cfg.backup_chat_title,
            )
            self.cfg.backup_chat_id = ""

        # look for an existing channel we own with our title
        async for dialog in self._client.iter_dialogs():
            if getattr(dialog.entity, "title", None) == self.cfg.backup_chat_title:
                self._chat = dialog.entity
                self.cfg.backup_chat_id = str(self._chat.id)
                return self._chat

        # create a new private channel — this is your 'backup folder'
        self._chat = await self._create_backup_channel(self.cfg.backup_chat_title)
        self.cfg.backup_chat_id = str(self._chat.id)
        log.info("Created backup channel %s (id=%s)", self.cfg.backup_chat_title, self._chat.id)
        return self._chat

    async def _create_backup_channel(self, title: str):
        """Create a private channel over the raw API.

        Newer Telethon releases dropped the `create_channel` helper, so use
        `channels.CreateChannelRequest` directly. Falls back to the helper if
        it happens to exist.
        """
        assert self._client is not None
        about = "TelegramDrive automatic backup. Do not delete."
        result = None
        if hasattr(self._client, "create_channel"):
            result = await self._client.create_channel(
                title=title, about=about, megagroup=False
            )
        if result is None:
            from telethon.tl import functions

            result = await self._client(
                functions.channels.CreateChannelRequest(
                    title=title, about=about, megagroup=False
                )
            )

        channel = None
        for chat in getattr(result, "chats", None) or []:
            if getattr(chat, "title", None) == title:
                channel = chat
                break
        if channel is None and getattr(result, "chats", None):
            channel = result.chats[0]
        if channel is None and not hasattr(result, "id"):
            # Updates object carrying only channel_id — resolve it
            from telethon.tl import types

            for update in getattr(result, "updates", None) or []:
                channel_id = getattr(update, "channel_id", None)
                if channel_id:
                    channel = types.PeerChannel(channel_id)
                    break
        if channel is None:
            raise TelegramDriveError(
                "Telegram created the backup channel but did not return it. "
                "Open Telegram, find 'TelegramDrive Backup', and set "
                "`backup_chat_id` in ~/.telegramdrive/config.yaml."
            )
        try:
            return await self._client.get_entity(channel)
        except Exception:  # noqa: BLE001 - the raw object is still usable
            return channel

    # -- helpers -------------------------------------------------------
    async def _send_with_flood_retry(self, coro_factory):
        """Run a coroutine, honouring Telegram FloodWait by sleeping."""
        while True:
            try:
                return await coro_factory()
            except FloodWaitError as e:
                wait = int(getattr(e, "seconds", 30))
                log.warning("Telegram flood wait: sleeping %ss", wait)
                await asyncio.sleep(wait)

    def _report(self, done: int, total: int) -> None:
        if self.progress:
            self.progress(done, total)
        elif total:
            log.info("  %d%% (%d/%d bytes)", int(100 * done / total), done, total)

    # -- upload --------------------------------------------------------
    async def upload_file(self, local_path: str | Path, remote_path: str | None = None) -> FileRecord:
        """Upload a local file to the drive. Skips if hash unchanged."""
        assert self._client is not None
        chat = await self.ensure_backup_chat()
        local = Path(local_path)
        if not local.is_file():
            raise TelegramDriveError(f"Not a file: {local}")
        remote = normalize_remote(remote_path or ("/" + local.name))
        size = local.stat().st_size
        digest = sha256_of_file(local)
        mtime = local.stat().st_mtime

        existing = self.store.get(remote)
        if existing and existing.sha256 == digest and existing.telegram_msg_id:
            log.info("Unchanged, skipping %s", remote)
            return existing

        # delete previous version's message(s) so Telegram stays clean
        if existing and existing.telegram_msg_id:
            old_ids = [int(x) for x in (existing.telegram_file_id or str(existing.telegram_msg_id)).split(",") if x]
            for mid in old_ids:
                await self._delete_message(mid)

        parts = split_parts(size, self.cfg.chunk_size_mb)
        # Send Telegram an explicit filename so the message shows the real
        # name — derived from the *drive path*, not from any temp file we use
        # to split a large upload.
        from telethon.tl import types as tl_types

        display_name = safe_filename(remote.rsplit("/", 1)[-1])
        filename_attr = [tl_types.DocumentAttributeFilename(file_name=display_name)]

        msg_ids: list[int] = []
        tmpdir = Path(tempfile.mkdtemp(prefix="td-upload-"))
        try:
            for i in range(parts):
                if parts == 1:
                    part_path = local
                else:
                    part_path = write_part(local, tmpdir / f"part{i}", i, self.cfg.chunk_size_mb)
                caption = caption_for(
                    remote if parts == 1 else f"{remote}.part{i+1}of{parts}",
                    digest, size, mtime,
                )
                msg = await self._send_with_flood_retry(
                    lambda p=part_path, c=caption, f=filename_attr: self._client.send_file(
                        chat, p, caption=c, force_document=True, attributes=f,
                        progress_callback=lambda d, t: self._report(d, t),
                    )
                )
                msg_ids.append(msg.id)
                log.info("Uploaded %s (part %d/%d) -> msg %d", remote, i + 1, parts, msg.id)
        finally:
            for f in tmpdir.iterdir():
                f.unlink(missing_ok=True)
            tmpdir.rmdir()

        rec = FileRecord(
            path=remote, name=remote.rsplit("/", 1)[-1], size=size,
            mime=guess_mime(remote), sha256=digest,
            telegram_msg_id=msg_ids[0] if msg_ids else None,
            telegram_file_id=",".join(str(m) for m in msg_ids),
            is_dir=False, mtime=mtime,
        )
        self.store.ensure_dir(remote_parent(remote))
        return self.store.upsert(rec)

    async def upload_dir(self, local_dir: str | Path, remote_base: str = "/") -> list[FileRecord]:
        local_dir = Path(local_dir)
        remote_base = normalize_remote(remote_base)
        out = []
        for root, _dirs, files in os.walk(local_dir):
            for name in files:
                local = Path(root) / name
                rel = local.relative_to(local_dir).as_posix()
                remote = normalize_remote(remote_base.rstrip("/") + "/" + rel)
                out.append(await self.upload_file(local, remote))
        return out

    # -- download ------------------------------------------------------
    async def download_file(self, remote_path: str, local_path: str | Path | None = None) -> Path:
        assert self._client is not None
        rec = self.store.get(remote_path)
        if not rec or not rec.telegram_msg_id:
            raise TelegramDriveError(f"Not in drive index: {remote_path} (try `telegramdrive sync --from-telegram`)")
        local = Path(local_path) if local_path else self.cfg.cache_path / rec.path.lstrip("/")
        local.parent.mkdir(parents=True, exist_ok=True)

        msg_ids = [int(x) for x in (rec.telegram_file_id or str(rec.telegram_msg_id)).split(",") if x]
        if len(msg_ids) == 1:
            msg = await self._client.get_messages(await self.ensure_backup_chat(), ids=msg_ids[0])
            await self._client.download_media(
                msg, file=str(local),
                progress_callback=lambda d, t: self._report(d, t),
            )
        else:
            # reassemble split parts
            tmpdir = Path(tempfile.mkdtemp(prefix="td-dl-"))
            parts = []
            for i, mid in enumerate(msg_ids):
                msg = await self._client.get_messages(await self.ensure_backup_chat(), ids=mid)
                part = tmpdir / f"part{i}"
                await self._client.download_media(msg, file=str(part))
                parts.append(part)
            join_parts(parts, local)
            for p in parts:
                p.unlink(missing_ok=True)
            tmpdir.rmdir()

        # verify integrity when we have a hash
        if rec.sha256:
            got = sha256_of_file(local)
            if got != rec.sha256:
                raise TelegramDriveError(f"Hash mismatch for {remote_path}: expected {rec.sha256}, got {got}")
        return local

    # -- delete --------------------------------------------------------
    async def _delete_message(self, msg_id: int) -> None:
        assert self._client is not None
        chat = await self.ensure_backup_chat()
        try:
            await self._client.delete_messages(chat, [msg_id])
        except Exception as exc:  # noqa: BLE001
            log.warning("Could not delete Telegram message %d: %s", msg_id, exc)

    async def delete_file(self, remote_path: str) -> bool:
        rec = self.store.get(remote_path)
        if not rec:
            return False
        if rec.telegram_msg_id:
            msg_ids = [int(x) for x in (rec.telegram_file_id or str(rec.telegram_msg_id)).split(",") if x]
            for mid in msg_ids:
                await self._delete_message(mid)
        return self.store.delete(remote_path)

    # -- rebuild index from Telegram -----------------------------------
    async def rebuild_index(self) -> int:
        """Scan the backup chat and rebuild the local index from captions.
        This is the 'new PC / lost DB' recovery path; Telegram is the source
        of truth, so stale local entries are cleared first."""
        assert self._client is not None
        chat = await self.ensure_backup_chat()
        records: dict[str, tuple[int, dict]] = {}
        parts_by_base: dict[str, dict[int, tuple[int, dict]]] = {}
        async for msg in self._client.iter_messages(chat):
            meta = parse_caption(getattr(msg, "text", None) or getattr(msg, "caption", None))
            if not meta:
                continue
            path = normalize_remote(meta["path"])
            match = PART_RE.match(path)
            if match:
                parts_by_base.setdefault(match.group("base"), {})[int(match.group("idx"))] = (msg.id, meta)
            else:
                records[path] = (msg.id, meta)

        # Merge split-file part messages into their parent file record.
        for base, part_map in parts_by_base.items():
            ids = [part_map[i][0] for i in sorted(part_map)]
            if base in records:
                msg_id, meta = records[base]
                meta = dict(meta)
            else:
                first = part_map[min(part_map)]
                msg_id, meta = first[0], dict(first[1])
            meta["telegram_file_id"] = ",".join(str(m) for m in ids)
            records[base] = (msg_id, meta)

        self.store.clear()
        for path, (msg_id, meta) in records.items():
            rec = FileRecord(
                path=path, name=remote_name(path),
                size=int(meta.get("size", 0)), sha256=meta.get("sha256", ""),
                telegram_msg_id=msg_id,
                telegram_file_id=str(meta.get("telegram_file_id", msg_id)),
                mime=guess_mime(path), mtime=float(meta.get("mtime", 0)),
            )
            self.store.ensure_dir(remote_parent(path))
            self.store.upsert(rec)
        log.info("Rebuilt index: %d files from Telegram", len(records))
        return len(records)

    # -- sync helpers --------------------------------------------------
    async def pull_all(self, dest_dir: str | Path) -> list[Path]:
        """Download every file in the index into dest_dir (mirror mode)."""
        dest = Path(dest_dir)
        out = []
        for rec in self.store.all_files():
            out.append(await self.download_file(rec.path, dest / rec.path.lstrip("/")))
        return out
