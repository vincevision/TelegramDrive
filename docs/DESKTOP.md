# Using TelegramDrive without a terminal

TelegramDrive ships a desktop control panel, an applications-menu shortcut and
optional autostart, so you never have to type a command after installation.

## Open it

- **Applications menu → TelegramDrive** (installed automatically by the Linux
  installer), or
- run `telegramdrive gui` once from a terminal.

The shortcut lives at `~/.local/share/applications/telegramdrive.desktop`; the
icon at `~/.local/share/icons/hicolor/scalable/apps/telegramdrive.svg`.
Re-create them any time with `telegramdrive desktop` (`--remove` deletes them).

> The panel needs tkinter: `sudo apt install python3-tk` (Debian/Kali/Ubuntu),
> `sudo dnf install python3-tkinter` (Fedora), `brew install python-tk` (macOS).

## First run (three clicks)

1. **Settings…** — paste your `api_id`, `api_hash` and phone number
   (get them at https://my.telegram.org/apps → *API development tools*). Save.
2. **Sign in…** — a QR code appears in the window. On your phone open
   Telegram → **Settings → Devices → Link Desktop Device** and scan it.
   Code login (SMS) is available from the terminal with `telegramdrive login`.
3. **Mount drive** — the button toggles to **Unmount**. Your drive appears at
   `~/TelegramDrive`; use **Open drive folder** to browse it.

Anything you save into that folder is uploaded to the private
**TelegramDrive Backup** channel in your Telegram account.

## Everyday use

- The panel lists everything stored in the drive; **Upload file…**,
  **Download selected…** and **Refresh** work without mounting at all.
- **Start at login** adds `~/.config/autostart/telegramdrive.desktop`, so the
  panel opens when you log in. Uncheck it to remove the entry.
- The log pane at the bottom shows what's happening (uploads, mount messages,
  errors) — handy when something goes wrong.

## Autostart from the terminal (optional)

```bash
telegramdrive autostart on            # open the panel at login
telegramdrive autostart on --mode mount   # mount silently, no window
telegramdrive autostart status
telegramdrive autostart off
```

## Mount modes

The panel runs `telegramdrive mount` (mode `auto`): FUSE on Linux/macOS,
WinFsp on Windows. If FUSE is unavailable, use mirror mode from a terminal —
`telegramdrive mount --mode mirror` — which keeps `~/TelegramDrive-mirror`
in sync through a plain folder and needs no kernel driver.

## Windows and macOS

- **Windows:** `install.bat` adds a Start-menu shortcut; WinFsp is needed for a
  drive letter, otherwise use mirror mode.
- **macOS:** `install_macos.sh` installs a `.app`-style launcher in
  `~/Applications`; macFUSE is needed for the virtual drive.
