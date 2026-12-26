"""Tests für Zweitlabels in der klassenbasierten E-Mail-Suche."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from mcp_university.utils.email_search import EmailSearchEngine


def test_secondary_label_matches_class_search(tmp_path: Path) -> None:
    """Findet eine E-Mail auch über ihre manuelle zweite Klasse.

    Args:
        tmp_path: Temporäres Daten- und Konfigurationsverzeichnis.

    Returns:
        None.
    """
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    primary_path = tmp_path / "archive"
    primary_path.mkdir()
    (config_dir / "classifier_paths.yaml").write_text(
        "class_paths:\n  BachelorThesis: '"
        + primary_path.as_posix()
        + "'\n  PraxisProjekt: '"
        + (tmp_path / "practice").as_posix()
        + "'\n",
        encoding="utf-8",
    )
    mail_path = primary_path / "20261226_120000 - Zwei Themen.msg"
    mail_path.write_text("mail", encoding="utf-8")
    stale_path = (
        tmp_path
        / "old_archive"
        / "BachelorThesisOld"
        / "Inbox"
        / mail_path.name
    )
    fake_config = SimpleNamespace(
        config_dir=config_dir,
        data_dir=tmp_path / "data",
        email_label_manifest_path=tmp_path / "data" / "email_label_manifest.json",
        user=SimpleNamespace(emails=["owner@example.org"]),
    )

    with patch("mcp_university.utils.email_search.get_config", return_value=fake_config), patch(
        "mcp_university.utils.email_label_manifest.get_config",
        return_value=fake_config,
    ):
        engine = EmailSearchEngine(cache_file=tmp_path / "data" / "cache.json")
        engine.index = [
            {
                "path": str(stale_path),
                "email_class": "BachelorThesisOld",
                "folder": "Inbox",
                "date": "2026-12-26T12:00:00",
                "from": "student@example.org",
                "from_name": "Student",
                "to": [],
            },
            {
                "path": str(tmp_path / "copy" / mail_path.name),
                "email_class": "BachelorThesis",
                "folder": "Inbox",
                "date": "2026-12-26T12:00:00",
                "from": "student@example.org",
                "from_name": "Student",
                "to": [],
            },
        ]
        engine.label_manifest.set_secondary_label(
            mail_path,
            "BachelorThesis",
            "PraxisProjekt",
            "test",
        )
        with patch.object(engine, "_ensure_index_current"):
            inbox, sent = engine.get_recent_emails_for_class("PraxisProjekt", 50)
            addresses = engine.get_addresses_for_class("PraxisProjekt")
            person_inbox, person_sent = engine.get_emails_for_class_and_address(
                "PraxisProjekt",
                "student@example.org",
            )

    assert sent == []
    assert len(inbox) == 1
    assert inbox[0]["class_match_type"] == "secondary"
    assert inbox[0]["path"] == str(mail_path)
    assert inbox[0]["indexed_path"] == str(stale_path)
    assert inbox[0]["email_class"] == "BachelorThesis"
    assert addresses == [
        {"email": "student@example.org", "name": "Student", "count": 1}
    ]
    assert person_sent == []
    assert len(person_inbox) == 1
    assert person_inbox[0]["path"] == str(mail_path)
