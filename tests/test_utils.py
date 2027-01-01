from telegramdrive.utils import (
    caption_for,
    human_size,
    normalize_remote,
    parse_caption,
    remote_name,
    remote_parent,
    sha256_of_file,
    split_parts,
)


def test_human_size():
    assert human_size(0) == "0 B"
    assert human_size(1024) == "1.0 KB"
    assert human_size(1024 * 1024) == "1.0 MB"


def test_normalize_remote():
    assert normalize_remote("docs/a.txt") == "/docs/a.txt"
    assert normalize_remote("/docs//a.txt") == "/docs/a.txt"
    assert normalize_remote("/") == "/"
    assert remote_parent("/docs/a.txt") == "/docs"
    assert remote_parent("/a.txt") == "/"
    assert remote_name("/docs/a.txt") == "a.txt"


def test_caption_roundtrip():
    cap = caption_for("/docs/a.pdf", "abc123", 42, 1700000000.0)
    parsed = parse_caption(cap)
    assert parsed["path"] == "/docs/a.pdf"
    assert parsed["sha256"] == "abc123"
    assert parse_caption("not json") is None
    assert parse_caption(None) is None


def test_sha256(tmp_path):
    f = tmp_path / "x.bin"
    f.write_bytes(b"hello telegramdrive")
    assert sha256_of_file(f) == sha256_of_file(f)
    assert len(sha256_of_file(f)) == 64


def test_split_parts():
    assert split_parts(100, 1900) == 1
    assert split_parts(3 * 1024 * 1024, 1) == 3
    assert split_parts(0, 1900) == 1
