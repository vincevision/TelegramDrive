# TelegramDrive ☁️

**Your own cloud drive, backed by Telegram — free, unlimited-ish, and already
in your pocket.**

Install it, open the app from your menu, scan a QR code with your phone, and
you get a real drive on your computer (`~/TelegramDrive`). Everything you save
there is backed up to a **private channel inside your own Telegram account** —
so your files show up on every device where you use Telegram, with no
subscription, no third-party cloud and no extra account to create.

```
  You drop a file into the drive
              │
              ▼
  ┌──────────────────────────┐
  │  ~/TelegramDrive         │  ← real drive (FUSE / WinFsp / mirror)
  │  drag, save, edit        │
  └────────────┬─────────────┘
               │  automatic upload
               ▼
  ┌──────────────────────────┐
  │  Telegram app            │
  │  📁 TelegramDrive Backup │  ← private channel, only you can see it
  └──────────────────────────┘
```

---

## ✨ Why it's nice

- 🖱️ **No terminal needed** — a proper desktop app with a menu icon. Setup,
  sign-in (QR code), mounting and unmounting all happen in one window.
- 🔄 **Automatic backup** — save a file in the drive and it's in Telegram
  seconds later. Delete it and it's gone from Telegram too.
- 📱 **See your files in Telegram** — open the **TelegramDrive Backup**
  channel on your phone: photos preview, documents download, nothing to
  install.
- 🌍 **Linux, macOS, Windows** — FUSE, macFUSE, WinFsp, plus a driver-free
  **mirror mode** that works anywhere.
- 📦 **Huge files welcome** — free accounts allow ~2 GB per message, Premium
  ~4 GB. Bigger files are split automatically (SHA-256 verified) and stitched
  back together transparently.
- ⚡ **Instant listings, offline** — a local SQLite index keeps browsing fast.
  Lose it? It rebuilds itself from Telegram.
- 🔐 **Your account, your data** — you sign in as *yourself*, not a bot, and
  files live in your own private channel.
- 🩺 **Self-diagnosing** — `telegramdrive doctor` checks login, network,
  clock skew and FUSE in one shot.

---

## 🚀 Install (one command)

```bash
git clone https://github.com/vincevision/TelegramDrive.git
cd TelegramDrive
```

| OS | Command |
|---|---|
| **Linux** (Debian/Ubuntu/Kali/Fedora/Arch) | `bash scripts/install.sh` |
| **macOS** | `bash scripts/install_macos.sh` |
| **Windows** | `powershell -ExecutionPolicy Bypass -File scripts\install.ps1` |

The installer sets up Python + FUSE in an isolated environment, **adds a
TelegramDrive icon to your applications menu, and opens the app when it
finishes** — so you can see it worked without typing anything else.

<details>
<summary>Installer options and manual install</summary>

```bash
bash scripts/install.sh --skip-system-deps   # don't touch apt/dnf/pacman
bash scripts/install.sh --no-launch          # don't open the app at the end
```

Manual install on any OS: `pip install -e .` — add `"fusepy>=3.0.1"` on
Linux/macOS for the virtual mount, or `winfspy` on Windows.
</details>

---

## 🖥️ First run — three clicks

Open **TelegramDrive** from your applications menu (it's already open if you
just ran the installer):

| Step | What happens |
|---|---|
| **1. Settings…** | Paste your `api_id`, `api_hash` and phone number. Get them free at <https://my.telegram.org/apps> → *API development tools* (the dialog links there and opens automatically on first launch). |
| **2. Sign in…** | A QR code appears **in the window**. On your phone: Telegram → **Settings → Devices → Link Desktop Device** → scan. That's the whole login. |
| **3. Mount drive** | The button turns into **Unmount**. Use **Open drive folder** to browse `~/TelegramDrive`. |

Anything you copy into that folder is uploaded to the private
**TelegramDrive Backup** channel. Tick **Start at login** and the panel opens
automatically from then on.

> Prefer the terminal? `telegramdrive init` → `telegramdrive login --qr` →
> `telegramdrive mount`. Same thing, no window.

### Everyday use

- Drag files into `~/TelegramDrive` — they upload as you save.
- In Telegram, open **TelegramDrive Backup**: your files are there, with the
  same names, previewable and downloadable.
- The panel's list shows what's in the drive; **Upload file…** and
  **Download selected…** work even without mounting.
- Full walkthrough: [docs/DESKTOP.md](docs/DESKTOP.md)

---

## 📖 Command line (optional)

```bash
telegramdrive gui                           # desktop control panel
telegramdrive mount                         # mount the drive (auto mode)
telegramdrive mount --mode mirror           # driver-free mirror folder
telegramdrive sync                          # one-shot sync of the mirror folder
telegramdrive sync --watch                  # keep syncing in the background
telegramdrive sync --from-telegram          # pull everything down from Telegram
telegramdrive upload ./photo.jpg            # upload a file now
telegramdrive upload ./docs /backups        # upload a folder to /backups
telegramdrive download /docs/report.pdf     # download a file
telegramdrive list                          # list files in the drive
telegramdrive delete /old.txt               # delete from drive + Telegram
telegramdrive status                        # config, stats, mount info
telegramdrive doctor                        # diagnose login/mount problems
telegramdrive login --qr                    # sign in by scanning a QR code
telegramdrive logout --reset-index          # forget this PC's login/index
telegramdrive desktop                       # add the applications-menu icon
telegramdrive autostart on                  # start with your desktop session
telegramdrive autostart on --mode mount     # mount silently at login
```

Config lives at `~/.telegramdrive/config.yaml` (see
[config.example.yaml](config.example.yaml)); every setting has an environment
variable too, e.g. `TELEGRAMDRIVE_API_ID=1234567`.

---

## 🏗️ How it works

| Piece | What it does |
|---|---|
| **Telegram client** (`telegramdrive/telegram_client.py`) | Telethon (MTProto) — signs in as you, uploads/downloads to your private channel, splits >2 GB files, honours flood-waits. |
| **Virtual FS** (`telegramdrive/fuse_fs.py`) | FUSE (Linux/macOS), WinFsp (Windows) or mirror mode over one pure-Python core. Reads download + cache; writes upload on close. |
| **Sync engine** (`telegramdrive/sync_engine.py`) | Watches the mirror folder (watchdog) and pushes creates/edits/deletes to Telegram. |
| **Local index** (`telegramdrive/metadata.py`) | SQLite DB of every file (path, size, SHA-256, message id) for instant, offline listings. |
| **Desktop app** (`telegramdrive/gui.py`, `desktop.py`) | tkinter control panel, applications-menu entry, autostart. |

Every uploaded message carries a small JSON caption (`path`, `sha256`, `size`,
`mtime`) plus a readable first line. That caption is what makes disaster
recovery possible: on a new machine run `telegramdrive login` and the index is
**rebuilt from Telegram alone**.

---

## ⚠️ Good to know

- **File names:** Telegram shows the exact name you gave the file; very long
  names are shortened *in Telegram's own message bubble* (tap the file to see
  the full name). Names are sent explicitly, including for large split files.
- **Size limits:** ~2 GB per message (4 GB with Premium). Files over
  `chunk_size_mb` (default 1900) are split and reassembled with SHA-256
  verification.
- **Rate limits:** heavy uploads can trigger Telegram "flood waits";
  TelegramDrive pauses and retries automatically.
- **Security:** `api_hash` and the session file live in `~/.telegramdrive/`
  (config is `0600`). Never commit or share them — treat the session file like
  a password.
- **Privacy:** files sit in a *private* channel only you can see, protected by
  Telegram's standard cloud encryption (same as your chats). No third party is
  involved.
- Community project, not affiliated with Telegram.

---

## 🖥️ Per-OS guides

- [Linux](docs/LINUX.md) · [macOS](docs/MACOS.md) · [Windows](docs/WINDOWS.md)
- [Desktop app without a terminal](docs/DESKTOP.md)
- [Architecture](docs/ARCHITECTURE.md) · [Troubleshooting](docs/TROUBLESHOOTING.md)

---

## 🔒 Keeping credentials out of the repo

Your `api_id`, `api_hash`, phone number and session file belong in
`~/.telegramdrive/config.yaml` — never in this repository. `.gitignore`
already covers them, and two safety nets are included:

```bash
python3 scripts/check_secrets.py             # scan tracked files
python3 scripts/check_secrets.py --history   # scan every commit ever
bash scripts/install-hooks.sh                # block bad commits locally
```

A GitHub Action runs both scans (plus the test suite on Linux/macOS/Windows)
on every push and pull request, so a leaked credential fails the build
instead of sitting quietly in the repo.

If you ever do commit one: remove it, **rotate the `api_hash`** at
<https://my.telegram.org/apps>, and rotate the session by deleting
`~/.telegramdrive/telegramdrive.session` and signing in again.

---

## 🧪 Development

```bash
pip install -e ".[dev]"
bash scripts/install-hooks.sh   # secret scan on every commit
pytest                          # 70+ tests, no Telegram account needed
python -m telegramdrive --help
```

The suite covers utilities, the SQLite index, config, the VirtualFS core, the
sync engine, login flows, the desktop app (with a stub tkinter) and the
installers — all against fakes, so it runs offline.

---

## 🗺️ Roadmap

- [ ] Two-way sync (pick up changes made in Telegram from other devices)
- [ ] End-to-end encryption option (age / cryptography)
- [ ] Tray icon with live upload progress
- [ ] Selective sync / `.telegramdriveignore`
- [ ] Share links via Telegram

---

## 📄 License

MIT — see [LICENSE](LICENSE). Made with ❤️ for people who'd rather use the
cloud they already have open all day: Telegram.
