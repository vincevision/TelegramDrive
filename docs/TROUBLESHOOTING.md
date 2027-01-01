# Troubleshooting

| Symptom | Fix |
|---|---|
| `api_id/api_hash not set` | Run `telegramdrive init`, edit `~/.telegramdrive/config.yaml`, set `api_id`, `api_hash`, `phone`. Get credentials at https://my.telegram.org/apps |
| Login code never arrives / `PhoneCodeInvalidError` | Telegram may be sending codes by SMS and they never arrive. Run `telegramdrive login --qr` and scan the QR with an already-logged-in Telegram app (Settings → Devices → Link Device) — no code needed. Also check the phone format (`+254…`). |
| `E: dpkg was interrupted, you must manually run 'sudo dpkg --configure -a'` | A previous apt install was interrupted. Run `sudo dpkg --configure -a`, then re-run `bash scripts/install.sh`. |
| No window appears when opening the panel | tkinter is missing: `sudo apt install python3-tk`, then run `telegramdrive gui`. If you have no desktop session at all, use `telegramdrive mount --mode mirror`. |
| No TelegramDrive icon in the applications menu | Run `telegramdrive desktop` (adds `~/.local/share/applications/telegramdrive.desktop`). Some menus cache entries — log out/in or run `update-desktop-database`. |
| `login --qr` exits without showing a QR | Update first: `cd ~/gitty/TelegramDrive && git pull && bash scripts/install.sh --skip-system-deps`. Then `telegramdrive login --qr`; it also saves a scannable image at `~/.telegramdrive/login-qr.png`. |
| Anything else / not sure what's broken | `telegramdrive doctor` — checks config, phone format, network to Telegram, clock skew, login state, FUSE/libfuse and `/dev/fuse`, and prints the exact fix. |
| `telegramdrive: command not found` | The installer puts the CLI in `~/.local/bin`. Open a new terminal or run `source ~/.bashrc` / `source ~/.zshrc`; or call `~/.telegramdrive/venv/bin/telegramdrive` directly. |
| `Unable to find libfuse` / `libfuse.so.2: cannot open` | Install the FUSE 2 compatibility library: `sudo apt install libfuse2t64` (Debian 13/Kali 2026) or `libfuse2` (older), then `sudo modprobe fuse`. Or use `telegramdrive mount --mode mirror`. |
| `FUSE: device not found` / permission denied | Run `sudo modprobe fuse` and `echo 'user_allow_other' \| sudo tee /etc/fuse.conf`. |
| macFUSE: extension blocked | System Settings → Privacy & Security → Developer Extensions → allow macFUSE, reboot. |
| Windows: `winfspy` import error | Install WinFsp from https://winfsp.dev/releases/ and `pip install winfspy`, or use `telegramdrive mount --mode mirror`. |
| Files not uploading | Run `telegramdrive status`, then `telegramdrive sync` once manually and read the logs. Check internet + that you can open Telegram. |
| `FloodWait` warnings | Normal under heavy uploads — TelegramDrive sleeps and retries automatically. Upload fewer/smaller files at once. |
| Drive empty on a new PC | `telegramdrive login` (rebuilds index from Telegram), then `telegramdrive sync --from-telegram`. |
| File > 2 GB fails | Free Telegram accounts cap at ~2 GB/message. TelegramDrive splits files over `chunk_size_mb` (default 1900 MB) automatically — make sure you're on a recent version. |
| Session expired / auth error | Delete `~/.telegramdrive/telegramdrive.session` and run `telegramdrive login` again. |

## Logs

- CLI/daemon: logs print to the terminal (systemd: `journalctl --user -u telegramdrive -f`;
  launchd: `/tmp/telegramdrive.log`).
- Enable debug: `PYTHONWARNINGS=default telegramdrive sync --watch` or set
  `logging` level in `telegramdrive/cli.py`.

## Reset everything

Forget just the login (keeps config), then log in again — QR is the most reliable:

```bash
telegramdrive logout                 # removes ~/.telegramdrive/telegramdrive.session
telegramdrive login --qr             # scan with the Telegram app already on your phone
```

Nuclear option (also wipes config + local index; the files in Telegram survive):

```bash
telegramdrive logout --reset-index   # session + index + cache
rm -f ~/.telegramdrive/config.yaml   # only if you want to re-enter api_id/api_hash
telegramdrive init && telegramdrive login --qr
```

If you must avoid `rm`, `telegramdrive logout --reset-index` already clears the
session, index, and cache directories for you.

Your files in Telegram are untouched — the index rebuilds from captions.

## Version notes

- TelegramDrive needs Telethon >= 1.36 but works with current releases (tested
  against 1.46). If you see an `AttributeError` mentioning a missing Telethon
  method (for example `'TelegramClient' object has no attribute 'create_channel'`),
  you are on an old build — `git pull && bash scripts/install.sh` picks up the
  fix that talks to the raw API instead of removed helpers.

## Did I leak my credentials?

```bash
python3 scripts/check_secrets.py             # tracked files
python3 scripts/check_secrets.py --history   # all commits
```

Both print `clean` when nothing sensitive is tracked. If something is found:
remove it from the commit, rotate the `api_hash` at
<https://my.telegram.org/apps>, and delete + re-create the session
(`telegramdrive logout` then `telegramdrive login --qr`).
