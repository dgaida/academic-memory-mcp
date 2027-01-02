"""Tests für Interaktionen der Academic-Memory-Arbeitszentrale."""

import logging

from scripts.academic_memory_dashboard import configure_dashboard_logging


def test_configure_dashboard_logging_writes_log(tmp_path):
    """Schreibt Arbeitszentralen-Logs in eine persistente Datei.

    Args:
        tmp_path: Temporäres Logverzeichnis.

    Returns:
        None: Der Logeintrag wird geprüft.
    """
    log_path = configure_dashboard_logging(tmp_path)
    logging.getLogger("academic_memory_dashboard").info("Arbeitszentrale-Testeintrag")
    for handler in logging.getLogger().handlers:
        handler.flush()

    assert log_path == tmp_path / "academic-memory-dashboard.log"
    assert "Arbeitszentrale-Testeintrag" in log_path.read_text(encoding="utf-8")

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from scripts.academic_memory_dashboard import AcademicMemoryDashboard


@pytest.mark.asyncio
async def test_email_draft_is_created_when_outlook_is_open() -> None:
    """Prüft die Outlook-Übergabe von Betreff, An, CC und Nachrichtentext.

    Returns:
        None.
    """
    dashboard = AcademicMemoryDashboard.__new__(AcademicMemoryDashboard)
    dashboard.subject_input = MagicMock(value="Projektstatus")
    dashboard.to_select = MagicMock(value=["Max <max@example.org>"])
    dashboard.cc_select = MagicMock(value=["cc@example.org"])

    with (
        patch(
            "scripts.academic_memory_dashboard.run.io_bound",
            new=AsyncMock(side_effect=[True, True]),
        ) as io_bound,
        patch("scripts.academic_memory_dashboard.ui.notify") as notify,
    ):
        await dashboard.create_email_draft("Nachricht")

    assert io_bound.await_count == 2
    assert io_bound.await_args_list[1].args[1:] == (
        "Projektstatus",
        "Nachricht",
        "Max <max@example.org>",
        ["cc@example.org"],
    )
    notify.assert_called_with("Der Entwurf wurde direkt in Outlook geöffnet.", type="positive")


@pytest.mark.asyncio
async def test_email_draft_is_skipped_when_outlook_is_closed() -> None:
    """Prüft, dass ein geschlossenes Outlook nicht automatisch gestartet wird.

    Returns:
        None.
    """
    dashboard = AcademicMemoryDashboard.__new__(AcademicMemoryDashboard)

    with (
        patch(
            "scripts.academic_memory_dashboard.run.io_bound",
            new=AsyncMock(return_value=False),
        ) as io_bound,
        patch("scripts.academic_memory_dashboard.ui.notify") as notify,
    ):
        await dashboard.create_email_draft("Nachricht")

    assert io_bound.await_count == 1
    notify.assert_called_with(
        "Outlook ist nicht geöffnet. Der E-Mail-Text bleibt zum Kopieren verfügbar.",
        type="warning",
    )


def test_shutdown_stops_nicegui_application() -> None:
    """Prüft das kontrollierte Beenden über die Kopfzeile.

    Returns:
        None.
    """
    with (
        patch("scripts.academic_memory_dashboard.ui.notify"),
        patch("scripts.academic_memory_dashboard.app.shutdown") as shutdown,
    ):
        AcademicMemoryDashboard.shutdown()

    shutdown.assert_called_once_with()


def test_tag_opens_cluster_with_most_occurrences() -> None:
    """Prüft die Clusterwahl anhand der tatsächlichen Tag-Häufigkeit.

    Returns:
        None.
    """
    dashboard = AcademicMemoryDashboard.__new__(AcademicMemoryDashboard)
    dashboard.class_paths = {"Klasse A": MagicMock(), "Klasse B": MagicMock()}
    dashboard.class_to_cluster = {"Klasse A": "Cluster A", "Klasse B": "Cluster B"}
    dashboard.clusters = [{"name": "Cluster A"}, {"name": "Cluster B"}]
    dashboard.tag_store = MagicMock()
    dashboard.tag_store.get_emails_for_class.side_effect = lambda email_class: {
        "Klasse A": [{"tags": ["Prüfung"]}],
        "Klasse B": [{"tags": ["Prüfung"]}, {"tags": ["Prüfung"]}],
    }[email_class]
    dashboard.open_cluster_view = MagicMock()

    dashboard.open_tag_view("Prüfung")

    assert dashboard.selected_tags == {"Prüfung"}
    dashboard.open_cluster_view.assert_called_once_with("Cluster B")


def test_tree_double_click_opens_selected_path() -> None:
    """Prüft das Öffnen des zuvor ausgewählten Baumknotens per Doppelklick.

    Returns:
        None.
    """
    dashboard = AcademicMemoryDashboard.__new__(AcademicMemoryDashboard)
    dashboard.selected_tree_path = "D:/Dokumente/Test.pdf"
    dashboard.open_path = MagicMock()

    dashboard.open_tree_item(MagicMock(value=None, sender=MagicMock(selected=None)))

    dashboard.open_path.assert_called_once_with("D:/Dokumente/Test.pdf")


def test_selected_folder_opens_in_explorer(tmp_path: Path) -> None:
    """Öffnet über den neuen Button ausschließlich einen ausgewählten Ordner."""
    dashboard = AcademicMemoryDashboard.__new__(AcademicMemoryDashboard)
    dashboard.selected_tree_path = str(tmp_path)
    dashboard.open_path = MagicMock()

    dashboard.open_selected_folder()

    dashboard.open_path.assert_called_once_with(str(tmp_path))


def test_context_hint_describes_selected_class_and_mail_search() -> None:
    """Prüft den transparenten Kontexthinweis nach Auswahl einer Klasse.

    Returns:
        None.
    """
    dashboard = AcademicMemoryDashboard.__new__(AcademicMemoryDashboard)
    dashboard.cluster_select = MagicMock(value="Prüfungen")
    dashboard.message_class_select = MagicMock(value="PAV_Divers")
    dashboard.context_info_label = MagicMock()
    dashboard.cluster_by_name = {"Prüfungen": {"classes": ["PAV_Divers"]}}

    dashboard.update_context_info()

    dashboard.context_info_label.set_text.assert_called_once_with(
        "Kontext: lokale Zusammenfassungen aus Klasse „PAV_Divers“; "
        "zusätzlich wird nach den relevantesten E-Mails gesucht."
    )


def test_appointment_opens_reused_detail_view() -> None:
    """Prüft die Einbettung der bestehenden Termin-/Steckbriefansicht.

    Returns:
        None.
    """
    dashboard = AcademicMemoryDashboard.__new__(AcademicMemoryDashboard)
    dashboard.main_container = MagicMock()
    dashboard.show_home = MagicMock()
    appointment = {"subject": "Kolloquium", "participant": "Person <p@example.org>"}

    with patch("scripts.academic_memory_dashboard.EmailClassApp") as app_class:
        dashboard.open_appointment_view(appointment)

    app_class.return_value.build_appointment_detail_view.assert_called_once_with(
        appointment,
        dashboard.show_home,
    )


def test_free_recipient_validation_accepts_email_but_rejects_plain_text() -> None:
    """Akzeptiert freie gültige Adressen, ohne beliebigen Text zuzulassen."""
    assert AcademicMemoryDashboard.validate_recipient_values(
        ["bekannt@example.org", "Name <frei@example.net>"]
    ) is None
    assert AcademicMemoryDashboard.validate_recipient_values(["keine Adresse"]) == (
        "Ungültige E-Mail-Adresse: keine Adresse"
    )


def test_dashboard_uses_cluster_tag_file_from_cache(tmp_path: Path) -> None:
    """Ermittelt die Cluster-Vorschlagsdatei ohne Klassen-Dropdown im Cache."""
    dashboard = AcademicMemoryDashboard.__new__(AcademicMemoryDashboard)
    dashboard.config = MagicMock(data_dir=tmp_path)

    suggestions_path = dashboard._tag_suggestions_path("Lehre & Curriculum")

    assert suggestions_path.parent == tmp_path / "cache"
    assert suggestions_path.name.endswith(".tags_suggestions.md")
