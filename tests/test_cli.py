import os

from telegramdrive.cli import main


def test_init_status_and_list(tmp_path, capsys):
    cfg = tmp_path / "config.yaml"
    assert main(["--config", str(cfg), "init"]) == 0
    out = capsys.readouterr().out
    assert "Config:" in out and "Mirror dir:" in out
    assert cfg.exists()

    assert main(["--config", str(cfg), "status"]) == 0
    assert "Configured:   NO" in capsys.readouterr().out

    assert main(["--config", str(cfg), "list"]) == 0
    assert "(empty)" in capsys.readouterr().out


def test_list_shows_indexed_files(tmp_path, capsys):
    from telegramdrive.config import Config
    from telegramdrive.metadata import FileRecord, MetadataStore

    cfg = Config(
        cache_dir=str(tmp_path / "cache"), db_path=str(tmp_path / "db.sqlite"),
        mirror_dir=str(tmp_path / "mirror"),
    )
    store = MetadataStore(cfg.db_file)
    store.upsert(FileRecord(path="/report.pdf", name="report.pdf", size=2048, telegram_msg_id=3))
    config_file = tmp_path / "config.yaml"
    from telegramdrive.config import save_config
    save_config(cfg, config_file)

    # isolate home-derived config env overrides so the test stays deterministic
    for key in list(os.environ):
        if key.startswith("TELEGRAMDRIVE_"):
            os.environ.pop(key, None)

    assert main(["--config", str(config_file), "list"]) == 0
    assert "/report.pdf" in capsys.readouterr().out
