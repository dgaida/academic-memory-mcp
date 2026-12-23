"""Tests für die Erzeugung synthetischer E-Mail-Klassen."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from scripts.generate_email_class_gui_nicegui import load_email_classes
from mcp_university.utils.synthetic_email_generator import (
    SyntheticEmailGenerator,
    parse_generated_emails,
    sanitize_path_component,
)


class FakeAnonymizer:
    """Minimaler Anonymisierer für isolierte Generatortests."""

    def anonymize(self, text: str, *args: str) -> str:
        """Gibt Testtext unverändert zurück."""
        return text

    def deanonymize_text(self, text: str) -> str:
        """Gibt Modelltext unverändert zurück."""
        return text


def create_config(tmp_path: Path) -> SimpleNamespace:
    """Erstellt eine minimale Generator-Konfiguration."""
    return SimpleNamespace(
        config_dir=tmp_path,
        user=SimpleNamespace(name="Daniel Gaida", email="daniel.gaida@th-koeln.de"),
        okf=SimpleNamespace(
            provider="kiconnect",
            model="cloud-model",
            base_url=None,
            temperature=1,
            max_tokens=8192,
        ),
    )


def test_parse_generated_emails_and_sanitize() -> None:
    """Prüft JSON-Codeblöcke, Anzahl und Windows-Dateinamen."""
    response = '```json\n{"emails":[{"subject":"Frage: A/B?","body":"Text"}]}\n```'
    assert parse_generated_emails(response, 1)[0]["subject"] == "Frage: A/B?"
    assert sanitize_path_component("Frage: A/B?", "Fallback") == "Frage_ A_B_"
    with pytest.raises(ValueError, match="genau 2"):
        parse_generated_emails(response, 2)


def test_load_email_classes_from_yaml(tmp_path: Path) -> None:
    """Prüft das sortierte Dropdown aus der vorhandenen YAML-Konfiguration."""
    (tmp_path / "classifier_paths.yaml").write_text(
        "class_paths:\n  Zeta: D:/Zeta\n  Alpha: D:/Alpha\n",
        encoding="utf-8",
    )

    assert load_email_classes(tmp_path) == ["Alpha", "Zeta"]


def test_load_email_classes_rejects_missing_configuration(tmp_path: Path) -> None:
    """Prüft eine verständliche Fehlermeldung bei fehlender Konfiguration."""
    with pytest.raises(FileNotFoundError, match="classifier_paths.yaml"):
        load_email_classes(tmp_path)


def test_generate_both_directions_creates_expected_structure(tmp_path: Path) -> None:
    """Prüft k E-Mails je Richtung, MSG-Format und Zielordner."""
    client = MagicMock()
    client.chat_completion.side_effect = [
        json.dumps({"emails": [
            {"subject": "Eingang 1", "body": "Hallo"},
            {"subject": "Eingang 2", "body": "Guten Tag"},
        ]}),
        json.dumps({"emails": [
            {"subject": "Ausgang 1", "body": "Antwort"},
            {"subject": "Ausgang 2", "body": "Weitere Antwort"},
        ]}),
    ]
    outlook = MagicMock()
    mail_items = [MagicMock() for _ in range(4)]
    outlook.CreateItem.side_effect = mail_items
    generator = SyntheticEmailGenerator(
        config=create_config(tmp_path),
        client=client,
        anonymizer=FakeAnonymizer(),
        outlook_factory=lambda: outlook,
    )

    saved_paths = generator.generate_and_save(
        "Praxis/Projekt",
        "Abgabe",
        "Max Mustermann",
        "max.mustermann@smail.th-koeln.de",
        2,
        ["Inbox", "SentItems"],
        tmp_path,
    )

    assert len(saved_paths) == 4
    assert all(path.suffix == ".msg" for path in saved_paths)
    assert saved_paths[0].parent == tmp_path / "Praxis_Projekt" / "Max Mustermann" / "Inbox"
    assert saved_paths[2].parent == tmp_path / "Praxis_Projekt" / "Max Mustermann" / "SentItems"
    assert mail_items[0].SentOnBehalfOfName == "max.mustermann@smail.th-koeln.de"
    assert mail_items[2].To == "max.mustermann@smail.th-koeln.de"
    assert all(item.SaveAs.call_args.args[1] == 3 for item in mail_items)


def test_invalid_generation_inputs(tmp_path: Path) -> None:
    """Prüft Grenzen für k, Richtung und E-Mail-Adresse."""
    generator = SyntheticEmailGenerator(
        config=create_config(tmp_path),
        client=MagicMock(),
        anonymizer=FakeAnonymizer(),
        outlook_factory=MagicMock(),
    )
    with pytest.raises(ValueError, match="zwischen 1 und 5"):
        generator.generate_and_save("Klasse", "Thema", "Name", "mail@example.org", 6, ["Inbox"], tmp_path)
    with pytest.raises(ValueError, match="Richtung"):
        generator.generate_and_save("Klasse", "Thema", "Name", "mail@example.org", 1, [], tmp_path)
    with pytest.raises(ValueError, match="ungültig"):
        generator.generate_and_save("Klasse", "Thema", "Name", "keine-mail", 1, ["Inbox"], tmp_path)
