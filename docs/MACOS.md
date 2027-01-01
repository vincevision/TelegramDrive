# macOS

## 1. Install prerequisites

```bash
# Homebrew (if you don't have it)
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

brew install python3 fuse-t
brew install --cask macfuse
```

After installing macFUSE, allow the system extension:
**System Settings → Privacy & Security → Developer Extensions → allow macFUSE**,
then restart if prompted.

## 2. Install TelegramDrive

```bash
git clone https://github.com/vincevision/TelegramDrive.git
cd TelegramDrive
bash scripts/install_macos.sh
```

## 3. Configure + log in

```bash
telegramdrive init
# edit ~/.telegramdrive/config.yaml — set api_id, api_hash, phone
telegramdrive login
```

## 4. Mount the virtual drive

```bash
telegramdrive mount            # appears at ~/TelegramDrive in Finder
```

## 5. (Optional) Start automatically at login

```bash
cp scripts/com.telegramdrive.plist ~/Library/LaunchAgents/
# edit the plist: replace REPLACE_ME with your username
# (the installer links the launcher at /Users/<you>/.local/bin/telegramdrive)
launchctl load ~/Library/LaunchAgents/com.telegramdrive.plist
tail -f /tmp/telegramdrive.log
```

## No-macFUSE fallback

```bash
telegramdrive mount --mode mirror   # ~/TelegramDrive-mirror
```
