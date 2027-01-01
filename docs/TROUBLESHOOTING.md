# Troubleshooting

| Symptom | Fix |
|---|---|
| `api_id/api_hash not set` | Run `telegramdrive init`, edit `~/.telegramdrive/config.yaml`, set `api_id`, `api_hash`, `phone`. Get credentials at https://my.telegram.org/apps |
| Login code never arrives | Check the phone number format (`+254…`), and look in your Telegram app chats (not SMS). |
| `E: dpkg was interrupted, you must manually run 'sudo dpkg --configure -a'` | A previous apt install was interrupted. Run `sudo dpkg --configure -a`, then re-run `bash scripts/install.sh`. |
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

## Reset everything (nuclear option)

```bash
rm -rf ~/.telegramdrive          # config, session, index, cache
telegramdrive init && telegramdrive login
```

Your files in Telegram are untouched — the index rebuilds from captions.
