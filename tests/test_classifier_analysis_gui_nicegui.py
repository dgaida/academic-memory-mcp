"""Tests für Hilfsfunktionen der NiceGUI-Klassifikatoranalyse."""

from pathlib import Path
from unittest.mock import MagicMock, patch

from scripts.classifier_analysis_gui_nicegui import (
    build_analysis_table_row,
    open_email_in_explorer,
    select_initial_secondary_label,
)


def test_analysis_table_row_contains_secondary_label() -> None:
    """Zeigt ein im Manifest vorhandenes Zweitlabel in der Tabellenzeile.

    Returns:
        None.
    """
    manifest = MagicMock()
    manifest.get_secondary_label.return_value = "PraxisProjekt"
    row = {
        "file_path": "D:/Mails/mail.msg",
        "confidence": 0.875,
        "correct": False,
    }

    table_row = build_analysis_table_row(row, manifest)

    assert table_row["secondary_label"] == "PraxisProjekt"
    assert table_row["confidence_display"] == "87.50%"
    assert table_row["result"] == "Falsch"


def test_analysis_table_row_uses_empty_cell_without_secondary_label() -> None:
    """Erzeugt ohne Manifestzuordnung eine leere Zweitlabel-Zelle.

    Returns:
        None.
    """
    manifest = MagicMock()
    manifest.get_secondary_label.return_value = None
    row = {
        "file_path": "D:/Mails/mail.msg",
        "confidence": 1.0,
        "correct": True,
    }

    table_row = build_analysis_table_row(row, manifest)

    assert table_row["secondary_label"] == ""


def test_predicted_class_is_preselected_as_secondary_label() -> None:
    """Bevorzugt die Modellvorhersage gegenüber einem gespeicherten Zweitlabel.

    Returns:
        None.
    """
    selected_label = select_initial_secondary_label(
        "PraxisProjekt",
        "InformatikProjekt",
        ["InformatikProjekt", "PraxisProjekt"],
    )

    assert selected_label == "PraxisProjekt"


def test_existing_secondary_label_is_fallback_for_correct_prediction() -> None:
    """Behält das gespeicherte Label, wenn die Vorhersage nicht auswählbar ist.

    Returns:
        None.
    """
    selected_label = select_initial_secondary_label(
        "BachelorThesis",
        "PraxisProjekt",
        ["PraxisProjekt"],
    )

    assert selected_label == "PraxisProjekt"


def test_open_email_in_explorer_selects_file_on_windows(tmp_path: Path) -> None:
    """Öffnet den Windows Explorer mit Auswahl der analysierten E-Mail.

    Args:
        tmp_path: Temporäres Verzeichnis für die E-Mail-Testdatei.

    Returns:
        None.
    """
    mail_path = tmp_path / "20261226_120000 - Zwei Themen.msg"
    mail_path.write_text("mail", encoding="utf-8")

    with patch(
        "scripts.classifier_analysis_gui_nicegui.platform.system",
        return_value="Windows",
    ), patch(
        "scripts.classifier_analysis_gui_nicegui.subprocess.run"
    ) as run_mock:
        open_email_in_explorer(str(mail_path))

    run_mock.assert_called_once_with(
        ["explorer", "/select,", str(mail_path.resolve())],
        check=False,
    )


def test_open_email_in_explorer_reports_missing_file(tmp_path: Path) -> None:
    """Meldet einen fehlenden Dateipfad, ohne den Explorer zu starten.

    Args:
        tmp_path: Temporäres Verzeichnis ohne E-Mail-Testdatei.

    Returns:
        None.
    """
    missing_path = tmp_path / "missing.msg"

    with patch(
        "scripts.classifier_analysis_gui_nicegui.ui.notify"
    ) as notify_mock, patch(
        "scripts.classifier_analysis_gui_nicegui.subprocess.run"
    ) as run_mock:
        open_email_in_explorer(str(missing_path))

    notify_mock.assert_called_once_with(
        f"Datei nicht gefunden: {missing_path}",
        type="negative",
    )
    run_mock.assert_not_called()
