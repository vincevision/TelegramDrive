# Linux

## 1. Install system deps

```bash
# Debian / Ubuntu
sudo apt update && sudo apt install -y fuse python3 python3-pip python3-venv

# Fedora
sudo dnf install -y fuse python3 python3-pip

# Arch
sudo pacman -Sy fuse python python-pip
```

## 2. Install TelegramDrive

```bash
git clone https://github.com/vincevision/TelegramDrive.git
cd TelegramDrive
bash scripts/install.sh        # installs into ~/.telegramdrive/venv + ~/.local/bin/telegramdrive

# Manual equivalent:
# python3 -m venv ~/.telegramdrive/venv && ~/.telegramdrive/venv/bin/pip install -e . "fusepy>=3.0.1"
```

## 3. Configure + log in

```bash
telegramdrive init
# edit ~/.telegramdrive/config.yaml — set api_id, api_hash, phone
#   (get credentials free at https://my.telegram.org/apps)
telegramdrive login
```

This creates a private channel **"TelegramDrive Backup"** in your Telegram
account — that channel *is* your cloud storage.

## 4. Mount the virtual drive

```bash
telegramdrive mount            # FUSE mount at ~/TelegramDrive
```

Open `~/TelegramDrive` in Files — it behaves like a normal folder.
Drop files in → they back up to Telegram automatically.

> If FUSE complains about permissions, run once:
> ```bash
> echo 'user_allow_other' | sudo tee /etc/fuse.conf
> sudo modprobe fuse
> ```

## 5. (Optional) Run in the background at login

```bash
mkdir -p ~/.config/systemd/user
cp scripts/telegramdrive.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now telegramdrive
journalctl --user -u telegramdrive -f   # watch logs
```

## No-FUSE fallback (any distro)

```bash
telegramdrive mount --mode mirror   # ~/TelegramDrive-mirror, watched + synced
```
