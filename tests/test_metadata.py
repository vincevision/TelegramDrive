from telegramdrive.metadata import FileRecord, MetadataStore


def _store(tmp_path):
    return MetadataStore(tmp_path / "test.db")


def test_upsert_and_get(tmp_path):
    store = _store(tmp_path)
    store.upsert(FileRecord(path="/docs/a.txt", name="a.txt", size=5, sha256="x", telegram_msg_id=1))
    rec = store.get("/docs/a.txt")
    assert rec.size == 5
    assert rec.telegram_msg_id == 1
    # parent dir auto-created
    assert store.get("/docs").is_dir is True


def test_list_dir_only_direct_children(tmp_path):
    store = _store(tmp_path)
    store.upsert(FileRecord(path="/a.txt", name="a.txt", size=1))
    store.upsert(FileRecord(path="/docs/b.txt", name="b.txt", size=2))
    store.upsert(FileRecord(path="/docs/sub/c.txt", name="c.txt", size=3))
    root = [r.name for r in store.list_dir("/")]
    assert "a.txt" in root and "docs" in root and "b.txt" not in root
    docs = [r.name for r in store.list_dir("/docs")]
    assert docs == ["sub", "b.txt"] or set(docs) == {"sub", "b.txt"}


def test_delete_recursive(tmp_path):
    store = _store(tmp_path)
    store.upsert(FileRecord(path="/docs/b.txt", name="b.txt", size=2))
    assert store.delete("/docs") is True
    assert store.get("/docs/b.txt") is None


def test_stats_and_search(tmp_path):
    store = _store(tmp_path)
    store.upsert(FileRecord(path="/report.pdf", name="report.pdf", size=100))
    store.upsert(FileRecord(path="/photo.jpg", name="photo.jpg", size=200))
    stats = store.stats()
    assert stats == {"files": 2, "bytes": 300}
    assert len(store.search("report")) == 1
