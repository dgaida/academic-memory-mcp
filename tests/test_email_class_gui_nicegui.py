"""Tests für die erweiterte NiceGUI E-Mail- und Termin-Zentrale (email_class_gui_nicegui.py)."""

from pathlib import Path
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch
import pytest

from mcp_university.utils.email_archive_markdown_search import (
    EmailArchiveMarkdownSearch,
    EmailArchiveOllamaResearch,
)
from scripts.email_class_gui_nicegui import (
    parse_appointments,
    extract_email,
    extract_lastname,
    get_class_from_title,
    open_file,
    open_in_explorer,
    format_steckbrief_markdown,
    resolve_folder_path,
    resolve_appointment_class_and_student_folder,
    open_folder_endpoint,
    EmailClassApp,
    GUITools,
    RECENT_CLASS_EMAIL_LIMIT,
    _extract_event_text,
    _extract_select_option,
    configure_gui_logging,
    create_grading_config,
    find_ungraded_work_folders,
    flatten_config_fields,
    get_thesis_class_paths,
    get_work_documents,
    get_grading_subprocess_environment,
    update_config_field,
    is_valid_grading_config_value,
    get_selectable_email_classes,
    switch_grading_config_task,
)
from mcp_university.gui.appointment_participant_suggestions import (
    AppointmentSuggestionStore,
    add_outlook_appointment_participant,
    extract_person_names_and_terms,
    find_participant_suggestions,
)


def test_selectable_email_classes_use_current_model_labels() -> None:
    """Blendet historische Index- und Konfigurationsklassen aus.

    Returns:
        None.
    """
    classifier = MagicMock()
    classifier.label_encoder.classes_ = ["PraxisProjekt", "BachelorThesis"]

    with patch(
        "scripts.email_class_gui_nicegui.GUITools.classifier",
        return_value=classifier,
    ), patch(
        "scripts.email_class_gui_nicegui.GUITools.engine"
    ) as engine_mock:
        classes = get_selectable_email_classes()

    assert classes == ["BachelorThesis", "PraxisProjekt"]
    engine_mock.assert_not_called()


def test_selectable_email_classes_fall_back_to_configured_paths() -> None:
    """Verwendet ohne geladenes Modell nur aktuell konfigurierte Klassen.

    Returns:
        None.
    """
    engine = MagicMock()
    engine._get_cached_class_paths.return_value = {
        "PraxisProjekt": Path("D:/Praxis"),
        "BachelorThesis": Path("D:/Bachelor"),
    }

    with patch(
        "scripts.email_class_gui_nicegui.GUITools.classifier",
        return_value=None,
    ), patch(
        "scripts.email_class_gui_nicegui.GUITools.engine",
        return_value=engine,
    ):
        classes = get_selectable_email_classes()

    assert classes == ["BachelorThesis", "PraxisProjekt"]


@pytest.mark.asyncio
async def test_class_selection_loads_latest_50_emails() -> None:
    """Testet das Laden der 50 neuesten Mails je Richtung in Tab 1."""
    app = EmailClassApp()
    app.status_label = MagicMock()
    app.recent_inbox_table = MagicMock()
    app.recent_sent_table = MagicMock()
    mock_engine = MagicMock()

    with patch.object(GUITools, "engine", return_value=mock_engine), \
         patch(
             "scripts.email_class_gui_nicegui.run.io_bound",
             side_effect=[([], []), [], {}],
         ) as mock_io_bound, \
         patch("scripts.email_class_gui_nicegui.safe_notify"):
        await app.on_class_selected("BachelorThesis")

    assert RECENT_CLASS_EMAIL_LIMIT == 50
    assert mock_io_bound.await_args_list[0].args == (
        mock_engine.get_recent_emails_for_class,
        "BachelorThesis",
        50,
    )


@pytest.fixture
def sample_appointments_md(tmp_path: Path) -> Path:
    """Erstellt eine temporäre appointments.md Datei mit Testdaten.

    Args:
        tmp_path (Path): Temporärer Pfad von pytest.

    Returns:
        Path: Pfad zur erstellten Datei.
    """
    now = datetime.now()
    today_str = now.strftime("%Y-%m-%d")
    tomorrow_str = (now + timedelta(days=1)).strftime("%Y-%m-%d")

    content = f"""# Termine der kommenden 4 Wochen

Zeitraum: {today_str} bis {(now + timedelta(days=28)).strftime('%Y-%m-%d')}
Generiert am: {today_str} 10:00:00

| Datum | Uhrzeit | Dauer (Min) | Ort | Thema | Teilnehmer |
| :--- | :--- | :--- | :--- | :--- | :--- |
| {today_str} | 09:00 | 30 | Teams | Bachelor Kolloquium | Max Mustermann <max.mustermann@smail.th-koeln.de> |
| {tomorrow_str} | 14:00 | 60 | Zoom | Projektbesprechung WASP | Erika Musterfrau <erika.musterfrau@th-koeln.de> |
| 2029-01-01 | 10:00 | 45 | Büro | Weit entfernter Termin | Niemand |
"""
    file_path = tmp_path / "appointments.md"
    file_path.write_text(content, encoding="utf-8")
    return file_path


def test_parse_appointments_filtering(sample_appointments_md: Path) -> None:
    """Testet das Parsen und Filtern der Termine für die laufende Woche.

    Args:
        sample_appointments_md (Path): Temporäre appointments.md Datei.
    """
    appointments = parse_appointments(sample_appointments_md)
    assert len(appointments) == 2
    assert appointments[0]["subject"] == "Bachelor Kolloquium"
    assert "max.mustermann@smail.th-koeln.de" in appointments[0]["participant"]
    assert appointments[1]["subject"] == "Projektbesprechung WASP"


def test_parse_appointments_fallback_when_none_this_week(tmp_path: Path) -> None:
    """Testet, dass alle Termine zurückgegeben werden, wenn keiner in die Woche fällt.

    Args:
        tmp_path (Path): Temporärer Pfad.
    """
    content = """
| Datum | Uhrzeit | Thema | Teilnehmer |
| :--- | :--- | :--- | :--- |
| 2030-01-01 | 10:00 | Zukunfts-Termin | Test Person <test@test.com> |
"""
    file_path = tmp_path / "future_appointments.md"
    file_path.write_text(content, encoding="utf-8")

    appointments = parse_appointments(file_path)
    assert len(appointments) == 1
    assert appointments[0]["subject"] == "Zukunfts-Termin"


def test_participant_suggestion_matches_name_topic_and_recent_mail(tmp_path: Path) -> None:
    """Findet nur Personen mit Namens- und Themenbezug in aktuellen Klassenmails.

    Args:
        tmp_path: Temporärer Klassenordner.

    Returns:
        None.
    """
    recent_mail = tmp_path / "recent.eml"
    old_mail = tmp_path / "old.eml"
    recent_mail.write_text("recent", encoding="utf-8")
    old_mail.write_text("old", encoding="utf-8")
    parser = MagicMock()
    parser.get_email_details.side_effect = [
        {
            "date": "2027-01-01T10:00:00",
            "subject": "Bachelorarbeit von Anna Müller",
            "body": "Wir besprechen die Bachelorarbeit.",
            "from_name": "Anna Müller",
            "from_email": "anna.mueller@example.org",
            "to": [],
        },
        {
            "date": "2026-10-01T10:00:00",
            "subject": "Bachelorarbeit von Berta Müller",
            "body": "Bachelorarbeit",
            "from_name": "Berta Müller",
            "from_email": "berta.mueller@example.org",
            "to": [],
        },
    ]
    appointment = {"subject": "Bachelorarbeit Frau Müller", "participant": ""}

    suggestions = find_participant_suggestions(
        appointment,
        tmp_path,
        parser,
        now=datetime(2027, 1, 2),
    )

    assert [item["email"] for item in suggestions] == ["anna.mueller@example.org"]
    assert suggestions[0]["matched_terms"] == ["bachelorarbeit"]


def test_participant_suggestion_history_and_outlook_add(tmp_path: Path) -> None:
    """Persistiert Analysen und fügt einen bestätigten Vorschlag per EntryID hinzu.

    Args:
        tmp_path: Temporärer Cache-Ordner.

    Returns:
        None.
    """
    appointment = {
        "subject": "Schulung Hr. Mustermann",
        "start": "2027-01-03 10:00",
        "participant": "",
        "entry_id": "entry-1",
        "store_id": "store-1",
    }
    suggestion = {"name": "Max Mustermann", "email": "max@example.org"}
    store = AppointmentSuggestionStore(tmp_path / "suggestions.json")
    store.save_analysis(appointment, [suggestion])
    store.mark_added(appointment, suggestion)

    recipient = MagicMock()
    recipient.Resolve.return_value = True
    item = MagicMock()
    item.Recipients.Add.return_value = recipient
    namespace = MagicMock()
    namespace.GetItemFromID.return_value = item
    outlook = MagicMock()
    outlook.GetNamespace.return_value = namespace

    success, _ = add_outlook_appointment_participant(
        appointment,
        suggestion["email"],
        dispatch=lambda _name: outlook,
    )

    assert success is True
    assert store.get(appointment)["added"][0]["email"] == "max@example.org"
    namespace.GetItemFromID.assert_called_once_with("entry-1", "store-1")
    item.Save.assert_called_once()


def test_person_name_and_term_extraction() -> None:
    """Extrahiert honorifikgebundene Namen und fachliche Titelbegriffe.

    Returns:
        None.
    """
    names, terms = extract_person_names_and_terms("Schulung Hr. Mustermann")

    assert names == ["mustermann"]
    assert terms == ["schulung"]


def test_extract_email_and_lastname() -> None:
    """Testet die E-Mail- und Nachnamen-Extraktion."""
    text1 = "Max Mustermann <max.mustermann@smail.th-koeln.de>"
    assert extract_email(text1) == "max.mustermann@smail.th-koeln.de"
    assert extract_lastname(text1) == "Mustermann"

    text2 = "keine-email-adresse"
    assert extract_email(text2) is None


def test_thesis_class_filter_and_ungraded_folder_detection(tmp_path: Path) -> None:
    """Testet Klassenfilter sowie Dokument- und Bewertungsdatei-Erkennung.

    Args:
        tmp_path (Path): Temporärer Verzeichnisbaum.
    """
    thesis_root = tmp_path / "BachelorMasterThesen"
    class_folder = thesis_root / "BachelorThesen"
    open_folder = class_folder / "2026_SoSe" / "Mustermann"
    graded_folder = class_folder / "2026_SoSe" / "Musterfrau"
    open_folder.mkdir(parents=True)
    graded_folder.mkdir(parents=True)
    deep_folder = open_folder / "Anlagen"
    deep_only_folder = class_folder / "2026_SoSe" / "Tief" / "Unterordner"
    deep_folder.mkdir()
    deep_only_folder.mkdir(parents=True)
    (open_folder / "Arbeit.docx").write_text("Test", encoding="utf-8")
    (open_folder / "Arbeit.pdf").write_bytes(b"PDF")
    (deep_folder / "bewertung_ignorieren.tex").write_text("Test", encoding="utf-8")
    (deep_only_folder / "Arbeit.pdf").write_bytes(b"PDF")
    (graded_folder / "Arbeit.pdf").write_bytes(b"PDF")
    (graded_folder / "bewertung_musterfrau.tex").write_text("Test", encoding="utf-8")

    filtered = get_thesis_class_paths({
        "BachelorThesis": str(class_folder),
        "Campus": str(tmp_path / "Campus"),
    })

    assert filtered == {"BachelorThesis": str(class_folder)}
    assert find_ungraded_work_folders(class_folder) == [open_folder]
    assert [path.name for path in get_work_documents(open_folder)] == ["Arbeit.pdf", "Arbeit.docx"]


def test_grading_config_creation_and_updates(tmp_path: Path) -> None:
    """Testet Template-Erstellung, Feldauflistung und persistente Änderungen.

    Args:
        tmp_path (Path): Temporärer Arbeitsordner.
    """
    (tmp_path / "Projekt.docx").write_text("Test", encoding="utf-8")
    (tmp_path / "Projekt.pdf").write_bytes(b"PDF")
    template_directory = tmp_path / "config_templates"
    template_directory.mkdir()
    (template_directory / "config_project_template.json").write_text(
        """{
  "task": "project",
  "pdf": {"filename": "Template.pdf"},
  "project": {"mark": null},
  "output": {"compile_pdf": true}
}
""",
        encoding="utf-8",
    )

    config_path = create_grading_config(
        tmp_path,
        "PraxisProjekt",
        template_directory=template_directory,
    )
    config_data = __import__("json").loads(config_path.read_text(encoding="utf-8"))

    assert config_data["pdf"]["filename"] == "Projekt.pdf"
    assert ("project.mark", None) in flatten_config_fields(config_data)

    update_config_field(config_path, "project.mark", "1.3")
    update_config_field(config_path, "output.compile_pdf", "false")
    changed_data = __import__("json").loads(config_path.read_text(encoding="utf-8"))
    assert changed_data["project"]["mark"] == "1.3"
    assert changed_data["output"]["compile_pdf"] is False


def test_grading_subprocess_environment_forces_utf8() -> None:
    """Testet die UTF-8-Konfiguration für Unicode-Ausgaben des Generators."""
    environment = get_grading_subprocess_environment()

    assert environment["PYTHONIOENCODING"] == "utf-8"
    assert environment["PYTHONUTF8"] == "1"


def test_grading_date_and_time_formats() -> None:
    """Testet vollständige und kalendarisch gültige Datums- und Zeitwerte."""
    assert is_valid_grading_config_value("colloquium.time", "09:05") is True
    assert is_valid_grading_config_value("colloquium.time", "9:05") is False
    assert is_valid_grading_config_value("colloquium.time", "25:00") is False
    assert is_valid_grading_config_value("colloquium.date", "29.02.2028") is True
    assert is_valid_grading_config_value("colloquium.date", "29.02.2027") is False
    assert is_valid_grading_config_value("colloquium.date", "2028-02-29") is False


def test_task_switch_uses_template_and_preserves_shared_values(tmp_path: Path) -> None:
    """Testet Task-Schemawechsel und Übernahme gemeinsamer JSON-Werte.

    Args:
        tmp_path (Path): Temporärer Konfigurations- und Template-Ordner.
    """
    template_directory = tmp_path / "templates"
    template_directory.mkdir()
    (template_directory / "config_project_template.json").write_text(
        '{"task":"project","description":"Projekt","pdf":{"filename":"default.pdf"},'
        '"project":{"mark":null},"llm":{"model":null},'
        '"output":{"folder":null,"compile_pdf":true}}',
        encoding="utf-8",
    )
    config_path = tmp_path / "config.json"
    config_path.write_text(
        '{"task":"colloquium","description":"Kolloquium",'
        '"pdf":{"filename":"Arbeit.pdf"},'
        '"colloquium":{"date":"23.12.2026","time":"10:00"},'
        '"llm":{"model":"lokales-modell","nur_alt":"entfernen"},'
        '"output":{"folder":"Ergebnisse","compile_pdf":false,"fill_form_only":true}}',
        encoding="utf-8",
    )

    changed_data = switch_grading_config_task(
        config_path,
        "project",
        template_directory=template_directory,
    )

    assert changed_data == {
        "task": "project",
        "description": "Projekt",
        "pdf": {"filename": "Arbeit.pdf"},
        "project": {"mark": None},
        "llm": {"model": "lokales-modell"},
        "output": {"folder": "Ergebnisse", "compile_pdf": False},
    }
    assert __import__("json").loads(config_path.read_text(encoding="utf-8")) == changed_data


def test_boolean_config_field_accepts_dropdown_values(tmp_path: Path) -> None:
    """Testet das Speichern boolescher Dropdown-Werte als JSON-Booleans.

    Args:
        tmp_path (Path): Temporärer Konfigurationsordner.
    """
    config_path = tmp_path / "config_project.json"
    config_path.write_text(
        '{"output": {"compile_pdf": true, "create_feedback_mail": false}}',
        encoding="utf-8",
    )

    update_config_field(config_path, "output.compile_pdf", False)
    update_config_field(config_path, "output.create_feedback_mail", True)
    changed_data = __import__("json").loads(config_path.read_text(encoding="utf-8"))

    assert changed_data["output"]["compile_pdf"] is False
    assert changed_data["output"]["create_feedback_mail"] is True


def test_get_class_from_title() -> None:
    """Testet die Bestimmung der E-Mail-Klasse anhand des Titels."""
    class_paths = {
        "BachelorThesis": "D:/Thesen/Bachelor",
        "MasterThesis": "D:/Thesen/Master",
        "WASP": "D:/Projekte/WASP"
    }

    assert get_class_from_title("Kolloquium BachelorThesis Max", class_paths) == "BachelorThesis"
    assert get_class_from_title("Meeting WASP Projekt", class_paths) == "WASP"

    with patch.object(GUITools, "classifier", return_value=None):
        assert get_class_from_title("Allgemeines Treffen", class_paths) == "Other"


def test_student_folder_corrects_appointment_class(tmp_path: Path) -> None:
    """Testet, dass ein gefundener Studentenordner auch die Terminklasse korrigiert.

    Args:
        tmp_path (Path): Temporärer Basisordner für die Klassenarchive.
    """
    bachelor_dir = tmp_path / "BachelorThesen"
    master_dir = tmp_path / "MasterThesen"
    student_dir = master_dir / "2026_27_WS" / "Mueller"
    bachelor_dir.mkdir()
    student_dir.mkdir(parents=True)
    class_paths = {
        "BachelorThesis": str(bachelor_dir),
        "MasterThesis": str(master_dir),
    }

    email_class, class_dir, resolved_student_dir = (
        resolve_appointment_class_and_student_folder(
            "Other",
            class_paths,
            "Mueller",
        )
    )

    assert email_class == "MasterThesis"
    assert class_dir == master_dir
    assert resolved_student_dir == student_dir


def test_extract_event_text_supports_nicegui_event_shapes() -> None:
    """Testet die robuste Text-Extraktion aus verschiedenen NiceGUI-Event-Formaten."""
    value_event = MagicMock()
    value_event.value = "  Bachelor  "
    args_event = MagicMock()
    args_event.value = None
    args_event.args = {"value": "  Master  "}
    list_args_event = MagicMock()
    list_args_event.value = None
    list_args_event.args = [{"value": "  Kolloquium  "}]
    sender_event = MagicMock()
    sender_event.value = None
    sender_event.args = []
    sender_event.sender.value = "  Suche  "

    assert _extract_event_text("  Klausur  ") == "  Klausur  "
    assert _extract_event_text(value_event) == "  Bachelor  "
    assert _extract_event_text(args_event) == "  Master  "
    assert _extract_event_text(list_args_event) == "  Kolloquium  "
    assert _extract_event_text(sender_event) == "  Suche  "


def test_extract_select_option_prefers_sender_over_technical_event_index() -> None:
    """Testet Select-Events mit technischem Index und korrektem Senderwert."""
    select_event = MagicMock()
    select_event.value = None
    select_event.args = [1]
    select_event.sender.value = "project"

    assert _extract_select_option(select_event, ["colloquium", "project", "review"]) == "project"

    payload_event = MagicMock()
    payload_event.value = None
    payload_event.sender.value = None
    payload_event.args = [1, "review"]
    assert _extract_select_option(
        payload_event,
        ["colloquium", "project", "review"],
    ) == "review"

    filename_event = MagicMock()
    filename_event.value = None
    filename_event.args = [1]
    filename_event.sender.value = "Arbeit.docx"
    assert _extract_select_option(
        filename_event,
        ["Arbeit.pdf", "Arbeit.docx"],
    ) == "Arbeit.docx"

    mark_event = MagicMock()
    mark_event.value = None
    mark_event.args = [5]
    mark_event.sender.value = "2.7"
    assert _extract_select_option(mark_event, ["1.0", "1.3", "2.7"]) == "2.7"

    boolean_event = MagicMock()
    boolean_event.value = None
    boolean_event.args = [0]
    boolean_event.sender.value = False
    assert _extract_select_option(boolean_event, [True, False]) is False


def test_configure_gui_logging_writes_rotating_log(tmp_path: Path) -> None:
    """Testet die persistente GUI-Logdatei.

    Args:
        tmp_path (Path): Temporäres Log-Verzeichnis.
    """
    import logging

    log_path = configure_gui_logging(tmp_path)
    logging.getLogger("email_class_gui_nicegui").info("GUI-Logging-Testeintrag")
    for handler in logging.getLogger().handlers:
        handler.flush()

    assert log_path == tmp_path / "email-class-gui.log"
    assert "GUI-Logging-Testeintrag" in log_path.read_text(encoding="utf-8")


def test_open_file_and_explorer(tmp_path: Path) -> None:
    """Testet open_file und open_in_explorer auf Existenzprüfung.

    Args:
        tmp_path (Path): Temporärer Pfad.
    """
    non_existent = tmp_path / "does_not_exist.txt"
    assert "nicht gefunden" in open_file(str(non_existent))
    assert "nicht gefunden" in open_in_explorer(str(non_existent))

    real_file = tmp_path / "real.txt"
    real_file.write_text("Hello World", encoding="utf-8")

    with patch("os.startfile", return_value=None), patch("subprocess.run", return_value=None):
        msg_file = open_file(str(real_file))
        assert "Geöffnet" in msg_file

        msg_folder = open_in_explorer(str(real_file))
        assert "geöffnet" in msg_folder


@pytest.mark.asyncio
async def test_immediate_steckbrief_display(tmp_path: Path) -> None:
    """Testet die Kernanforderung: Sofortige Anzeige existierender Steckbriefe und Hintergrund-Update.

    Args:
        tmp_path (Path): Temporärer Pfad.
    """
    # 1. Existierenden Steckbrief anlegen
    steckbriefe_dir = tmp_path / "Steckbriefe"
    steckbriefe_dir.mkdir()
    email_addr = "max.mustermann@smail.th-koeln.de"
    steckbrief_file = steckbriefe_dir / f"{email_addr}.md"
    initial_content = "### Steckbrief Max Mustermann\n- Studiengang: Informatik"
    steckbrief_file.write_text(initial_content, encoding="utf-8")

    app = EmailClassApp()
    # Mock UI-Elemente
    app.status_label = MagicMock()
    app.app_steckbrief_markdown = MagicMock()
    app.app_steckbrief_status = MagicMock()
    app.app_steckbrief_spinner = MagicMock()
    app.app_steckbrief_refresh_btn = MagicMock()
    app.app_student_folder_label = MagicMock()
    app.app_btn_explorer = MagicMock()
    app.app_summary_refresh_btn = MagicMock()
    app.app_summary_markdown = MagicMock()
    app.app_files_table = MagicMock()

    # Mock profiler mit eigenem Speicherpfad
    mock_profiler = MagicMock()
    mock_profiler.storage_path = steckbriefe_dir
    mock_profiler.update_profile = MagicMock(return_value="### Steckbrief Max Mustermann\n- Studiengang: Informatik\n- Aktualisiert: Ja")

    with patch.object(GUITools, "profiler", return_value=mock_profiler), \
         patch("scripts.email_class_gui_nicegui.get_class_paths", return_value={}):

        row_data = {
            "start": "2026-11-26 09:00",
            "subject": "Besprechung",
            "participant": f"Max Mustermann <{email_addr}>"
        }

        # Ausführen der Selektion
        await app.on_appointment_selected(row_data)

        # PRÜFUNG: Steckbrief muss SOFORT mit dem alten Inhalt angezeigt werden!
        app.app_steckbrief_markdown.set_content.assert_called_with(initial_content)
        assert "sofort geladen" in app.app_steckbrief_status.set_text.call_args[0][0]

        # Hintergrund-Task aufrufen und prüfen ob er aktualisiert
        await app._update_appointment_steckbrief_background(email_addr)
        assert "Aktualisiert: Ja" in app.app_steckbrief_markdown.set_content.call_args[0][0]


@pytest.mark.asyncio
async def test_search_uses_event_value_from_search_input(tmp_path: Path) -> None:
    """Testet, dass perform_search auch Eventobjekte als Suchfeldwert akzeptiert.

    Args:
        tmp_path (Path): Temporärer Pfad.
    """
    app = EmailClassApp()
    app.status_label = MagicMock()
    app.search_input = MagicMock()
    app.search_input.value = {"value": "Klausur"}
    app.search_inbox_table = MagicMock()
    app.search_sent_table = MagicMock()
    app.tab3_inbox_label = MagicMock()
    app.tab3_sent_label = MagicMock()

    mock_engine = MagicMock()
    mock_engine.search.return_value = []

    with patch.object(GUITools, "engine", return_value=mock_engine):
        await app.perform_search()

    mock_engine.search.assert_called_once_with("Klausur")


@pytest.mark.asyncio
async def test_search_functionality(tmp_path: Path) -> None:
    """Testet die E-Mail-Schnellsuche (Tab 3).

    Args:
        tmp_path (Path): Temporärer Pfad.
    """
    app = EmailClassApp()
    app.status_label = MagicMock()
    app.search_input = MagicMock()
    app.search_input.value = "Klausur"
    app.search_inbox_table = MagicMock()
    app.search_sent_table = MagicMock()
    app.tab3_inbox_label = MagicMock()
    app.tab3_sent_label = MagicMock()

    mock_results = [
        {
            "date": "2026-11-20T10:00:00",
            "from": "student@th-koeln.de",
            "from_name": "Student",
            "subject": "Frage zur Klausur",
            "path": "/path/inbox.eml",
            "folder": "Inbox",
            "email_class": "Klausur",
        },
        {
            "date": "2026-11-21T11:00:00",
            "from": "prof@th-koeln.de",
            "from_name": "Prof",
            "subject": "Antwort Klausur",
            "path": "/path/sent.eml",
            "folder": "SentItems"
        }
    ]

    mock_engine = MagicMock()
    mock_engine.search.return_value = mock_results

    with patch.object(GUITools, "engine", return_value=mock_engine):
        await app.perform_search()

        assert len(app.search_inbox_table.rows) == 1
        assert app.search_inbox_table.rows[0]["subject"] == "Frage zur Klausur"
        assert app.search_inbox_table.rows[0]["email_class"] == "Klausur"
        assert len(app.search_sent_table.rows) == 1
        assert app.search_sent_table.rows[0]["subject"] == "Antwort Klausur"


@pytest.mark.asyncio
async def test_search_email_details_display_email_class(tmp_path: Path) -> None:
    """Testet die Klassenanzeige neben den Aktionsbuttons der Schnellsuche.

    Args:
        tmp_path (Path): Temporärer Pfad für die Test-E-Mail.
    """
    email_path = tmp_path / "mail.eml"
    email_path.write_text("Test", encoding="utf-8")
    app = EmailClassApp()
    app.status_label = MagicMock()
    app.tab3_viewer_title = MagicMock()
    app.tab3_viewer_meta = MagicMock()
    app.tab3_viewer_body = MagicMock()
    app.tab3_class_label = MagicMock()
    app.tab3_btn_outlook = MagicMock()
    app.tab3_btn_explorer = MagicMock()

    mock_parser = MagicMock()
    mock_parser.get_email_details.return_value = {
        "subject": "Frage zur Klausur",
        "from_name": "Student",
        "from_email": "student@th-koeln.de",
        "date": "2026-11-20T10:00:00",
        "body": "Testnachricht",
        "to": [],
    }

    with patch.object(GUITools, "parser", return_value=mock_parser):
        await app.display_email_details(
            {"path": str(email_path), "email_class": "Klausur"},
            tab=3,
        )

    app.tab3_class_label.set_text.assert_called_once_with("E-Mail-Klasse: Klausur")
    app.tab3_class_label.set_visibility.assert_called_once_with(True)


def test_format_steckbrief_markdown_preserves_underscores_and_backslashes() -> None:
    """Testet, dass Unterstriche und Backslashes in Quellen-Pfaden nicht von Markdown verschluckt werden."""
    import markdown2

    raw_path = (
        r"D:\TH_Koeln\PAV\EMailArchiv\Studierende\Anerkennung\2023_24_WS\Studium-Gm\SentItems"
    )
    quoted_url = (
        "/open-folder?path="
        "D%3A%5CTH_Koeln%5CPAV%5CEMailArchiv%5CStudierende%5CAnerkennung%5C2023_24_WS%5CStudium-Gm%5CSentItems"
    )
    tricky_path = r"D:\_Hidden\*Star*\Test[1]\2023_24_WS\SentItems"
    md = (
        "## Quellen\n"
        "- Wissensgraph\n"
        f"- Ordner: [{raw_path}]({quoted_url})\n"
        f"- Ordner: [{tricky_path}](/open-folder?path=X)\n"
    )

    formatted = format_steckbrief_markdown(md)
    rendered_html = markdown2.markdown(
        formatted,
        extras=["fenced-code-blocks", "tables", "code-friendly"],
    )

    assert "<em>" not in rendered_html
    assert f'href="{quoted_url}"' in rendered_html
    assert f">{raw_path}</a>" in rendered_html
    assert f">{tricky_path}</a>" in rendered_html


def test_resolve_folder_path_handles_encoded_and_decoded_paths(tmp_path: Path) -> None:
    """Testet die Auflösung sowohl dekodierter als auch URL-kodierter Ordnerpfade.

    Args:
        tmp_path (Path): Temporärer Pfad.
    """
    import urllib.parse

    target_dir = tmp_path / "2023_24_WS" / "Studium-Gm" / "SentItems"
    target_dir.mkdir(parents=True)

    assert resolve_folder_path(str(target_dir)) == target_dir
    encoded = urllib.parse.quote(str(target_dir))
    assert resolve_folder_path(encoded) == target_dir
    assert resolve_folder_path(str(tmp_path / "does_not_exist")) is None
    assert resolve_folder_path("") is None


def test_open_folder_endpoint_opens_explorer_and_handles_missing(tmp_path: Path) -> None:
    """Testet den FastAPI-Endpunkt /open-folder für gültige und ungültige Ordnerpfade.

    Args:
        tmp_path (Path): Temporärer Pfad.
    """
    import urllib.parse
    from fastapi.testclient import TestClient
    from nicegui import app as nicegui_app

    target_dir = tmp_path / "TH_Koeln" / "2023_24_WS" / "SentItems"
    target_dir.mkdir(parents=True)

    client = TestClient(nicegui_app)
    encoded_path = urllib.parse.quote(str(target_dir))

    with patch("scripts.email_class_gui_nicegui.open_in_explorer", return_value=f"Ordner geöffnet: {target_dir}") as mock_open:
        response = client.get(f"/open-folder?path={encoded_path}")
        assert response.status_code == 200
        assert "Ordner im Explorer" in response.text
        mock_open.assert_called_once_with(str(target_dir))

    with patch("scripts.email_class_gui_nicegui.open_in_explorer") as mock_open_missing:
        missing_resp = client.get("/open-folder?path=" + urllib.parse.quote(str(tmp_path / "missing")))
        assert missing_resp.status_code == 404
        assert "Ordner nicht gefunden" in missing_resp.text
        mock_open_missing.assert_not_called()

    # Direktaufruf ebenfalls prüfen
    with patch("scripts.email_class_gui_nicegui.open_in_explorer", return_value=f"Ordner geöffnet: {target_dir}"):
        direct_resp = open_folder_endpoint(str(target_dir))
        assert direct_resp.status_code == 200


def test_archive_markdown_search_stays_inside_selected_root(tmp_path: Path) -> None:
    """Testet Treffer im Archiv und den Ausschluss eines benachbarten Trainingsordners.

    Args:
        tmp_path (Path): Temporärer Pfad für Archiv- und Trainingsdaten.
    """
    archive_root = tmp_path / "EMailArchiv"
    person_folder = archive_root / "2026_27_WS" / "Mustermann"
    person_folder.mkdir(parents=True)
    (archive_root / ".2026_27_WS_summary.md").write_text(
        "# Hauptthema\nNachholtermin für die Klausur ist noch offen.",
        encoding="utf-8",
    )
    (person_folder / ".emails_summary.md").write_text(
        "# Gespräch\nDer Nachholtermin wurde mit Max Mustermann besprochen.",
        encoding="utf-8",
    )

    training_root = tmp_path / "training_data" / "Klasse"
    training_root.mkdir(parents=True)
    (training_root / ".emails_summary.md").write_text(
        "Nachholtermin aus Trainingsdaten darf nicht erscheinen.",
        encoding="utf-8",
    )

    results = EmailArchiveMarkdownSearch.search(archive_root, "Nachholtermin")

    assert len(results) == 2
    assert results[0]["type"] == "Konversationszusammenfassung"
    assert all(Path(result["path"]).is_relative_to(archive_root) for result in results)
    assert all("training_data" not in result["path"] for result in results)


def test_archive_markdown_search_finds_terms_in_relative_path(tmp_path: Path) -> None:
    """Testet die Suche nach Namen, die nur im relativen Archivpfad vorkommen.

    Args:
        tmp_path (Path): Temporärer E-Mail-Archivpfad.
    """
    archive_root = tmp_path / "EMailArchiv"
    person_folder = archive_root / "2026_SoSe" / "Musterfrau"
    person_folder.mkdir(parents=True)
    summary_file = person_folder / ".emails_summary.md"
    summary_file.write_text("Allgemeine Korrespondenz zur Prüfung.", encoding="utf-8")

    results = EmailArchiveMarkdownSearch.search(archive_root, "Musterfrau")

    assert len(results) == 1
    assert results[0]["relative_path"].endswith(".emails_summary.md")


@pytest.mark.asyncio
async def test_gui_archive_search_uses_only_selected_class_path(tmp_path: Path) -> None:
    """Testet, dass die GUI exakt den konfigurierten Archivpfad an die Suche übergibt.

    Args:
        tmp_path (Path): Temporärer Archivpfad.
    """
    archive_root = tmp_path / "EMailArchiv"
    archive_root.mkdir()
    app = EmailClassApp()
    app.selected_class = "BA_Algorithmik"
    app.archive_search_input = MagicMock()
    app.archive_search_input.value = "Benotung"
    app.archive_search_table = MagicMock()
    app.archive_search_results_label = MagicMock()
    app.status_label = MagicMock()

    mock_results = [{
        "relevance": 92,
        "date": "2026-12-01",
        "from": "student@example.org",
        "from_name": "Student",
        "subject": "Benotung",
        "relative_path": ".2026_27_WS_summary.md",
        "path": str(archive_root / ".2026_27_WS_summary.md"),
        "reason": "Die Benotung wird direkt behandelt.",
    }]
    mock_research_result = {
        "report": "## Ergebnis\nBenotung ist offen.",
        "emails": mock_results,
        "summaries": [],
        "model": "gemma4:e4b",
        "archive_root": str(archive_root),
        "skill_path": "SKILL.md",
    }

    with patch(
        "scripts.email_class_gui_nicegui.get_class_paths",
        return_value={"BA_Algorithmik": str(archive_root)},
    ), patch(
        "scripts.email_class_gui_nicegui.EmailArchiveOllamaResearch"
    ) as mock_research_class:
        mock_research_class.return_value.research.return_value = mock_research_result
        await app.perform_archive_search()

    mock_research_class.return_value.research.assert_called_once_with(archive_root, "Benotung")
    assert len(app.archive_search_table.rows) == 1
    assert app.archive_search_table.rows[0]["relative_path"] == ".2026_27_WS_summary.md"


def test_ollama_archive_research_loads_skill_and_lists_original_mails(tmp_path: Path) -> None:
    """Testet den skill-gesteuerten Ollama-Ablauf bis zur Originalmail-Liste.

    Args:
        tmp_path (Path): Temporäre Skill- und Archivstruktur.
    """
    archive_root = tmp_path / "EMailArchiv"
    person_folder = archive_root / "2026_27_WS" / "Mustermann"
    inbox_folder = person_folder / "Inbox"
    inbox_folder.mkdir(parents=True)
    summary_path = person_folder / ".emails_summary.md"
    summary_path.write_text("Benotung der Klausur ist strittig.", encoding="utf-8")
    email_path = inbox_folder / "20261201_Benotung.eml"
    email_path.write_text("Testmail", encoding="utf-8")
    skill_path = tmp_path / "SKILL.md"
    skill_path.write_text(
        "---\nname: Test\ndescription: Test\n---\nNur das ausgewählte Archiv durchsuchen.",
        encoding="utf-8",
    )

    mock_llm = MagicMock()
    mock_llm.model = "gemma4:e4b"
    mock_llm.chat.side_effect = [
        {"message": {"content": '{"matches":[{"id":"S0","relevance":95,"reason":"Benotung"}]}' }},
        {"message": {"content": '{"matches":[{"id":"M0","relevance":90,"reason":"Direkter Bezug","evidence":"strittige Note"}]}' }},
        {"message": {"content": "## Ergebnis\nDie Benotung ist strittig.\n\n## Relevante E-Mails\n- Benotung"}},
    ]
    mock_parser = MagicMock()
    mock_parser.get_email_details.return_value = {
        "date": "2026-12-01",
        "from_email": "student@example.org",
        "from_name": "Max Mustermann",
        "to": [{"email": "prof@example.org", "name": "Professor"}],
        "subject": "Frage zur Benotung",
        "body": "Die Note der Klausur ist aus meiner Sicht strittig.",
    }

    research = EmailArchiveOllamaResearch(
        skill_path=skill_path,
        llm_client=mock_llm,
        mail_parser=mock_parser,
    )
    result = research.research(archive_root, "Was wurde zur Benotung geschrieben?")

    assert result["model"] == "gemma4:e4b"
    assert result["skill_path"] == str(skill_path)
    assert len(result["emails"]) == 1
    assert result["emails"][0]["path"] == str(email_path.resolve())
    assert "Benotung" in result["report"]
    assert mock_llm.chat.call_count == 3
    assert "Nur das ausgewählte Archiv durchsuchen." in mock_llm.chat.call_args_list[0].kwargs["system_prompt"]
