"""Tests für das zentrale Manifest manueller E-Mail-Zweitlabels."""

import json
from pathlib import Path

import pytest

from mcp_university.utils.email_label_manifest import (
    EmailLabelManifest,
    email_filename_id,
)


def test_filename_id_ignores_directory(tmp_path: Path) -> None:
    """Verwendet ausschließlich den unveränderten Dateinamen für die ID.

    Args:
        tmp_path: Temporäres Testverzeichnis.

    Returns:
        None.
    """
    file_name = "20261226_120000 - Zwei Themen.msg"
    assert email_filename_id(tmp_path / "A" / file_name) == email_filename_id(
        tmp_path / "B" / file_name
    )


def test_manifest_sets_reads_and_removes_secondary_label(tmp_path: Path) -> None:
    """Speichert, liest und entfernt eine manuelle Zweitzuordnung.

    Args:
        tmp_path: Temporäres Testverzeichnis.

    Returns:
        None.
    """
    manifest_path = tmp_path / "labels.json"
    mail_path = tmp_path / "20261226_120000 - Zwei Themen.msg"
    manifest = EmailLabelManifest(manifest_path)

    manifest.set_secondary_label(
        mail_path,
        "BachelorThesis",
        "PraxisProjekt",
        "test",
        "Inbox",
        "train",
    )

    assert manifest.get_secondary_label(mail_path) == "PraxisProjekt"
    stored = json.loads(manifest_path.read_text(encoding="utf-8"))
    entry = stored["emails"][email_filename_id(mail_path)]
    assert entry["labels"] == ["BachelorThesis", "PraxisProjekt"]
    assert entry["dataset_split"] == "train"

    manifest.set_secondary_label(mail_path, "BachelorThesis", None, "test")
    assert manifest.get_entry(mail_path) is None


def test_manifest_rejects_identical_labels(tmp_path: Path) -> None:
    """Verhindert ein Zweitlabel, das der Hauptklasse entspricht.

    Args:
        tmp_path: Temporäres Testverzeichnis.

    Returns:
        None.
    """
    manifest = EmailLabelManifest(tmp_path / "labels.json")

    with pytest.raises(ValueError, match="unterschiedlich"):
        manifest.set_secondary_label(
            tmp_path / "mail.msg",
            "BachelorThesis",
            "BachelorThesis",
            "test",
        )


def test_manifest_updates_location_and_swaps_primary_label(tmp_path: Path) -> None:
    """Behält das Zweitlabel bei Pfad- und Hauptklassenänderungen konsistent.

    Args:
        tmp_path: Temporäres Testverzeichnis.

    Returns:
        None.
    """
    old_path = tmp_path / "test" / "20261226_120000 - Zwei Themen.msg"
    new_path = tmp_path / "train" / old_path.name
    manifest = EmailLabelManifest(tmp_path / "labels.json")
    manifest.set_secondary_label(
        old_path,
        "BachelorThesis",
        "PraxisProjekt",
        "test",
        dataset_split="test",
    )

    manifest.update_location(
        old_path,
        new_path,
        primary_label="PraxisProjekt",
        dataset_split="train",
    )

    entry = manifest.get_entry(new_path)
    assert entry is not None
    assert entry["primary_label"] == "PraxisProjekt"
    assert entry["secondary_label"] == "BachelorThesis"
    assert entry["dataset_split"] == "train"
    assert entry["last_known_path"] == str(new_path)
