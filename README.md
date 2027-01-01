# TelegramDrive ☁️

**A cloud drive on your PC, backed by Telegram.**

TelegramDrive mounts a virtual drive on your computer — Linux, macOS, or
Windows. Anything you save, copy, or drop into that drive is **automatically
backed up to your Telegram account**, in a private backup channel you can
open in the Telegram app on any device. No subscription, no third-party
cloud, no storage limits beyond Telegram's own.

```
  You drop a file into the drive on your PC
                │
                ▼
   ┌─────────────────────────┐
   │  ~/TelegramDrive        │  ← virtual drive (FUSE / WinFsp)
   │  (or mirror folder)     │
   └───────────┬─────────────┘
               │  auto-upload on save
               ▼
   ┌─────────────────────────┐
   │  Telegram               │
   │  📁 TelegramDrive Backup│  ← private channel in your Telegram app
   └─────────────────────────┘
```

---

## ✨ Features

- 🖥️ **Virtual drive on your PC** — appears as a normal folder (Linux/macOS)
  or drive letter (Windows). Browse, edit, and save files in it like any
  other folder.
- 🔄 **Automatic backup** — files you add/edit/delete in the drive sync to
  Telegram within seconds. No manual upload button needed.
- 📱 **Backup folder in Telegram** — everything lives in a private
  *"TelegramDrive Backup"* channel, visible in the Telegram app on your
  phone, tablet, or desktop.
- 🌍 **All operating systems** — Linux, macOS, and Windows. Plus a
  driver-free **mirror mode** that works everywhere with zero setup.
- 📦 **Big files** — up to ~2 GB per file (4 GB with Telegram Premium);
  larger files are split automatically and reassembled on download.
- 🔍 **Instant listing** — a local SQLite index means `ls` is fast and
  works offline; it rebuilds itself from Telegram if lost.
- 🔐 **Your account, your data** — you log in as *yourself* (Telethon /
  MTProto), not a bot. Files are stored in your own private channel.
- 🖱️ **Optional GUI** — a small desktop control panel (`telegramdrive gui`).
- ⚙️ **Runs in the background** — systemd (Linux), launchd (macOS), or
  Task Scheduler (Windows) units included.

---

## 🚀 Quick start (5 minutes)

### 1. Get free Telegram API credentials

1. Go to <https://my.telegram.org/apps> and log in with your phone number.
2. Create an app (any name/platform) — note the **`api_id`** and **`api_hash`**.

### 2. Clone & install

```bash
git clone https://github.com/vincevision/TelegramDrive.git
cd TelegramDrive
```

| OS | Install command |
|---|---|
| **Linux** | `bash scripts/install.sh` |
| **macOS** | `bash scripts/install_macos.sh` |
| **Windows** | `powershell -ExecutionPolicy Bypass -File scripts\install.ps1` |

> Manual install (any OS): `pip install -e .` — add `"fusepy>=3.0.1"` on
> Linux/macOS for the virtual mount, or `winfspy` on Windows.

### Or skip the terminal entirely

The Linux installer adds a **TelegramDrive** icon to your applications menu.
Open it, click **Settings…** to paste `api_id`/`api_hash`/phone, **Sign in…**
and scan the QR with your phone, then **Mount drive**. See
[docs/DESKTOP.md](docs/DESKTOP.md) for details (including "Start at login").

### 3. Configure & log in

```bash
telegramdrive init
# Edit ~/.telegramdrive/config.yaml and set api_id, api_hash, phone
telegramdrive login                         # or: telegramdrive login --qr (scan a QR code)
```

On first login TelegramDrive creates a private channel called
**"TelegramDrive Backup"** in your Telegram account — that's your cloud
storage. Open the Telegram app and you'll see it.

### 4. Mount your drive 🎉

```bash
telegramdrive mount            # virtual drive at ~/TelegramDrive
```

Open `~/TelegramDrive` in your file manager, drop in a file — and watch it
appear in your Telegram backup channel seconds later.

> **Windows drive letter:** install [WinFsp](https://winfsp.dev/releases/)
> first, then run `telegramdrive mount --mode winfsp --mountpoint T:` to get
> a `T:` drive in Explorer.

> **No FUSE/WinFsp?** Use mirror mode instead — same auto-backup, plain folder:
> ```bash
> telegramdrive mount --mode mirror   # drive = ~/TelegramDrive-mirror
> ```

### 5. (Optional) Run it at startup

- **Linux:** `cp scripts/telegramdrive.service ~/.config/systemd/user/ && systemctl --user enable --now telegramdrive`
- **macOS:** `cp scripts/com.telegramdrive.plist ~/Library/LaunchAgents/ && launchctl load ~/Library/LaunchAgents/com.telegramdrive.plist`
- **Windows:** Task Scheduler → *At log on* → `telegramdrive sync --watch`
  (step-by-step in [docs/WINDOWS.md](docs/WINDOWS.md))

---

## 📖 Usage

```bash
telegramdrive init                          # create config + folders
telegramdrive login                         # log in, create/find backup channel
telegramdrive mount                         # mount virtual drive (auto mode)
telegramdrive mount --mode mirror           # driver-free mirror folder mode
telegramdrive sync                          # one-shot sync of the mirror folder
telegramdrive sync --watch                  # keep syncing in the background
telegramdrive sync --from-telegram          # download everything from Telegram
telegramdrive upload ./photo.jpg            # upload a file now
telegramdrive upload ./docs /backups        # upload a folder to /backups
telegramdrive download /docs/report.pdf     # download a file from the drive
telegramdrive list /docs                    # list files in the drive
telegramdrive delete /old.txt               # delete from drive + Telegram
telegramdrive status                        # config, stats, mount info
telegramdrive gui                           # desktop GUI
```

Configuration lives in `~/.telegramdrive/config.yaml` (see
[config.example.yaml](config.example.yaml)). Every setting can also be set
via environment variables, e.g. `TELEGRAMDRIVE_API_ID=1234567`.

---

## 🖥️ Per-OS guides

- [Linux](docs/LINUX.md) — FUSE mount, systemd autostart
- [macOS](docs/MACOS.md) — macFUSE mount, launchd autostart
- [Windows](docs/WINDOWS.md) — mirror mode + WinFsp drive letter, Task Scheduler
- [Architecture](docs/ARCHITECTURE.md) — how it all fits together
- [Troubleshooting](docs/TROUBLESHOOTING.md) — common problems & fixes

---

## 🏗️ How it works

| Piece | What it does |
|---|---|
| **Telegram client** (`telegramdrive/telegram_client.py`) | Telethon (MTProto) — logs in as you, uploads/downloads to your private backup channel, handles flood-waits and >2 GB splitting. |
| **Virtual FS** (`telegramdrive/fuse_fs.py`) | FUSE (Linux/macOS) / WinFsp (Windows) adapters over a pure-Python core. Reads download + cache; writes upload on close. |
| **Sync engine** (`telegramdrive/sync_engine.py`) | Watches the mirror folder (watchdog) and pushes creates/edits/deletes to Telegram. |
| **Local index** (`telegramdrive/metadata.py`) | SQLite DB of every file (path, size, SHA-256, Telegram message id) for instant listings. |

Every uploaded file carries a tiny JSON caption (`path`, `sha256`, `size`)
inside Telegram — so the entire drive can be **rebuilt from Telegram alone**
on a new PC with `telegramdrive login` + `telegramdrive sync --from-telegram`.
Telegram is the backup; your local database is just a cache.

---

## ⚠️ Limits & notes

- **File size:** ~2 GB per message on free accounts, ~4 GB with Telegram
  Premium. Files over `chunk_size_mb` (default 1900 MB) are split into
  parts automatically.
- **Rate limits:** Telegram may temporarily throttle heavy uploads
  ("flood wait") — TelegramDrive waits and retries automatically.
- **Security:** your `api_hash` and session file live in
  `~/.telegramdrive/` (config is saved with `0600` permissions). Never
  commit them — they're in `.gitignore`. Treat the session file like a
  password.
- **Privacy:** files are stored in a *private* channel only you can see.
  Telegram's standard cloud encryption applies (same as your chats).
- This is a community project, not affiliated with Telegram.

---

## 🧪 Development

```bash
pip install -e ".[dev]"
pytest                      # run the test suite
python -m telegramdrive --help
```

Tests cover the utils, SQLite index, config loading, the VirtualFS core,
and the sync engine (with a fake Telegram client — no account needed).

---

## 🗺️ Roadmap

- [ ] Two-way sync (detect changes made in Telegram from other devices)
- [ ] End-to-end encryption option (age / cryptography)
- [ ] System tray icon + notifications
- [ ] Selective sync / `.telegramdriveignore`
- [ ] Share links via Telegram

---

## 📄 License

MIT — see [LICENSE](LICENSE). Made with ❤️ for people who want their files
backed up by the cloud they already use every day: Telegram.
