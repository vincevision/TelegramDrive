import os

from telegramdrive.config import Config, load_config, save_config


def test_save_and_load_roundtrip(tmp_path):
    cfg_file = tmp_path / "config.yaml"
    cfg = Config(api_id=123, api_hash="hash", phone="+254700000000")
    save_config(cfg, cfg_file)
    loaded = load_config(cfg_file)
    assert loaded.api_id == 123
    assert loaded.api_hash == "hash"
    assert loaded.phone == "+254700000000"


def test_env_override(tmp_path, monkeypatch):
    cfg_file = tmp_path / "config.yaml"
    save_config(Config(api_id=1, api_hash="a"), cfg_file)
    monkeypatch.setenv("TELEGRAMDRIVE_API_ID", "999")
    monkeypatch.setenv("TELEGRAMDRIVE_PHONE", "+10000000000")
    loaded = load_config(cfg_file)
    assert loaded.api_id == 999
    assert loaded.phone == "+10000000000"


def test_missing_file_gives_defaults(tmp_path):
    cfg = load_config(tmp_path / "nope.yaml")
    assert cfg.api_id == 0
    assert cfg.is_configured is False
