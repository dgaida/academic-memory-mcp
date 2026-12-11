"""Tests für die konfigurierbaren Pfade in ``Config``."""
from pathlib import Path

from mcp_university.config import Config


def test_path_defaults(tmp_path: Path) -> None:
    """Ohne user.yaml gelten die bisherigen Standardpfade.

    Args:
        tmp_path (Path): Temporäres Konfigurationsverzeichnis.

    Returns:
        None
    """
    config = Config(config_dir=tmp_path)
    assert config.profiles_dir == Path(r"D:\Steckbriefe")
    assert config.okf_bundle_dir == Path("D:/PAV/okf")


def test_path_from_yaml_and_env_override(tmp_path: Path, monkeypatch) -> None:
    """user.yaml überschreibt Defaults, Umgebungsvariablen überschreiben user.yaml.

    Args:
        tmp_path (Path): Temporäres Konfigurationsverzeichnis.
        monkeypatch: Pytest-Fixture zum Setzen von Umgebungsvariablen.

    Returns:
        None
    """
    (tmp_path / "user.yaml").write_text(
        "profiles_dir: 'X:/profiles'\ntraining_data_dir: 'X:/train'\n", encoding="utf-8"
    )
    config = Config(config_dir=tmp_path)
    assert config.profiles_dir == Path("X:/profiles")
    assert config.training_data_dir == Path("X:/train")

    monkeypatch.setenv("MCP_UNIVERSITY_PROFILES_DIR", "Y:/env")
    assert config.profiles_dir == Path("Y:/env")
