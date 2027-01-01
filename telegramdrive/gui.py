"""Tiny desktop GUI (tkinter, stdlib only — works on Linux/macOS/Windows).

Shows drive status, lists files, and lets you upload / download / mount.
For the full virtual-drive experience use the CLI mount; this GUI is a
convenient control panel.
"""

from __future__ import annotations

import asyncio
import threading

from .config import Config
from .metadata import MetadataStore
from .utils import human_size


def run_gui(cfg: Config) -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    cfg.ensure_dirs()
    store = MetadataStore(cfg.db_file)

    root = tk.Tk()
    root.title("TelegramDrive")
    root.geometry("640x420")

    status = tk.StringVar(value="Ready")
    stats = store.stats()
    tk.Label(root, text=f"TelegramDrive — {stats['files']} file(s), {human_size(stats['bytes'])} stored in Telegram",
             font=("TkDefaultFont", 11, "bold")).pack(pady=8)
    tk.Label(root, textvariable=status).pack()

    tree = ttk.Treeview(root, columns=("size", "path"), show="headings")
    tree.heading("size", text="Size")
    tree.heading("path", text="Path in drive")
    tree.pack(fill="both", expand=True, padx=10, pady=8)

    def refresh():
        for item in tree.get_children():
            tree.delete(item)
        for rec in store.all_files():
            tree.insert("", "end", values=(human_size(rec.size), rec.path))
        status.set(f"{len(store.all_files())} file(s) in drive")

    def run_async(coro_fn, done_msg):
        def worker():
            try:
                asyncio.run(coro_fn())
                root.after(0, status.set, done_msg)
                root.after(0, refresh)
            except Exception as exc:  # noqa: BLE001
                root.after(0, status.set, f"Error: {exc}")
                root.after(0, lambda: messagebox.showerror("TelegramDrive", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def do_upload():
        path = filedialog.askopenfilename(title="Choose a file to upload")
        if not path:
            return
        from .telegram_client import TelegramClient

        async def _u():
            async with TelegramClient(cfg, store) as client:
                await client.upload_file(path)

        run_async(_u, f"Uploaded {path}")

    def do_download():
        sel = tree.selection()
        if not sel:
            messagebox.showinfo("TelegramDrive", "Select a file first.")
            return
        remote = tree.item(sel[0], "values")[1]
        dest = filedialog.asksaveasfilename(title="Save as", initialfile=remote.rsplit("/", 1)[-1])
        if not dest:
            return
        from .telegram_client import TelegramClient

        async def _d():
            async with TelegramClient(cfg, store) as client:
                await client.download_file(remote, dest)

        run_async(_d, f"Downloaded {remote}")

    def do_mount():
        messagebox.showinfo(
            "TelegramDrive",
            "Mounting opens a terminal. For a permanent virtual drive, "
            "run `telegramdrive mount` (FUSE/WinFsp) or "
            "`telegramdrive mount --mode mirror` from a terminal, "
            "or install the autostart unit from docs/.",
        )

    btns = tk.Frame(root)
    btns.pack(pady=6)
    tk.Button(btns, text="Upload file…", command=do_upload).pack(side="left", padx=4)
    tk.Button(btns, text="Download selected…", command=do_download).pack(side="left", padx=4)
    tk.Button(btns, text="Refresh", command=refresh).pack(side="left", padx=4)
    tk.Button(btns, text="How to mount?", command=do_mount).pack(side="left", padx=4)

    refresh()
    root.mainloop()
