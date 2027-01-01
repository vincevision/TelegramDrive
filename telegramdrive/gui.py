"""Desktop control panel (tkinter, stdlib only).

One window that does everything without a terminal: set up your API
credentials, sign in by scanning a QR code, mount/unmount the drive, open
it in your file manager, and start it automatically at login.

The window is a thin shell over the same code the CLI uses; all the logic
worth testing lives in `desktop.py` and `telegram_client.py`.
"""

from __future__ import annotations

import asyncio
import queue
import subprocess
import tempfile
import threading
from pathlib import Path

from . import desktop
from .config import Config, save_config
from .metadata import MetadataStore
from .utils import human_size, write_qr_png

TITLE = "TelegramDrive"


def run_gui(cfg: Config) -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog, ttk

    cfg.ensure_dirs()
    store = MetadataStore(cfg.db_file)

    root = tk.Tk()
    root.title(TITLE)
    root.minsize(680, 520)
    root.geometry("760x600")
    try:
        root.iconphoto(True, tk.PhotoImage(data=ICON_PNG_B64))
    except Exception:  # noqa: BLE001 - icon is cosmetic
        pass

    status = tk.StringVar(value="Starting…")
    subtitle = tk.StringVar(value="")
    stats = store.stats()
    subtitle.set(f"{stats['files']} file(s) · {human_size(stats['bytes'])} backed up")

    header = tk.Frame(root)
    header.pack(fill="x", padx=14, pady=(12, 4))
    tk.Label(header, text=TITLE, font=("TkDefaultFont", 16, "bold")).pack(anchor="w")
    tk.Label(header, textvariable=subtitle, fg="#555").pack(anchor="w")
    tk.Label(header, textvariable=status, fg="#0a7", font=("TkDefaultFont", 10, "bold")
             ).pack(anchor="w", pady=(6, 0))

    # -- QR area (hidden until sign-in) ---------------------------------
    qr_frame = tk.Frame(root, bd=1, relief="groove")
    qr_label = tk.Label(qr_frame)
    qr_label.pack(padx=10, pady=6)
    qr_hint = tk.Label(qr_frame, justify="center", fg="#444",
                       text="Scan with your phone:\nTelegram → Settings → Devices → "
                            "Link Desktop Device")
    qr_hint.pack(pady=(0, 8))

    # -- buttons --------------------------------------------------------
    row1 = tk.Frame(root)
    row1.pack(fill="x", padx=14, pady=8)
    row2 = tk.Frame(root)
    row2.pack(fill="x", padx=14)

    btn_mount = tk.Button(row1, text="Mount drive", width=16, height=2,
                          font=("TkDefaultFont", 10, "bold"))
    btn_mount.pack(side="left", padx=(0, 6))
    btn_open = tk.Button(row1, text="Open drive folder", width=18,
                         command=lambda: desktop.open_path(cfg.mount_path))
    btn_open.pack(side="left", padx=6)
    btn_signin = tk.Button(row1, text="Sign in…", width=12)
    btn_signin.pack(side="left", padx=6)
    btn_setup = tk.Button(row1, text="Settings…", width=12)
    btn_setup.pack(side="left", padx=6)
    btn_quit = tk.Button(row1, text="Quit", width=8,
                         command=lambda: _quit())
    btn_quit.pack(side="right")

    btn_upload = tk.Button(row2, text="Upload file…")
    btn_upload.pack(side="left", padx=(0, 6))
    btn_download = tk.Button(row2, text="Download selected…")
    btn_download.pack(side="left", padx=6)
    btn_refresh = tk.Button(row2, text="Refresh")
    btn_refresh.pack(side="left", padx=6)
    autostart_var = tk.BooleanVar(value=desktop.autostart_path().exists())
    chk_auto = tk.Checkbutton(row2, text="Start at login", variable=autostart_var)
    chk_auto.pack(side="left", padx=10)

    # -- file list ------------------------------------------------------
    tree = ttk.Treeview(root, columns=("size", "path"), show="headings", height=8)
    tree.heading("size", text="Size")
    tree.heading("path", text="File")
    tree.column("size", width=90, anchor="e", stretch=False)
    tree.pack(fill="both", expand=True, padx=14, pady=(8, 4))

    # -- log ------------------------------------------------------------
    log_box = tk.Text(root, height=8, state="disabled", bg="#111", fg="#ddd",
                      font=("TkFixedFont", 9))
    log_box.pack(fill="both", expand=False, padx=14, pady=(0, 12))

    log_queue: "queue.Queue[str]" = queue.Queue()
    mount_proc: dict[str, subprocess.Popen | None] = {"proc": None}

    # -- helpers --------------------------------------------------------
    def log(message: str) -> None:
        log_queue.put(message.rstrip())

    def drain_log() -> None:
        wrote = False
        while True:
            try:
                line = log_queue.get_nowait()
            except queue.Empty:
                break
            log_box.configure(state="normal")
            log_box.insert("end", line + "\n")
            log_box.see("end")
            log_box.configure(state="disabled")
            wrote = True
        if wrote:
            log_box.configure(state="normal")
            log_box.insert("end", "")
            log_box.configure(state="disabled")

    def refresh_files() -> None:
        for item in tree.get_children():
            tree.delete(item)
        files = store.all_files()
        for rec in files:
            tree.insert("", "end", values=(human_size(rec.size), rec.path))
        total = store.stats()
        subtitle.set(f"{total['files']} file(s) · {human_size(total['bytes'])} backed up")

    def set_mounted(mounted: bool) -> None:
        btn_mount.configure(
            text="Unmount" if mounted else "Mount drive",
            bg="#f8d7da" if mounted else root.cget("bg"),
        )
        status.set(f"Drive mounted at {cfg.mount_path}" if mounted
                   else "Not mounted")

    def ask_password() -> str | None:
        """Prompt on the main thread from a worker thread."""
        answer: dict[str, str | None] = {"value": None}
        done = threading.Event()

        def prompt() -> None:
            answer["value"] = simpledialog.askstring(
                "Two-step verification", "Telegram password:", show="*", parent=root
            )
            done.set()

        root.after(0, prompt)
        done.wait()
        return answer["value"]

    def show_qr(png: Path) -> None:
        def apply() -> None:
            try:
                image = tk.PhotoImage(file=str(png))
            except Exception:  # noqa: BLE001
                return
            qr_label.configure(image=image)
            qr_label.image = image  # keep a reference
            qr_frame.pack(fill="x", padx=14, pady=8, before=row1)
        root.after(0, apply)

    def hide_qr() -> None:
        root.after(0, qr_frame.pack_forget)

    # -- sign-in --------------------------------------------------------
    def do_signin() -> None:
        if not cfg.is_configured:
            messagebox.showinfo(
                TITLE,
                "First add your Telegram API credentials.\n\n"
                "Get them free at https://my.telegram.org/apps → API development "
                "tools → create an app, then click Settings… here.",
                parent=root,
            )
            do_settings()
            return
        btn_signin.configure(state="disabled")
        status.set("Waiting for you to scan the QR code…")

        async def flow() -> None:
            from telethon.errors import SessionPasswordNeededError

            from .telegram_client import TelegramClient

            client = TelegramClient(cfg, store, skip_auth_check=True)
            await client._open()
            try:
                if await client._client.is_user_authorized():
                    log("Already signed in.")
                else:
                    import qrcode

                    for _ in range(6):
                        qr = await client._client.qr_login()
                        q = qrcode.QRCode(border=0)
                        q.add_data(qr.url)
                        q.make(fit=True)
                        png = Path(tempfile.mkdtemp(prefix="td-qr-")) / "qr.png"
                        write_qr_png(q.modules, png, scale=6, border=4)
                        show_qr(png)
                        try:
                            user = await qr.wait()
                        except asyncio.TimeoutError:
                            log("QR expired, showing a new one…")
                            continue
                        except SessionPasswordNeededError:
                            password = ask_password()
                            if not password:
                                raise RuntimeError("Two-step password not entered")
                            await client._client.sign_in(password=password)
                            user = await client._client.get_me()
                        log(f"Signed in as {getattr(user, 'first_name', 'you')}.")
                        break
                chat = await client.ensure_backup_chat()
                save_config(cfg, None)
                log(f"Backup chat ready: {getattr(chat, 'title', chat)}")
            finally:
                hide_qr()
                await client._client.disconnect()

        def worker() -> None:
            try:
                asyncio.run(flow())
                root.after(0, lambda: status.set("Signed in"))
                root.after(0, lambda: btn_signin.configure(text="Sign in again",
                                                           state="normal"))
            except Exception as exc:  # noqa: BLE001
                message = str(exc)
                log(f"Sign-in failed: {message}")
                root.after(0, lambda: status.set("Sign-in failed"))
                root.after(0, lambda: btn_signin.configure(state="normal"))
                root.after(0, lambda m=message: messagebox.showerror(TITLE, m, parent=root))

        threading.Thread(target=worker, daemon=True).start()

    # -- mount / unmount ------------------------------------------------
    def do_mount() -> None:
        if desktop.is_mounted(cfg.mount_path):
            ok, message = desktop.unmount(cfg.mount_path)
            log(message)
            if not ok:
                messagebox.showerror(TITLE, f"Could not unmount: {message}", parent=root)
            set_mounted(desktop.is_mounted(cfg.mount_path))
            return

        if not cfg.is_configured:
            messagebox.showinfo(TITLE, "Add your API credentials first (Settings…).",
                                parent=root)
            return
        cfg.mount_path.mkdir(parents=True, exist_ok=True)
        log(f"Mounting {cfg.mount_path} …")
        proc = subprocess.Popen(
            [desktop.cli_path(), "mount"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
        )
        mount_proc["proc"] = proc

        def reader() -> None:
            stream = proc.stdout
            if stream is None:
                return
            for line in stream:
                log(line.rstrip())
            root.after(0, lambda: set_mounted(desktop.is_mounted(cfg.mount_path)))

        threading.Thread(target=reader, daemon=True).start()
        root.after(2500, lambda: set_mounted(desktop.is_mounted(cfg.mount_path)))

    # -- settings -------------------------------------------------------
    def do_settings() -> None:
        win = tk.Toplevel(root)
        win.title("TelegramDrive settings")
        win.transient(root)
        win.grab_set()
        tk.Label(
            win, justify="left", wraplength=440,
            text=("Get your own api_id and api_hash (free):\n"
                  "1. Open https://my.telegram.org/apps\n"
                  "2. Log in with your phone number\n"
                  "3. 'API development tools' → create an app\n"
                  "4. Copy the api_id and api_hash here"),
        ).grid(row=0, column=0, columnspan=2, padx=14, pady=10, sticky="w")

        entries = {}
        for row, (label, key, current) in enumerate(
            [("api_id", "api_id", str(cfg.api_id or "")),
             ("api_hash", "api_hash", cfg.api_hash or ""),
             ("phone (e.g. +254712345678)", "phone", cfg.phone or "")], start=1
        ):
            tk.Label(win, text=label).grid(row=row, column=0, padx=14, pady=4, sticky="e")
            entry = tk.Entry(win, width=42)
            entry.insert(0, current)
            entry.grid(row=row, column=1, padx=10, pady=4, sticky="w")
            entries[key] = entry

        def save() -> None:
            raw_id = entries["api_id"].get().strip()
            try:
                cfg.api_id = int(raw_id) if raw_id else 0
            except ValueError:
                messagebox.showerror(TITLE, "api_id must be a number", parent=win)
                return
            cfg.api_hash = entries["api_hash"].get().strip()
            cfg.phone = entries["phone"].get().strip()
            if not (cfg.api_id and cfg.api_hash):
                messagebox.showerror(
                    TITLE,
                    "Both api_id and api_hash are required.\n\n"
                    "Create them at https://my.telegram.org/apps",
                    parent=win,
                )
                return
            save_config(cfg, None)
            win.destroy()
            status.set("Settings saved — now click 'Sign in…'")
            log("Settings saved. Now click 'Sign in…' and scan the QR code.")

        tk.Button(win, text="Save", width=12, command=save).grid(
            row=4, column=1, padx=10, pady=12, sticky="e")

    # -- upload / download ---------------------------------------------
    def do_upload() -> None:
        path = filedialog.askopenfilename(parent=root, title="Choose a file to upload")
        if not path:
            return
        status.set(f"Uploading {Path(path).name}…")

        async def job() -> None:
            from .telegram_client import TelegramClient

            async with TelegramClient(cfg, store) as client:
                await client.upload_file(path)

        def worker() -> None:
            try:
                asyncio.run(job())
                log(f"Uploaded {path}")
                root.after(0, refresh_files)
                root.after(0, lambda: status.set("Upload complete"))
            except Exception as exc:  # noqa: BLE001
                log(f"Upload failed: {exc}")
                root.after(0, lambda: status.set("Upload failed"))

        threading.Thread(target=worker, daemon=True).start()

    def do_download() -> None:
        selection = tree.selection()
        if not selection:
            messagebox.showinfo(TITLE, "Select a file in the list first.", parent=root)
            return
        remote = tree.item(selection[0], "values")[1]
        dest = filedialog.asksaveasfilename(
            parent=root, title="Save as", initialfile=remote.rsplit("/", 1)[-1]
        )
        if not dest:
            return

        async def job() -> None:
            from .telegram_client import TelegramClient

            async with TelegramClient(cfg, store) as client:
                await client.download_file(remote, dest)

        def worker() -> None:
            try:
                asyncio.run(job())
                log(f"Saved {remote} → {dest}")
                root.after(0, lambda: status.set("Download complete"))
            except Exception as exc:  # noqa: BLE001
                log(f"Download failed: {exc}")
                root.after(0, lambda: status.set("Download failed"))

        threading.Thread(target=worker, daemon=True).start()

    def toggle_autostart() -> None:
        if autostart_var.get():
            path = desktop.enable_autostart("gui")
            log(f"Will open TelegramDrive at login ({path})")
        else:
            desktop.disable_autostart()
            log("Autostart disabled.")

    # -- wiring ---------------------------------------------------------
    btn_mount.configure(command=do_mount)
    btn_signin.configure(command=do_signin)
    btn_setup.configure(command=do_settings)
    btn_upload.configure(command=do_upload)
    btn_download.configure(command=do_download)
    btn_refresh.configure(command=refresh_files)
    chk_auto.configure(command=toggle_autostart)

    def _quit() -> None:
        proc = mount_proc["proc"]
        if proc and proc.poll() is None:
            desktop.unmount(cfg.mount_path)
        root.destroy()

    def poll() -> None:
        drain_log()
        root.after(300, poll)

    refresh_files()
    set_mounted(desktop.is_mounted(cfg.mount_path))
    if not cfg.is_configured:
        log("Welcome! Paste your api_id/api_hash to get started.")
        status.set("First run — let's set up your Telegram account")
        # Open the setup dialog automatically: the icon was just installed and
        # people should not have to hunt for it.
        root.after(400, do_settings)
    else:
        log(f"Config: {cfg.config_path if hasattr(cfg, 'config_path') else '~/.telegramdrive/config.yaml'}")
        status.set("Ready — click Mount drive, or Sign in… if this is a new machine")
    root.protocol("WM_DELETE_WINDOW", _quit)
    poll()
    root.mainloop()


# 1x1 transparent PNG; a real icon ships for the app-menu entry.
ICON_PNG_B64 = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4"
               "2mP8z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg==")
