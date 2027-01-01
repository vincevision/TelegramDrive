# Architecture

```
┌──────────────────────────── Your PC ────────────────────────────┐
│                                                                  │
│   Finder / Files / Explorer                                      │
│        │                                                         │
│        ▼                                                         │
│   ┌─────────────┐   FUSE (Linux/macOS)  /  WinFsp (Windows)      │
│   │ Virtual FS  │◄── or ──►  Mirror folder (all OS, no driver)   │
│   └──────┬──────┘                                                │
│          │  read: download+cache   write: buffer+upload on close │
│          ▼                                                       │
│   ┌─────────────┐      ┌──────────────────┐                      │
│   │ Sync Engine │─────►│ Telegram Client  │                      │
│   │ (watchdog)  │      │ (Telethon/MTProto)│                      │
│   └──────┬──────┘      └────────┬─────────┘                      │
│          │                      │                                │
│   ┌──────▼──────┐      ┌────────▼─────────┐                      │
│   │ SQLite index│      │  Telegram cloud  │                      │
│   │ (local DB)  │      │  Backup channel  │                      │
│   └─────────────┘      │  "TelegramDrive  │                      │
│                        │   Backup"        │                      │
│                        └──────────────────┘                      │
└──────────────────────────────────────────────────────────────────┘
```

## Components

| File | Role |
|---|---|
| `telegramdrive/telegram_client.py` | Telethon wrapper: login, upload, download, delete, rebuild index. Handles flood-wait, >2 GB split files, hash verification. |
| `telegramdrive/metadata.py` | SQLite index of every file (path, size, SHA-256, Telegram message id). Makes `ls` instant and offline-friendly. |
| `telegramdrive/sync_engine.py` | Watches the mirror folder (watchdog, polling fallback) and pushes creates/edits/deletes to Telegram. |
| `telegramdrive/fuse_fs.py` | `VirtualFS` core + FUSE (fusepy) and WinFsp (winfspy) adapters. Reads download+cache; writes upload on close. |
| `telegramdrive/config.py` | YAML config (`~/.telegramdrive/config.yaml`) + `TELEGRAMDRIVE_*` env overrides. |
| `telegramdrive/cli.py` | `telegramdrive init/login/mount/sync/upload/download/list/delete/status/gui` |
| `telegramdrive/gui.py` | Optional tkinter control panel (stdlib only). |

## How a file gets backed up

1. You save/copy a file into the mounted drive or mirror folder.
2. The sync engine (mirror mode) or FUSE `release()` (virtual mode) notices.
3. It waits until the file is stable (size stops changing — copy finished).
4. SHA-256 is computed; if unchanged since last upload, it's skipped.
5. The file is sent to your private **TelegramDrive Backup** channel with a
   JSON caption: `{"td":1,"path":"/docs/a.pdf","sha256":"…","size":…}`.
6. The SQLite index records path → Telegram message id.

## Recovery (new PC / lost database)

Every Telegram message carries its path + hash in the caption, so:

```bash
telegramdrive login        # rebuilds the index from Telegram captions
telegramdrive sync --from-telegram   # downloads everything into the mirror folder
```

No database backup needed — Telegram *is* the backup.

## Limits (Telegram-side, not ours)

- **File size:** ~2 GB per message (free accounts), ~4 GB (Premium).
  Files larger than `chunk_size_mb` (default 1900 MB) are split into parts
  and reassembled on download.
- **Rate limits:** Telegram may flood-wait heavy uploads; the client
  automatically sleeps and retries.
- **Storage:** effectively unlimited for personal use, but Telegram may
  flag abusive automated traffic. Keep uploads reasonable.
