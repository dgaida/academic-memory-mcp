"""Tests für Zustandsübergänge der NiceGUI-E-Mail-Verarbeitung."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from scripts.process_sorted_emails_nicegui import (
    SortedEmailNiceGUI,
    request_shutdown,
    run_nicegui_gui,
)


def _application(tmp_path: Path) -> SortedEmailNiceGUI:
    """Erzeugt eine minimale NiceGUI-Anwendung für Zustandstests.

    Args:
        tmp_path: Temporäres Quellverzeichnis.

    Returns:
        SortedEmailNiceGUI: Testanwendung mit gemocktem Controller.
    """
    controller = MagicMock()
    controller.class_paths = {"Other": str(tmp_path)}
    controller.ACTION_OPTIONS = ["1) Antwort schreiben.", "2) E-Mail nur archivieren."]
    with patch("scripts.process_sorted_emails_nicegui.get_config") as get_config_mock:
        get_config_mock.return_value.data_dir = tmp_path
        return SortedEmailNiceGUI(controller, tmp_path)


@pytest.mark.asyncio
async def test_move_selected_removes_mail_before_preparation(tmp_path: Path) -> None:
    """Verschiebt eine Auswahl sofort und bereitet sie erst danach auf.

    Args:
        tmp_path: Temporäres Verzeichnis mit Testmail.

    Returns:
        None
    """
    application = _application(tmp_path)
    mail_path = tmp_path / "selected.msg"
    mail_path.write_text("mail", encoding="utf-8")
    selected_mail = {
        "path": str(mail_path),
        "lastname": "Muster",
        "class": "Other",
        "selected": True,
    }
    application.overview_mails = [selected_mail]
    observed_states = []

    async def prepare(mail: dict) -> None:
        """Erfasst den Zustand beim Start der langsamen Vorbereitung."""
        observed_states.append(
            (
                mail not in application.overview_mails,
                mail in application.detail_mails,
            )
        )

    application._prepare_mail = prepare
    application.render_overview.refresh = MagicMock()
    application.render_details.refresh = MagicMock()
    application._status = MagicMock()

    await application.move_selected()

    assert application.overview_mails == []
    assert application.detail_mails == [selected_mail]
    assert observed_states == [(True, True)]


@pytest.mark.asyncio
async def test_archive_remaining_excludes_detail_paths(tmp_path: Path) -> None:
    """Archiviert keine Mail, die bereits für Tab 2 reserviert ist.

    Args:
        tmp_path: Temporäres Verzeichnis mit Testmails.

    Returns:
        None
    """
    application = _application(tmp_path)
    detail_path = tmp_path / "detail.msg"
    remaining_path = tmp_path / "remaining.msg"
    detail_path.write_text("detail", encoding="utf-8")
    remaining_path.write_text("remaining", encoding="utf-8")
    application.detail_mails = [{"path": str(detail_path)}]
    application.overview_mails = [
        {"path": str(detail_path), "class": "Other"},
        {"path": str(remaining_path), "class": "Other"},
    ]
    application.controller.relocate_emails.return_value = []
    application.render_overview.refresh = MagicMock()
    application._status = MagicMock()

    await application.archive_remaining()

    changes = application.controller.relocate_emails.call_args.args[0]
    assert [Path(change["path"]).name for change in changes] == ["remaining.msg"]


def test_action_fields_follow_selected_action(tmp_path: Path) -> None:
    """Zeigt Regieanweisungen und Skill-Auswahl nur für passende Aktionen.

    Args:
        tmp_path: Temporäres Konfigurationsverzeichnis.

    Returns:
        None
    """
    application = _application(tmp_path)
    mail = {}
    instruction_container = MagicMock()
    skill_container = MagicMock()

    application._update_action_fields(
        SimpleNamespace(args={"value": "1) Antwort schreiben."}),
        mail,
        instruction_container,
        skill_container,
    )
    instruction_container.set_visibility.assert_called_with(True)
    skill_container.set_visibility.assert_called_with(False)

    application._update_action_fields(
        SimpleNamespace(args=[{"modelValue": "5) Nutze Skill"}]),
        mail,
        instruction_container,
        skill_container,
    )
    instruction_container.set_visibility.assert_called_with(False)
    skill_container.set_visibility.assert_called_with(True)
    assert mail["selected_action"] == "5) Nutze Skill"


def test_skill_action_has_requested_number(tmp_path: Path) -> None:
    """Führt die Skill-Aktion mit der sichtbaren Nummer fünf auf.

    Args:
        tmp_path: Temporäres Konfigurationsverzeichnis.

    Returns:
        None
    """
    application = _application(tmp_path)

    assert application.action_choices[-1] == "5) Nutze Skill"


def test_primary_label_clears_identical_secondary_label(tmp_path: Path) -> None:
    """Entfernt ein Zweitlabel, wenn es zur neuen Hauptklasse wird.

    Args:
        tmp_path: Temporäres Konfigurationsverzeichnis.

    Returns:
        None.
    """
    application = _application(tmp_path)
    mail = {"secondary_label": "Other"}

    with patch("scripts.process_sorted_emails_nicegui.ui.notify") as notify_mock:
        application._update_primary_label("Other", mail)

    assert mail["new_class"] == "Other"
    assert mail["secondary_label"] is None
    notify_mock.assert_called_once()


def test_request_shutdown_stops_nicegui_server() -> None:
    """Fährt NiceGUI über den Beenden-Handler kontrolliert herunter.

    Returns:
        None
    """
    with patch("scripts.process_sorted_emails_nicegui.ui.notify"), patch(
        "scripts.process_sorted_emails_nicegui.app.shutdown"
    ) as shutdown_mock:
        request_shutdown()

    shutdown_mock.assert_called_once_with()


def test_run_nicegui_gui_suppresses_keyboard_interrupt(tmp_path: Path) -> None:
    """Behandelt einen Benutzerabbruch des NiceGUI-Servers ohne Traceback.

    Args:
        tmp_path: Temporäres Quellverzeichnis.

    Returns:
        None
    """
    controller = MagicMock()
    with patch(
        "scripts.process_sorted_emails_nicegui.SortedEmailNiceGUI"
    ), patch(
        "scripts.process_sorted_emails_nicegui.app.add_static_files"
    ), patch(
        "scripts.process_sorted_emails_nicegui.ui.run",
        side_effect=KeyboardInterrupt,
    ):
        run_nicegui_gui(controller, tmp_path)


def test_action_resolution_accepts_number_and_legacy_skill(tmp_path: Path) -> None:
    """Löst abweichende Texte anhand der Aktionsnummer und alte Skill-Werte auf.

    Args:
        tmp_path: Temporäres Konfigurationsverzeichnis.

    Returns:
        None
    """
    application = _application(tmp_path)

    assert application._resolve_action("1) abweichender Text") == "1) Antwort schreiben."
    assert application._resolve_action("Nutze Skill") == "5) Nutze Skill"
    assert application._resolve_action({"value": "2) E-Mail nur archivieren."}) == (
        "2) E-Mail nur archivieren."
    )


@pytest.mark.asyncio
async def test_invalid_action_does_not_relocate_mail(tmp_path: Path) -> None:
    """Bricht bei ungültiger Aktion vor jeder Dateioperation ab.

    Args:
        tmp_path: Temporäres Verzeichnis mit Testmail.

    Returns:
        None
    """
    application = _application(tmp_path)
    mail_path = tmp_path / "invalid-action.msg"
    mail_path.write_text("mail", encoding="utf-8")
    mail = {
        "path": str(mail_path),
        "lastname": "Muster",
        "class": "Other",
        "selected_action": {"unexpected": "payload"},
        "suggested_action": None,
    }
    application._status = MagicMock()

    await application.process_mail(mail)

    application.controller.relocate_emails.assert_not_called()
    assert mail_path.exists()
    application._status.assert_called_once()
    assert application._status.call_args.kwargs["negative"] is True


@pytest.mark.asyncio
async def test_processed_mail_uses_new_path_and_is_marked_completed(
    tmp_path: Path,
) -> None:
    """Übernimmt nach erfolgreicher Verarbeitung den neuen Archivpfad.

    Args:
        tmp_path: Temporäres Verzeichnis mit Quell- und Archivmail.

    Returns:
        None
    """
    application = _application(tmp_path)
    source_path = tmp_path / "source.msg"
    archive_path = tmp_path / "archive" / "source.msg"
    source_path.write_text("mail", encoding="utf-8")
    mail = {
        "path": str(source_path),
        "lastname": "Muster",
        "class": "Other",
        "folder": "Inbox",
        "selected_action": "1) Antwort schreiben.",
    }

    def relocate(changes: list[dict]) -> list[str]:
        """Simuliert das Verschieben und ergänzt den Controller-Rückgabepfad."""
        archive_path.parent.mkdir()
        source_path.replace(archive_path)
        changes[0]["new_path"] = archive_path
        return []

    application.controller.relocate_emails.side_effect = relocate
    application.controller.execute_action.return_value = "Entwurf erstellt"
    application.label_manifest.set_secondary_label = MagicMock()
    application.refresh_trace_list = MagicMock()
    application._render_graph = MagicMock()
    application.render_details.refresh = MagicMock()
    application._status = MagicMock()

    await application.process_mail(mail)

    assert mail["path"] == str(archive_path)
    assert mail["processing_status"] == "completed"
    assert application._pending_detail_mails() == []


@pytest.mark.asyncio
async def test_process_all_skips_completed_mails(tmp_path: Path) -> None:
    """Führt die Stapelaktion nur für noch offene Detail-Mails aus.

    Args:
        tmp_path: Temporäres Konfigurationsverzeichnis.

    Returns:
        None
    """
    application = _application(tmp_path)
    completed_mail = {"path": "completed.msg", "processing_status": "completed"}
    pending_mail = {"path": "pending.msg"}
    application.detail_mails = [completed_mail, pending_mail]
    application.process_mail = MagicMock()
    application.process_mail.side_effect = (
        lambda mail, client=None: _completed_coroutine(mail)
    )
    application.render_details.refresh = MagicMock()

    await application.process_all_detail_mails()

    application.process_mail.assert_called_once_with(
        pending_mail,
        client=application._current_client(),
    )
    assert application.processing_all_detail_mails is False


@pytest.mark.asyncio
async def test_process_all_preserves_visible_archive_selection(tmp_path: Path) -> None:
    """Übernimmt vor der Stapelaktion die sichtbare manuelle Aktionsauswahl.

    Args:
        tmp_path: Temporäres Konfigurationsverzeichnis.

    Returns:
        None
    """
    application = _application(tmp_path)
    mail = {
        "path": "pending.msg",
        "selected_action": "1) Antwort schreiben.",
    }
    application.detail_mails = [mail]
    application.detail_action_selects[id(mail)] = SimpleNamespace(
        value="2) E-Mail nur archivieren."
    )
    observed_actions = []

    async def process_mail(item: dict, client: object = None) -> None:
        """Erfasst die beim Verarbeitungsstart gespeicherte Aktion."""
        observed_actions.append(item["selected_action"])

    application.process_mail = process_mail
    application.render_details.refresh = MagicMock()

    await application.process_all_detail_mails()

    assert observed_actions == ["2) E-Mail nur archivieren."]
    assert mail["selected_action"] == "2) E-Mail nur archivieren."


def test_status_uses_client_captured_before_refresh(tmp_path: Path) -> None:
    """Zeigt Statusmeldungen im explizit gesicherten Client-Kontext an.

    Args:
        tmp_path: Temporäres Konfigurationsverzeichnis.

    Returns:
        None
    """
    application = _application(tmp_path)
    client = MagicMock()

    with patch("scripts.process_sorted_emails_nicegui.ui.notify") as notify_mock:
        application._status("Fertig", client=client)

    client.__enter__.assert_called_once_with()
    client.__exit__.assert_called_once()
    notify_mock.assert_called_once_with("Fertig", type="info")


def test_render_graph_uses_client_captured_before_refresh(tmp_path: Path) -> None:
    """Sendet JavaScript direkt über den vor dem Refresh gesicherten Client.

    Args:
        tmp_path: Temporäres Konfigurationsverzeichnis.

    Returns:
        None
    """
    application = _application(tmp_path)
    client = MagicMock()

    application._render_graph({"trace_id": "trace-1"}, client=client)

    javascript = client.run_javascript.call_args.args[0]
    assert javascript.startswith("window.renderMailProcessTrace(")
    assert '"trace_id": "trace-1"' in javascript


def test_folder_visual_style_distinguishes_inbox_and_sent_items() -> None:
    """Liefert unterschiedliche Tags und Farben für Inbox, SentItems und Unbekannt.

    Returns:
        None
    """
    inbox_label, inbox_color, inbox_classes = SortedEmailNiceGUI._folder_visual_style(
        "Inbox"
    )
    sent_label, sent_color, sent_classes = SortedEmailNiceGUI._folder_visual_style(
        "SentItems"
    )
    unknown_label, unknown_color, unknown_classes = (
        SortedEmailNiceGUI._folder_visual_style(None)
    )

    assert inbox_label == "Inbox"
    assert sent_label == "SentItems"
    assert unknown_label == "Unbekannt"
    assert inbox_color != sent_color
    assert inbox_color != unknown_color
    assert sent_color != unknown_color
    assert "border-l-blue-500" in inbox_classes
    assert "border-l-amber-500" in sent_classes
    assert "border-l-slate-300" in unknown_classes


async def _completed_coroutine(mail: dict) -> None:
    """Stellt einen unmittelbar abgeschlossenen asynchronen Maillauf bereit.

    Args:
        mail: Für den Aufruf übernommener Mail-Zustand.

    Returns:
        None
    """
    mail["processing_status"] = "completed"
