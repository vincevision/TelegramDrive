# Linux

## 1. Install (Debian / Ubuntu / Kali)

```bash
git clone https://github.com/vincevision/TelegramDrive.git
cd TelegramDrive
bash scripts/install.sh
```

The installer sets up system FUSE packages, creates an isolated Python
environment at `~/.telegramdrive/venv`, links `~/.local/bin/telegramdrive`,
and adds `~/.local/bin` to your shell startup file.

> **If apt says `dpkg was interrupted`:** finish the pending system package
> configuration first (unrelated to TelegramDrive), then re-run the installer:
> ```bash
> sudo dpkg --configure -a
> bash scripts/install.sh
> ```

> **If `telegramdrive: command not found` after installing:** the installer
> just changed your PATH — open a new terminal, or run
> `source ~/.bashrc` (or `source ~/.zshrc` on zsh). Fallback:
> `~/.telegramdrive/venv/bin/telegramdrive init`.

### Other distros

```bash
# Fedora
sudo dnf install -y fuse fuse-libs python3 python3-pip
# Arch
sudo pacman -Sy --noconfirm fuse2 python python-pip
```

Then run `bash scripts/install.sh --skip-system-deps`.

### FUSE 2 compatibility library (Debian 13 / Kali 2026 / Ubuntu 24.04+)

`fusepy` needs `libfuse.so.2`. Newer Debian/Kali releases ship FUSE 3 by
default, so install the compatibility library if the installer warns:

```bash
sudo apt install -y libfuse2t64     # Debian 13 / Kali 2026
# or: sudo apt install -y libfuse2  # Debian 12 / Ubuntu 22.04
sudo modprobe fuse
```

## 2. Configure + log in

```bash
telegramdrive init
# edit ~/.telegramdrive/config.yaml — set api_id, api_hash, phone
#   (get credentials free at https://my.telegram.org/apps)
telegramdrive login
```

This creates a private channel **"TelegramDrive Backup"** in your Telegram
account — that channel *is* your cloud storage.

## 3. Mount the virtual drive

```bash
telegramdrive mount            # FUSE mount at ~/TelegramDrive
```

Open `~/TelegramDrive` in Files — it behaves like a normal folder.
Drop files in → they back up to Telegram automatically.

> If FUSE complains about permissions, run once:
> ```bash
> sudo modprobe fuse
> ```

## 4. (Optional) Run in the background at login

```bash
mkdir -p ~/.config/systemd/user
cp scripts/telegramdrive.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now telegramdrive
journalctl --user -u telegramdrive -f   # watch logs
```

The bundled service uses `%h/.local/bin/telegramdrive`; if `which telegramdrive`
shows a different path, update `ExecStart` in the copied unit.

## No-FUSE fallback (any distro)

```bash
telegramdrive mount --mode mirror   # ~/TelegramDrive-mirror, watched + synced
```

## After installing

The installer adds a **TelegramDrive** entry to your applications menu and
opens the app when it finishes (`--no-launch` skips that). From the window:

1. **Settings…** — paste `api_id`/`api_hash` from
   <https://my.telegram.org/apps> plus your phone number.
2. **Sign in…** — scan the QR code with your phone
   (Telegram → Settings → Devices → Link Desktop Device).
3. **Mount drive** — your drive appears at `~/TelegramDrive`.

Tick **Start at login** to have the panel open automatically. See
[docs/DESKTOP.md](DESKTOP.md) for the full walkthrough.
