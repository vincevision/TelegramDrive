"""Command-line interface: `telegramdrive <command>`.

    telegramdrive init          create config + folders
    telegramdrive login         log in to Telegram (creates backup channel)
    telegramdrive mount         mount the virtual drive (FUSE/WinFsp/mirror)
    telegramdrive sync          one-shot or --watch sync of the mirror folder
    telegramdrive upload ...    upload a file/folder now
    telegramdrive download ...  download a file from the drive
    telegramdrive list          list files in the drive
    telegramdrive delete ...    delete a file from the drive + Telegram
    telegramdrive status        show config, index stats, mount info
    telegramdrive gui           open the desktop control panel
    telegramdrive desktop       add an app-menu shortcut
    telegramdrive autostart on  start automatically at login
"""

from __future__ import annotations

import argparse
import asyncio
import atexit
import logging
import sys
import threading
from pathlib import Path

from .config import load_config, save_config, write_example_config
from .metadata import MetadataStore
from .utils import human_size, normalize_remote

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("telegramdrive")


def _store(cfg):
    cfg.ensure_dirs()
    return MetadataStore(cfg.db_file)


class _ThreadedTelegramClient:
    """Synchronous proxy to one long-lived TelegramClient on a dedicated loop.

    Filesystem callbacks (FUSE / WinFsp) are synchronous and may come from
    multiple threads, while Telethon is async. Hosting one connected client
    on a background loop avoids reconnecting — and re-prompting for login —
    on every single file operation.
    """

    def __init__(self, cfg, store):
        self._cfg = cfg
        self._store = store
        self._loop = asyncio.new_event_loop()
        self._ready = threading.Event()
        self._error = None
        self._client = None
        self._thread = threading.Thread(target=self._run, name="telegramdrive-client", daemon=True)
        self._thread.start()
        self._ready.wait()
        if self._error:
            raise self._error
        atexit.register(self.close)

    def _run(self):
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._connect())
        self._loop.run_forever()

    async def _connect(self):
        from .telegram_client import TelegramClient

        try:
            self._client = TelegramClient(self._cfg, self._store)
            await self._client.connect()
            await self._client.ensure_backup_chat()
        except Exception as exc:  # noqa: BLE001
            self._error = exc
        finally:
            self._ready.set()

    def _call(self, method, *args, **kwargs):
        future = asyncio.run_coroutine_threadsafe(
            getattr(self._client, method)(*args, **kwargs), self._loop
        )
        return future.result()

    def upload_file(self, *args, **kwargs):
        return self._call("upload_file", *args, **kwargs)

    def download_file(self, *args, **kwargs):
        return self._call("download_file", *args, **kwargs)

    def delete_file(self, *args, **kwargs):
        return self._call("delete_file", *args, **kwargs)

    def close(self):
        try:
            if self._loop.is_running():
                if self._client:
                    asyncio.run_coroutine_threadsafe(
                        self._client.disconnect(), self._loop
                    ).result(timeout=5)
                self._loop.call_soon_threadsafe(self._loop.stop)
                self._thread.join(timeout=2)
        except Exception:  # noqa: BLE001 — best-effort cleanup at exit
            pass


def _client_factory(cfg, store):
    client = _ThreadedTelegramClient(cfg, store)
    return lambda: client


# -- commands ----------------------------------------------------------
def cmd_init(args) -> int:
    cfg_path = write_example_config(args.config)
    cfg = load_config(args.config)
    cfg.ensure_dirs()
    cfg.mirror_path.mkdir(parents=True, exist_ok=True)
    cfg.mount_path.mkdir(parents=True, exist_ok=True)
    print(f"Config:      {cfg_path}")
    print(f"Mirror dir:  {cfg.mirror_path}   <- drop files here, they auto-backup")
    print(f"Mount point: {cfg.mount_path}")
    print(f"Cache:       {cfg.cache_path}")
    print(f"Database:    {cfg.db_file}")
    print()
    print("Next steps:")
    print("  1. Get free API credentials: https://my.telegram.org/apps")
    print(f"  2. Edit {cfg_path} and set api_id, api_hash, phone")
    print("  3. Run: telegramdrive login")
    print("  4. Run: telegramdrive mount   (or: telegramdrive mount --mode mirror)")
    return 0


def cmd_login(args) -> int:
    cfg = load_config(args.config)
    if not cfg.is_configured:
        print("api_id/api_hash not set yet.")
        print("Get them free from https://my.telegram.org/apps")
        cfg.api_id = int(input("api_id: ").strip() or 0)
        cfg.api_hash = input("api_hash: ").strip()
        cfg.phone = input("phone (e.g. +254700000000): ").strip()
        save_config(cfg, args.config)
    if not cfg.phone:
        cfg.phone = input("phone (e.g. +254700000000): ").strip()
        save_config(cfg, args.config)

    store = _store(cfg)

    async def _run():
        from .telegram_client import TelegramClient

        async with TelegramClient(
            cfg, store, allow_interactive_login=not args.qr, skip_auth_check=args.qr
        ) as client:
            if args.qr and not await client.is_authorized():
                await client.login_qr()
            elif await client.is_authorized():
                print("Already logged in — reusing the saved session.")
            chat = await client.ensure_backup_chat()
            save_config(cfg, args.config)
            n = await client.rebuild_index()
            print(f"Logged in. Backup chat: {getattr(chat, 'title', chat)} (id={chat.id})")
            print(f"Index rebuilt from Telegram: {n} file(s) found.")

    asyncio.run(_run())
    return 0


def cmd_logout(args) -> int:
    """Forget this PC's Telegram login (and optionally the local index/cache)."""
    import shutil

    cfg = load_config(args.config)
    removed = []
    for path in (cfg.session_path, Path(str(cfg.session_path) + "-journal")):
        if path.exists():
            path.unlink()
            removed.append(str(path))
    if args.reset_index:
        for path in (cfg.db_file, Path(str(cfg.db_file) + "-journal")):
            if path.exists():
                path.unlink()
                removed.append(str(path))
        if cfg.cache_path.exists():
            shutil.rmtree(cfg.cache_path)
            removed.append(str(cfg.cache_path))
    if removed:
        print("Removed: " + ", ".join(removed))
    else:
        print("Already logged out.")
    print("Your files in Telegram are untouched. Run `telegramdrive login` to reconnect.")
    return 0


def cmd_mount(args) -> int:
    cfg = load_config(args.config)
    store = _store(cfg)
    from .fuse_fs import mount

    print(f"Mounting TelegramDrive ({args.mode}) at {args.mountpoint or cfg.mount_path}")
    print("Press Ctrl+C to unmount / stop.")
    try:
        mount(cfg, store, mode=args.mode, mountpoint=args.mountpoint,
              client_factory=_client_factory(cfg, store))
    except KeyboardInterrupt:
        print("\nUnmounted.")
    return 0


def cmd_sync(args) -> int:
    cfg = load_config(args.config)
    store = _store(cfg)
    from .sync_engine import SyncEngine

    engine = SyncEngine(cfg, store, watch_dir=args.mirror_dir or cfg.mirror_path)
    if args.from_telegram:
        n = asyncio.run(engine.pull_from_telegram())
        print(f"Downloaded {n} file(s) from Telegram into {engine.watch_dir}")
        return 0
    if args.watch:
        print(f"Watching {engine.watch_dir} — Ctrl+C to stop.")
        try:
            engine.run_forever()
        except KeyboardInterrupt:
            print("\nStopped.")
        return 0
    result = asyncio.run(engine.sync_once())
    print(f"Uploaded: {len(result['uploaded'])}  Skipped (unchanged): {len(result['skipped'])}")
    for p in result["uploaded"]:
        print(f"  + {p}")
    return 0


def cmd_upload(args) -> int:
    cfg = load_config(args.config)
    store = _store(cfg)
    from .telegram_client import TelegramClient

    async def _run():
        async with TelegramClient(cfg, store) as client:
            local = Path(args.local)
            if local.is_dir():
                recs = await client.upload_dir(local, args.remote or "/")
                print(f"Uploaded {len(recs)} file(s) from {local}")
            else:
                rec = await client.upload_file(local, args.remote)
                print(f"Uploaded {rec.path} ({human_size(rec.size)}) -> Telegram msg {rec.telegram_msg_id}")

    asyncio.run(_run())
    return 0


def cmd_download(args) -> int:
    cfg = load_config(args.config)
    store = _store(cfg)
    from .telegram_client import TelegramClient

    async def _run():
        async with TelegramClient(cfg, store) as client:
            dest = await client.download_file(args.remote, args.local)
            print(f"Downloaded {args.remote} -> {dest} ({human_size(dest.stat().st_size)})")

    asyncio.run(_run())
    return 0


def cmd_list(args) -> int:
    cfg = load_config(args.config)
    store = _store(cfg)
    path = normalize_remote(args.path or "/")
    entries = store.list_dir(path)
    if not entries:
        print("(empty)")
        return 0
    for rec in entries:
        kind = "DIR " if rec.is_dir else "FILE"
        print(f"{kind}  {human_size(rec.size):>10}  {rec.path}")
    return 0


def cmd_delete(args) -> int:
    cfg = load_config(args.config)
    store = _store(cfg)
    from .telegram_client import TelegramClient

    async def _run():
        async with TelegramClient(cfg, store) as client:
            ok = await client.delete_file(args.remote)
            print("Deleted." if ok else "Not found in drive index.")

    asyncio.run(_run())
    return 0


def cmd_status(args) -> int:
    cfg = load_config(args.config)
    store = _store(cfg)
    stats = store.stats()
    print(f"Version:      {__import__('telegramdrive').__version__}")
    print(f"Configured:   {'yes' if cfg.is_configured else 'NO — run `telegramdrive init`'}")
    print(f"Phone:        {cfg.phone or '(not set)'}")
    print(f"Backup chat:  {cfg.backup_chat_id or '(auto-create on login)'}")
    print(f"Mount point:  {cfg.mount_path}  (exists: {cfg.mount_path.exists()})")
    print(f"Mirror dir:   {cfg.mirror_path}  (exists: {cfg.mirror_path.exists()})")
    print(f"Files in drive: {stats['files']}  ({human_size(stats['bytes'])})")
    print(f"Database:     {cfg.db_file}")
    return 0


def cmd_doctor(args) -> int:
    """Check everything that can make login/mount fail, and print one verdict."""
    import platform
    import re
    import socket
    import time

    cfg = load_config(args.config)
    problems: list[str] = []

    def line(ok, label, detail=""):
        mark = "OK  " if ok else "FAIL"
        print(f"[{mark}] {label}" + (f" — {detail}" if detail else ""))
        if not ok:
            problems.append(label)

    print("TelegramDrive doctor\n" + "-" * 60)
    print(f"version   {__import__('telegramdrive').__version__}")
    print(f"python    {platform.python_version()} ({platform.system()} {platform.machine()})")
    print(f"config    {Path(args.config or '~/.telegramdrive/config.yaml').expanduser()}")
    print("-" * 60)

    # 1. config
    line(bool(cfg.api_id and cfg.api_hash), "api_id + api_hash set",
         "get them at https://my.telegram.org/apps" if not cfg.api_hash else "")
    phone = cfg.phone or ""
    phone_ok = bool(re.fullmatch(r"\+\d{7,15}", phone))
    line(phone_ok, "phone in international format",
         "" if phone_ok else
         (f"got {phone!r}; should look like +254712345678" if phone else "not set"))

    # 2. network to Telegram DCs
    reachable = 0
    for host in ("149.154.167.51", "149.154.167.91", "91.108.56.130"):
        try:
            with socket.create_connection((host, 443), timeout=5):
                reachable += 1
        except OSError:
            pass
    line(reachable > 0, "network to Telegram (TCP 443)",
         f"{reachable}/3 data centres reachable" if reachable else
         "cannot reach Telegram — check VPN/proxy/firewall")

    # 3. session + auth + server clock skew
    async def _check():
        from .telegram_client import TelegramClient

        client = TelegramClient(cfg, _store(cfg), allow_interactive_login=False)
        await client._open()
        try:
            authorized = await client._client.is_user_authorized()
            offset = getattr(getattr(client._client, "_sender", None), "_state", None)
            skew_s = getattr(offset, "time_offset", 0) or 0
            me = None
            if authorized:
                me = await client._client.get_me()
            sent = None
            if not authorized and phone:
                sent = await client._client.send_code_request(phone)
            chat = None
            if authorized and cfg.backup_chat_id:
                chat = await client._resolve_chat(cfg.backup_chat_id)
            return authorized, skew_s, me, sent, chat
        finally:
            await client._client.disconnect()

    try:
        authorized, skew_s, me, sent, chat = asyncio.run(_check())
    except Exception as exc:  # noqa: BLE001 - doctor must never crash
        line(False, "connect to Telegram with your api_id/api_hash", f"{type(exc).__name__}: {exc}")
        authorized = me = sent = chat = None
        skew_s = 0
    else:
        line(True, "connect to Telegram with your api_id/api_hash")
        line(abs(skew_s) < 60, "system clock matches Telegram",
             f"off by {skew_s:.0f}s — fix with `sudo timedatectl set-ntp true`"
             if abs(skew_s) >= 60 else f"off by {skew_s:.0f}s")
        line(bool(authorized), "logged in", "" if authorized else
             "not logged in yet — run `telegramdrive login --qr`")
        if me is not None:
            print(f"         logged in as {me.first_name} (@{me.username or 'no username'}) "
                  f"{me.phone or ''}")
        if authorized and cfg.backup_chat_id:
            line(chat is not None, f"backup chat {cfg.backup_chat_id} resolves",
                 "" if chat is not None else
                 "stale id — `telegramdrive login` will find or recreate the channel")
        if sent is not None:
            kind = type(sent.type).__name__.replace("SentCodeType", "")
            length = getattr(sent.type, "length", "?")
            print(f"         Telegram would deliver a {length}-digit code by {kind}")

    # 5. FUSE readiness
    fusepy_ok = True
    try:
        import fuse  # noqa: F401  # availability probe
    except Exception:
        fusepy_ok = False
    line(fusepy_ok, "fusepy installed", "use `--mode mirror` if you skip FUSE")
    import ctypes
    import ctypes.util
    try:
        ctypes.CDLL("libfuse.so.2")
        has_libfuse = True
    except OSError:
        has_libfuse = bool(ctypes.util.find_library("fuse"))
    line(has_libfuse, "libfuse.so.2 present",
         "sudo apt install libfuse2t64" if not has_libfuse else "")
    line(Path("/dev/fuse").exists(), "/dev/fuse device",
         "sudo modprobe fuse" if not Path("/dev/fuse").exists() else "")

    print("-" * 60)
    if problems:
        print(f"{len(problems)} problem(s) found:")
        for p in problems:
            print(f"  - {p}")
        print("\nLeast-friction path: `telegramdrive login --qr`  (scan with your phone),")
        print("then `telegramdrive mount --mode mirror` (works without FUSE).")
    else:
        print("Everything checks out. Try `telegramdrive mount`.")
    print(f"\nReport this output when asking for help. Checked at {time.strftime('%Y-%m-%d %H:%M:%S')}")
    return 0 if not problems else 1


def cmd_gui(args) -> int:
    try:
        import tkinter  # noqa: F401  # availability probe
    except ImportError:
        print("The desktop panel needs tkinter, which is not installed.", file=sys.stderr)
        print("Install it with:  sudo apt install python3-tk", file=sys.stderr)
        print("(or keep using the terminal: telegramdrive mount)", file=sys.stderr)
        return 1
    try:
        from .gui import run_gui

        run_gui(load_config(args.config))
    except Exception as exc:  # noqa: BLE001 - e.g. no display available
        if "display" in str(exc).lower() or "DISPLAY" in str(exc):
            print(f"Could not open a window ({exc}).", file=sys.stderr)
            print("Use the terminal instead: telegramdrive mount", file=sys.stderr)
            return 1
        raise
    return 0


def cmd_desktop(args) -> int:
    """Add (or remove) the app-menu shortcut so it runs without a terminal."""
    from . import desktop

    if args.remove:
        removed = desktop.remove_shortcut()
        print("Removed: " + ", ".join(str(p) for p in removed) if removed
              else "Nothing to remove.")
        return 0
    files = desktop.install_shortcut()
    print("Added the TelegramDrive shortcut to your applications menu:")
    for path in files:
        print(f"  {path}")
    print("Search for 'TelegramDrive' in your menu (or run: telegramdrive gui).")
    return 0


def cmd_autostart(args) -> int:
    """Open TelegramDrive automatically when you log in."""
    from . import desktop

    if args.action == "on":
        path = desktop.enable_autostart(args.mode)
        print(f"Autostart enabled ({args.mode} mode): {path}")
        print("Disable it any time with: telegramdrive autostart off")
        return 0
    if args.action == "off":
        removed = desktop.disable_autostart()
        print("Autostart disabled." if removed else "Autostart was not enabled.")
        return 0
    mode = desktop.autostart_mode()
    print(f"Autostart: {mode or 'off'}")
    print(f"Shortcut:  {desktop.shortcut_path()} "
          f"({'exists' if desktop.shortcut_path().exists() else 'missing'})")
    return 0


# -- entry point -------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="telegramdrive", description="TelegramDrive — virtual cloud drive backed by Telegram")
    p.add_argument("--config", default=None, help="path to config.yaml (default ~/.telegramdrive/config.yaml)")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="create config and folders")

    lg = sub.add_parser("login", help="log in to Telegram and create/find the backup channel")
    lg.add_argument("--qr", action="store_true",
                    help="log in by scanning a QR code with your Telegram app (no SMS code)")

    lo = sub.add_parser("logout", help="forget the local login (--reset-index also clears index/cache)")
    lo.add_argument("--reset-index", action="store_true")

    m = sub.add_parser("mount", help="mount the virtual drive")
    m.add_argument("--mode", choices=["auto", "fuse", "winfsp", "mirror"], default="auto")
    m.add_argument("--mountpoint", default=None)

    s = sub.add_parser("sync", help="sync the mirror folder with Telegram")
    s.add_argument("--watch", action="store_true", help="keep watching forever")
    s.add_argument("--from-telegram", action="store_true", help="download everything from Telegram into the mirror folder")
    s.add_argument("--mirror-dir", default=None)

    u = sub.add_parser("upload", help="upload a file or folder now")
    u.add_argument("local")
    u.add_argument("remote", nargs="?", default=None)

    d = sub.add_parser("download", help="download a file from the drive")
    d.add_argument("remote")
    d.add_argument("local", nargs="?", default=None)

    l = sub.add_parser("list", help="list files in the drive")
    l.add_argument("path", nargs="?", default="/")

    dele = sub.add_parser("delete", help="delete a file from the drive and Telegram")
    dele.add_argument("remote")

    sub.add_parser("status", help="show configuration and drive stats")
    sub.add_parser("gui", help="open the desktop control panel (no terminal needed)")
    sub.add_parser("doctor", help="diagnose login and mount problems")

    de = sub.add_parser("desktop", help="add/remove the app-menu shortcut")
    de.add_argument("--remove", action="store_true", help="remove the shortcut")

    au = sub.add_parser("autostart", help="start TelegramDrive at login")
    au.add_argument("action", nargs="?", choices=["on", "off", "status"],
                    default="status")
    au.add_argument("--mode", choices=["gui", "mount"], default="gui",
                    help="gui = open the panel at login (default), mount = mount silently")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handlers = {
        "init": cmd_init, "login": cmd_login, "logout": cmd_logout, "mount": cmd_mount,
        "sync": cmd_sync, "upload": cmd_upload, "download": cmd_download,
        "list": cmd_list, "delete": cmd_delete, "status": cmd_status,
        "gui": cmd_gui, "doctor": cmd_doctor, "desktop": cmd_desktop,
        "autostart": cmd_autostart,
    }
    try:
        return handlers[args.command](args)
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130
    except Exception as exc:  # noqa: BLE001 - user-facing CLI, no tracebacks
        from .telegram_client import TelegramDriveError

        if isinstance(exc, TelegramDriveError):
            print(f"\nError: {exc}", file=sys.stderr)
            print("Run `telegramdrive doctor` for a full diagnosis.", file=sys.stderr)
            return 1
        raise


if __name__ == "__main__":
    raise SystemExit(main())
