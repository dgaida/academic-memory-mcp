"""Tests for the configuration loading logic."""
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from mcp_university.config import Config, EmbeddingConfig, UserConfig


def test_embedding_config_chunking_defaults_and_overrides() -> None:
    """Test the token chunking defaults and explicit embedding settings.

    Returns:
        None
    """
    defaults = EmbeddingConfig()
    configured = EmbeddingConfig(chunk_size=768, chunk_overlap=96)

    assert defaults.chunk_size == 768
    assert defaults.chunk_overlap == 128
    assert configured.chunk_size == 768
    assert configured.chunk_overlap == 96


def test_embedding_config_rejects_invalid_chunk_overlap() -> None:
    """Test that overlap must remain smaller than the chunk size.

    Returns:
        None
    """
    with pytest.raises(ValidationError, match="chunk_overlap"):
        EmbeddingConfig(chunk_size=100, chunk_overlap=100)

def test_user_config_single_email():
    """Test UserConfig with a single email string."""
    data = {
        "name": "Test User",
        "email": "test@example.com"
    }
    user = UserConfig(**data)
    assert user.name == "Test User"
    assert user.email == "test@example.com"
    assert user.emails == []

def test_user_config_email_list():
    """Test UserConfig with email as a list."""
    data = {
        "name": "Test User",
        "email": ["primary@example.com", "secondary@example.com"]
    }
    user = UserConfig(**data)
    assert user.name == "Test User"
    assert user.email == "primary@example.com"
    assert user.emails == ["primary@example.com", "secondary@example.com"]

def test_user_config_explicit_emails():
    """Test UserConfig with explicit emails list and single email string."""
    data = {
        "name": "Test User",
        "email": "primary@example.com",
        "emails": ["other@example.com"]
    }
    user = UserConfig(**data)
    assert user.name == "Test User"
    assert user.email == "primary@example.com"
    assert user.emails == ["other@example.com"]

def test_user_config_empty_email_list():
    """Test UserConfig with an empty email list."""
    data = {
        "name": "Test User",
        "email": []
    }
    user = UserConfig(**data)
    assert user.email == ""
    assert user.emails == []


def test_config_sync_vba_macros(tmp_path):
    """Test that loading the Config automatically synchronizes ACCOUNT_NAME in VBA .bas files."""
    # Create dummy config files
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()

    # user.yaml with custom email
    user_yaml = cfg_dir / "user.yaml"
    user_yaml.write_text("name: 'Test Agent'\nemail: 'custom.agent@th-koeln.de'", encoding="utf-8")

    # dummy files for others
    (cfg_dir / "folders.yaml").write_text("folders: []", encoding="utf-8")
    (cfg_dir / "ontology.yaml").write_text("node_types: []\nedge_types: []", encoding="utf-8")
    (cfg_dir / "models.yaml").write_text("llm:\n  model: 'gemma'\n", encoding="utf-8")

    # Create dummy outlook_macro dir at the same parent level
    macro_dir = tmp_path / "outlook_macro"
    macro_dir.mkdir()

    bas_file = macro_dir / "DummyExport.bas"
    bas_file.write_text('Private Const ACCOUNT_NAME As String = "daniel.gaida@th-koeln.de"', encoding="utf-8")

    # Load Config with custom config_dir
    with patch("mcp_university.config.load_dotenv"):
        Config(config_dir=cfg_dir)

    # The bas file should have been synchronized!
    updated_content = bas_file.read_text(encoding="utf-8")
    assert 'Private Const ACCOUNT_NAME As String = "custom.agent@th-koeln.de"' in updated_content


def test_config_uses_primary_ollama_when_reachable(tmp_path):
    """Test that primary Ollama settings stay active when the primary URL is reachable."""
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    (cfg_dir / "user.yaml").write_text("name: 'Test'\nemail: 'test@example.com'", encoding="utf-8")
    (cfg_dir / "folders.yaml").write_text("folders: []", encoding="utf-8")
    (cfg_dir / "ontology.yaml").write_text("node_types: []\nedge_types: []", encoding="utf-8")
    (cfg_dir / "models.yaml").write_text(
        "llm:\n"
        "  model: 'gemma4:e4b'\n"
        "  base_url: 'http://192.168.0.132:11434'\n"
        "  fallback_model: 'gemma4:e2b'\n"
        "  fallback_base_url: 'http://localhost:11434'\n",
        encoding="utf-8",
    )

    with patch("mcp_university.config.load_dotenv"), patch(
        "mcp_university.config.LLMConfig.is_primary_available",
        return_value=True,
    ):
        config = Config(config_dir=cfg_dir)

    assert config.llm.model == "gemma4:e4b"
    assert config.llm.base_url == "http://192.168.0.132:11434"


def test_config_loads_cloud_okf_model(tmp_path):
    """Test that the dedicated OKF provider and model are loaded from models.yaml."""
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    (cfg_dir / "user.yaml").write_text("name: 'Test'\nemail: 'test@example.com'", encoding="utf-8")
    (cfg_dir / "folders.yaml").write_text("folders: []", encoding="utf-8")
    (cfg_dir / "ontology.yaml").write_text("node_types: []\nedge_types: []", encoding="utf-8")
    (cfg_dir / "models.yaml").write_text(
        "llm:\n"
        "  model: 'gemma4:e4b'\n"
        "okf:\n"
        "  provider: 'kiconnect'\n"
        "  model: 'openai-gpt-5.6-sol'\n",
        encoding="utf-8",
    )

    with patch("mcp_university.config.load_dotenv"):
        config = Config(config_dir=cfg_dir)

    assert config.okf.provider == "kiconnect"
    assert config.okf.model == "openai-gpt-5.6-sol"
    assert config.okf.fallback_model == "gemma4:31b-it"
    assert config.okf.base_url is None
    assert config.okf.temperature == 1.0
    assert config.okf.max_tokens == 8192
    assert config.okf.invalid_response_retries == 1


def test_config_supports_local_okf_model(tmp_path):
    """Test that OKF extraction can be switched to a local Ollama model."""
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    (cfg_dir / "user.yaml").write_text("name: 'Test'\nemail: 'test@example.com'", encoding="utf-8")
    (cfg_dir / "folders.yaml").write_text("folders: []", encoding="utf-8")
    (cfg_dir / "ontology.yaml").write_text("node_types: []\nedge_types: []", encoding="utf-8")
    (cfg_dir / "models.yaml").write_text(
        "llm:\n"
        "  model: 'gemma4:e4b'\n"
        "okf:\n"
        "  provider: 'ollama'\n"
        "  model: 'gemma4:e2b'\n"
        "  base_url: 'http://localhost:11434'\n",
        encoding="utf-8",
    )

    with patch("mcp_university.config.load_dotenv"):
        config = Config(config_dir=cfg_dir)

    assert config.okf.provider == "ollama"
    assert config.okf.model == "gemma4:e2b"
    assert config.okf.base_url == "http://localhost:11434"


def test_config_uses_local_ollama_fallback_when_primary_unreachable(tmp_path):
    """Test that local Ollama settings are used when the primary URL is unreachable."""
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    (cfg_dir / "user.yaml").write_text("name: 'Test'\nemail: 'test@example.com'", encoding="utf-8")
    (cfg_dir / "folders.yaml").write_text("folders: []", encoding="utf-8")
    (cfg_dir / "ontology.yaml").write_text("node_types: []\nedge_types: []", encoding="utf-8")
    (cfg_dir / "models.yaml").write_text(
        "llm:\n"
        "  model: 'gemma4:e4b'\n"
        "  base_url: 'http://192.168.0.132:11434'\n"
        "  fallback_model: 'gemma4:e2b'\n"
        "  fallback_base_url: 'http://localhost:11434'\n",
        encoding="utf-8",
    )

    with patch("mcp_university.config.load_dotenv"), patch(
        "mcp_university.config.LLMConfig.is_primary_available",
        return_value=False,
    ):
        config = Config(config_dir=cfg_dir)

    assert config.llm.model == "gemma4:e2b"
    assert config.llm.base_url == "http://localhost:11434"


def test_config_supports_legacy_ollama_fallback_keys(tmp_path):
    """Test that model2/base_url2 continue to work as legacy fallback keys."""
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    (cfg_dir / "user.yaml").write_text("name: 'Test'\nemail: 'test@example.com'", encoding="utf-8")
    (cfg_dir / "folders.yaml").write_text("folders: []", encoding="utf-8")
    (cfg_dir / "ontology.yaml").write_text("node_types: []\nedge_types: []", encoding="utf-8")
    (cfg_dir / "models.yaml").write_text(
        "llm:\n"
        "  model: 'gemma4:e4b'\n"
        "  base_url: 'http://192.168.0.132:11434'\n"
        "  model2: 'gemma4:e2b'\n"
        "  base_url2: 'http://localhost:11434'\n",
        encoding="utf-8",
    )

    with patch("mcp_university.config.load_dotenv"), patch(
        "mcp_university.config.LLMConfig.is_primary_available",
        return_value=False,
    ):
        config = Config(config_dir=cfg_dir)

    assert config.llm.model == "gemma4:e2b"
    assert config.llm.base_url == "http://localhost:11434"
