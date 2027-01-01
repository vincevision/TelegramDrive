"""Small shared helpers: hashing, sizes, paths, chunking."""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import time
from pathlib import Path, PurePosixPath

CHUNK = 1024 * 1024  # 1 MiB read chunks


def sha256_of_file(path: str | Path, chunk_size: int = CHUNK) -> str:
    """Return the SHA-256 hex digest of a file (streamed, low memory)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            block = f.read(chunk_size)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def human_size(n: int | float) -> str:
    """1024 -> '1.0 KB', 1536 -> '1.5 KB', etc."""
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} TB"


def guess_mime(name: str) -> str:
    mime, _ = mimetypes.guess_type(name)
    return mime or "application/octet-stream"


def expand(path: str | Path) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(str(path))))


def normalize_remote(path: str) -> str:
    """Normalise a remote (in-drive) path to '/a/b.txt' posix form."""
    p = PurePosixPath("/" + str(path).lstrip("/"))
    # PurePosixPath collapses '.' and duplicate slashes; keep root as '/'
    s = str(p)
    return s if s.startswith("/") else "/" + s


def remote_parent(path: str) -> str:
    parent = PurePosixPath(normalize_remote(path)).parent
    return str(parent) if str(parent) != "." else "/"


def remote_name(path: str) -> str:
    return PurePosixPath(normalize_remote(path)).name


def caption_for(path: str, sha256: str, size: int, mtime: float,
                header: bool = True) -> str:
    """Caption stored on every Telegram message.

    The JSON line is what lets the index be rebuilt from Telegram alone
    (disaster recovery / new PC). An optional readable first line makes the
    backup channel human-friendly without breaking that.
    """
    remote = normalize_remote(path)
    payload = json.dumps(
        {
            "td": 1,
            "path": remote,
            "sha256": sha256,
            "size": int(size),
            "mtime": float(mtime),
            "ts": time.time(),
        },
        separators=(",", ":"),
    )
    if not header:
        return payload
    return f"{remote}\n{payload}"


def parse_caption(text: str | None) -> dict | None:
    """Read the metadata JSON out of a caption (tolerates extra header lines)."""
    if not text:
        return None

    candidates = [text.strip()]
    candidates += [line.strip() for line in text.splitlines() if line.strip()]
    if "{" in text:
        start = text.find("{")
        end = text.rfind("}")
        if end > start:
            candidates.append(text[start:end + 1])

    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except (ValueError, TypeError):
            continue
        if isinstance(data, dict) and data.get("td") == 1 and "path" in data:
            return data
    return None


def safe_filename(name: str, fallback: str = "file") -> str:
    """A filename Telegram will display cleanly.

    Keeps the text readable (spaces, dots, brackets) but strips control
    characters, path separators and surrounding whitespace, which are what
    make Telegram show a mangled or truncated name.
    """
    cleaned = str(name).replace("\x00", "")
    cleaned = cleaned.replace("/", "_").replace("\\", "_")
    cleaned = "".join(ch for ch in cleaned if ch.isprintable())
    cleaned = " ".join(cleaned.split())
    cleaned = cleaned.strip(" .")
    return cleaned or fallback


def split_parts(size: int, chunk_mb: int) -> int:
    """How many Telegram messages a file of `size` bytes needs."""
    limit = max(1, int(chunk_mb)) * 1024 * 1024
    if size <= 0:
        return 1
    return (size + limit - 1) // limit


def write_part(source: Path, dest: Path, part_index: int, chunk_mb: int) -> Path:
    """Write one chunk of `source` to `dest` (used for >2GB files)."""
    limit = max(1, int(chunk_mb)) * 1024 * 1024
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(source, "rb") as src, open(dest, "wb") as out:
        src.seek(part_index * limit)
        remaining = limit
        while remaining > 0:
            block = src.read(min(CHUNK, remaining))
            if not block:
                break
            out.write(block)
            remaining -= len(block)
    return dest


def join_parts(parts: list[Path], dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "wb") as out:
        for part in parts:
            with open(part, "rb") as f:
                while True:
                    block = f.read(CHUNK)
                    if not block:
                        break
                    out.write(block)
    return dest


def wait_until_stable(path: Path, stable_seconds: float = 1.5, timeout: float = 30.0) -> bool:
    """Wait until file size stops changing (copy/save finished)."""
    deadline = time.time() + timeout
    last_size = -1
    last_change = time.time()
    while time.time() < deadline:
        try:
            size = path.stat().st_size
        except OSError:
            return False
        now = time.time()
        if size != last_size:
            last_size = size
            last_change = now
        elif now - last_change >= stable_seconds:
            return True
        time.sleep(0.2)
    return False


def write_qr_png(modules: list[list[int]], path: str | Path, scale: int = 8,
                 border: int = 4) -> Path:
    """Write a QR matrix to a grayscale PNG using only the stdlib.

    `modules` is a list of rows of 0/1 (1 = dark), e.g. ``qrcode.QRCode.modules``
    after ``make()``. Returns the file path written.
    """
    import struct
    import zlib

    n = len(modules)
    side = (n + 2 * border) * scale
    raw = bytearray()
    for y in range(side):
        raw.append(0)  # filter type 0 (None)
        my = y // scale - border
        for x in range(side):
            mx = x // scale - border
            dark = 0 <= my < n and 0 <= mx < n and modules[my][mx]
            raw.append(0 if dark else 255)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 0, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    out = Path(expand(path))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(png)
    return out


def qr_ascii(modules: list[list[int]], border: int = 4) -> str:
    """Render a QR matrix as text using two spaces per module.

    Square modules scan far more reliably than half-block glyphs, and the
    camera needs the full 4-module quiet zone to lock on.
    """
    n = len(modules)
    blank = "  "
    dark = "██"
    lines = []
    for _ in range(border):
        lines.append(blank * (n + 2 * border))
    for row in modules:
        cells = [blank] * border + [dark if v else blank for v in row] + [blank] * border
        lines.append("".join(cells))
    for _ in range(border):
        lines.append(blank * (n + 2 * border))
    return "\n".join(lines)
