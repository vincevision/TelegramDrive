"""Local SQLite index of everything stored in Telegram.

Listing the drive reads this DB (instant, offline-friendly) instead of
paging through Telegram history on every `ls`. The DB can always be
rebuilt from Telegram captions — see TelegramClient.rebuild_index().
"""

from __future__ import annotations

import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .utils import normalize_remote, remote_name, remote_parent

SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    path             TEXT UNIQUE NOT NULL,
    name             TEXT NOT NULL,
    size             INTEGER NOT NULL DEFAULT 0,
    mime             TEXT NOT NULL DEFAULT 'application/octet-stream',
    sha256           TEXT NOT NULL DEFAULT '',
    telegram_msg_id  INTEGER,
    telegram_file_id TEXT DEFAULT '',
    is_dir           INTEGER NOT NULL DEFAULT 0,
    mtime            REAL NOT NULL DEFAULT 0,
    created_at       REAL NOT NULL DEFAULT 0,
    updated_at       REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_files_parent ON files(path);
"""


@dataclass
class FileRecord:
    path: str
    name: str
    size: int = 0
    mime: str = "application/octet-stream"
    sha256: str = ""
    telegram_msg_id: int | None = None
    telegram_file_id: str = ""
    is_dir: bool = False
    mtime: float = 0.0
    created_at: float = 0.0
    updated_at: float = 0.0

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "FileRecord":
        return cls(
            path=row["path"],
            name=row["name"],
            size=row["size"],
            mime=row["mime"],
            sha256=row["sha256"],
            telegram_msg_id=row["telegram_msg_id"],
            telegram_file_id=row["telegram_file_id"] or "",
            is_dir=bool(row["is_dir"]),
            mtime=row["mtime"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


class MetadataStore:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.commit()
        # root always exists
        self.ensure_dir("/")

    # -- writes --------------------------------------------------------
    def _insert(self, rec: FileRecord) -> FileRecord:
        """Raw upsert without creating ancestor directories."""
        with self._lock:
            self._conn.execute(
                """INSERT INTO files
                   (path,name,size,mime,sha256,telegram_msg_id,telegram_file_id,
                    is_dir,mtime,created_at,updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(path) DO UPDATE SET
                    name=excluded.name, size=excluded.size, mime=excluded.mime,
                    sha256=excluded.sha256,
                    telegram_msg_id=excluded.telegram_msg_id,
                    telegram_file_id=excluded.telegram_file_id,
                    is_dir=excluded.is_dir, mtime=excluded.mtime,
                    updated_at=excluded.updated_at""",
                (
                    rec.path, rec.name, rec.size, rec.mime, rec.sha256,
                    rec.telegram_msg_id, rec.telegram_file_id,
                    int(rec.is_dir), rec.mtime, rec.created_at, rec.updated_at,
                ),
            )
            self._conn.commit()
        return rec

    def upsert(self, rec: FileRecord) -> FileRecord:
        rec.path = normalize_remote(rec.path)
        rec.name = rec.name or remote_name(rec.path)
        now = time.time()
        rec.updated_at = now
        if not rec.created_at:
            existing = self.get(rec.path)
            rec.created_at = existing.created_at if existing else now
        # create every ancestor so listings never show orphans
        if rec.path != "/":
            self.ensure_dir(remote_parent(rec.path))
        return self._insert(rec)

    def ensure_dir(self, path: str) -> None:
        path = normalize_remote(path)
        if path == "/":
            now = time.time()
            self._insert(FileRecord(path="/", name="", is_dir=True, created_at=now, updated_at=now))
            return
        parts = [p for p in path.split("/") if p]
        cur = ""
        for part in parts:
            cur += "/" + part
            if not self.get(cur):
                now = time.time()
                self._insert(
                    FileRecord(path=cur, name=part, is_dir=True, created_at=now, updated_at=now)
                )

    def delete(self, path: str) -> bool:
        path = normalize_remote(path)
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM files WHERE path=? OR path LIKE ?",
                (path, path.rstrip("/") + "/%"),
            )
            self._conn.commit()
        return cur.rowcount > 0

    def clear(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM files")
            self._conn.commit()
        self.ensure_dir("/")

    # -- reads ---------------------------------------------------------
    def get(self, path: str) -> FileRecord | None:
        path = normalize_remote(path)
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM files WHERE path=?", (path,)
            ).fetchone()
        return FileRecord.from_row(row) if row else None

    def list_dir(self, path: str = "/") -> list[FileRecord]:
        path = normalize_remote(path)
        prefix = "/" if path == "/" else path.rstrip("/") + "/"
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM files WHERE path LIKE ? ORDER BY is_dir DESC, name",
                (prefix + "%",),
            ).fetchall()
        out = []
        for row in rows:
            rec = FileRecord.from_row(row)
            rest = rec.path[len(prefix):]
            if rest and "/" not in rest:  # direct children only
                out.append(rec)
        return out

    def all_files(self) -> list[FileRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM files WHERE is_dir=0 ORDER BY path"
            ).fetchall()
        return [FileRecord.from_row(r) for r in rows]

    def search(self, query: str) -> list[FileRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM files WHERE name LIKE ? ORDER BY path",
                (f"%{query}%",),
            ).fetchall()
        return [FileRecord.from_row(r) for r in rows]

    def stats(self) -> dict:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) c, COALESCE(SUM(size),0) s FROM files WHERE is_dir=0"
            ).fetchone()
        return {"files": row["c"], "bytes": row["s"]}

    def close(self) -> None:
        with self._lock:
            self._conn.close()
