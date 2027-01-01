# Windows

TelegramDrive works on Windows in two ways. **Mirror mode needs nothing
extra** and is the recommended starting point.

## Option A — Mirror mode (recommended, no driver)

```powershell
git clone https://github.com/vincevision/TelegramDrive.git
cd TelegramDrive
powershell -ExecutionPolicy Bypass -File scripts\install.ps1

telegramdrive init
# edit %USERPROFILE%\.telegramdrive\config.yaml — set api_id, api_hash, phone
telegramdrive login
telegramdrive mount --mode mirror
```

Your drive is now the folder `~\TelegramDrive-mirror` — open it in Explorer,
drop files in, and they back up to Telegram automatically.

### Run it at Windows startup

1. Open **Task Scheduler** → **Create Task**
2. General: name it `TelegramDrive`
3. Trigger: **At log on**
4. Action: Start a program
   - Program: `telegramdrive` (or full path to `telegramdrive.exe` in your Python Scripts folder)
   - Arguments: `sync --watch`
5. Save. It will now sync in the background every time you log in.

## Option B — Real drive letter (WinFsp)

For a true virtual drive (e.g. `T:`) in Explorer:

1. Install the **WinFsp driver** (free, open source):
   https://winfsp.dev/releases/ — run the `.msi` installer and reboot if asked.
2. Install TelegramDrive with winfspy:
   ```powershell
   pip install -e . winfspy
   ```
   (or `powershell -ExecutionPolicy Bypass -File scripts\install.ps1`)
3. Mount a drive letter:
   ```powershell
   telegramdrive mount --mode winfsp --mountpoint T:
   ```

`T:` now appears in *This PC* like any other drive. Files you drop there
upload to Telegram automatically; double-clicking a file downloads it from
Telegram into the local cache and opens it. Press Ctrl+C to unmount.

## Notes

- Python must be on PATH: install from https://www.python.org/downloads/
  and tick **"Add python.exe to PATH"**.
- If `telegramdrive` is not recognised, use `py -m telegramdrive` or add
  `%LOCALAPPDATA%\Programs\Python\Python3xx\Scripts` to PATH.
