"""Tests für die Datum- und Anrede-Aktualisierung von Personen-Steckbriefen."""

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from mcp_university.summarizer.profiler import PersonProfiler


@pytest.fixture
def mock_store():
    """Erstellt einen gemockten MetadataStore.

    Returns:
        MagicMock: Gemockter MetadataStore.
    """
    return MagicMock()


@pytest.fixture
def mock_profile_store():
    """Erstellt einen gemockten ProfileStore.

    Returns:
        MagicMock: Gemockter ProfileStore.
    """
    return MagicMock()


@pytest.fixture
def profiler(mock_store, mock_profile_store, tmp_path):
    """Erstellt einen PersonProfiler mit gemockten Abhängigkeiten.

    Args:
        mock_store: Gemockter MetadataStore.
        mock_profile_store: Gemockter ProfileStore.
        tmp_path: Temporäres Testverzeichnis.

    Returns:
        PersonProfiler: Initialisierter Test-Profiler.
    """
    with patch("mcp_university.summarizer.profiler.MetadataStore", return_value=mock_store):
        with patch("mcp_university.summarizer.profiler.ProfileStore", return_value=mock_profile_store):
            with patch("mcp_university.summarizer.profiler.LLMClientWrapper") as mock_llm:
                with patch("mcp_university.summarizer.profiler.MailParser"):
                    test_profiler = PersonProfiler(storage_path=tmp_path)
                    test_profiler.llm = mock_llm.return_value
                    yield test_profiler


def test_update_profile_filters_by_date(profiler, mock_profile_store, tmp_path):
    """Testet, ob nur E-Mails verwendet werden, die neuer als die Steckbrief-Datei sind.

    Args:
        profiler: Test-Profiler mit gemockten Abhängigkeiten.
        mock_profile_store: Gemockter ProfileStore.
        tmp_path: Temporäres Testverzeichnis.
    """
    email = "test@example.com"
    profile_file = tmp_path / f"{email}.md"

    # Steckbrief erstellen und mtime auf vor 1 Stunde setzen
    profile_file.write_text("# Alter Steckbrief\n- Bevorzugte Anrede: Sie", encoding="utf-8")
    one_hour_ago = datetime.now(timezone.utc) - timedelta(hours=1)
    os.utime(profile_file, (one_hour_ago.timestamp(), one_hour_ago.timestamp()))

    # Mock E-Mails: eine alt, eine neu
    old_date = one_hour_ago - timedelta(minutes=30)
    new_date = one_hour_ago + timedelta(minutes=30)

    all_emails = [
        {
            "path": Path("old.msg"),
            "date": old_date,
            "details": {"date": old_date, "subject": "Alt", "body": "Alter Inhalt"},
        },
        {
            "path": Path("new.msg"),
            "date": new_date,
            "details": {"date": new_date, "subject": "Neu", "body": "Neuer Inhalt"},
        },
    ]

    with patch.object(profiler, "find_emails_for_address", return_value=all_emails):
        mock_profile_store.get_processed_filenames.return_value = set()
        profiler.llm.chat.return_value = {"message": {"content": "# Aktualisierter Steckbrief"}}

        with patch.object(profiler, "_get_knowledge_graph_context", return_value=""):
            with patch.object(profiler, "_get_sources_text", return_value=""):
                with patch.object(profiler, "_determine_honorific", return_value="Sie"):
                    profiler.update_profile(email)

    # Prüfen, was an das LLM gesendet wurde
    calls = profiler.llm.chat.call_args_list
    prompt = calls[0][0][0][0]["content"]

    assert "Neuer Inhalt" in prompt
    assert "Alter Inhalt" not in prompt


def test_update_profile_corrects_outdated_honorific_without_new_mail(profiler, mock_profile_store, tmp_path):
    """Testet, ob eine veraltete Steckbrief-Anrede auch ohne neue Mail korrigiert wird.

    Args:
        profiler: Test-Profiler mit gemockten Abhängigkeiten.
        mock_profile_store: Gemockter ProfileStore.
        tmp_path: Temporäres Testverzeichnis.
    """
    email = "test@example.com"
    profile_file = tmp_path / f"{email}.md"
    existing_profile = "# Test\n- Rolle: Studierender\n- Bevorzugte Anrede: Sie\n\n## Quellen\n- Ordner: /data/test\n"
    profile_file.write_text(existing_profile, encoding="utf-8")
    now = datetime.now(timezone.utc)
    os.utime(profile_file, (now.timestamp(), now.timestamp()))

    old_email_date = now - timedelta(days=1)
    all_emails = [
        {
            "path": Path("old.msg"),
            "date": old_email_date,
            "details": {
                "date": old_email_date,
                "subject": "Direkte Mail",
                "body": "Hallo Daniel, kannst du mir helfen?",
            },
        }
    ]

    with patch.object(profiler, "find_emails_for_address", return_value=all_emails):
        mock_profile_store.get_processed_filenames.return_value = set()
        with patch.object(profiler, "_determine_honorific", return_value="Du"):
            updated_profile = profiler.update_profile(email)

    assert "Bevorzugte Anrede: Du" in updated_profile
    assert "Bevorzugte Anrede: Sie" not in updated_profile
    assert "## Quellen" in updated_profile
    assert "- Ordner: /data/test" in updated_profile
    profiler.llm.chat.assert_not_called()


def test_set_honorific_preference_adds_missing_entry(profiler):
    """Testet, ob eine fehlende bevorzugte Anrede ergänzt wird.

    Args:
        profiler: Test-Profiler mit gemockten Abhängigkeiten.
    """
    profile = "# Test\n- Geschlecht: Herr\n- Rolle: Studierender"

    updated_profile = profiler._set_honorific_preference(profile, "Du")

    assert "- Geschlecht: Herr\n- Bevorzugte Anrede: Du" in updated_profile
