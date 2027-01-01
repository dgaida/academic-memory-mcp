"""Tests für die Konsolidierung offener Aufgaben in .todos_overview.md."""
import os
from datetime import datetime
from unittest.mock import MagicMock

from mcp_university.crawler.crawler import Crawler
from mcp_university.crawler.todos_overview import (
    TODOS_OVERVIEW_FILENAME,
    collect_open_tasks_for_class,
    extract_open_tasks_from_markdown,
    parse_leading_date,
    sort_todos_by_urgency,
    update_todos_overview_for_class,
)
from mcp_university.crawler.watcher import IndexingHandler, Watcher
from mcp_university.summarizer.engine import Summarizer
from mcp_university.utils.semester import get_previous_semester, get_semester


def test_get_previous_semester_covers_all_transitions():
    """Prüft die Berechnung des vorherigen Semesters für SoSe und WS.

    Returns:
        None: Der Test nutzt Assertions.
    """
    assert get_semester(datetime(2026, 12, 31)) == "2026_27_WS"
    assert get_previous_semester(datetime(2026, 12, 31)) == "2026_SoSe"

    assert get_semester(datetime(2027, 2, 15)) == "2026_27_WS"
    assert get_previous_semester(datetime(2027, 2, 15)) == "2026_SoSe"

    assert get_semester(datetime(2026, 6, 1)) == "2026_SoSe"
    assert get_previous_semester(datetime(2026, 6, 1)) == "2025_26_WS"


def test_extract_open_tasks_from_markdown_filters_done_and_placeholders():
    """Extrahiert nur offene Einträge aus dem Abschnitt 'Offene Aufgaben'.

    Returns:
        None: Der Test nutzt Assertions.
    """
    markdown = """# Ordner: Test
# Status
Aktiv
# Offene Aufgaben
- 2027-01-10: Gutachten erstellen
- [ ] Termin mit Max bestätigen
- [x] Bereits erledigt
- Keine
- ...
# Wichtige Dokumente
- Bericht.pdf
"""
    result = extract_open_tasks_from_markdown(markdown)

    assert result == [
        "2027-01-10: Gutachten erstellen",
        "Termin mit Max bestätigen",
    ]


def test_collect_open_tasks_reads_only_direct_current_and_previous_semester_summaries(tmp_path):
    """Berücksichtigt nur direkte *_summary.md im aktuellen und vorherigen Semester.

    Args:
        tmp_path (Path): Temporärer Testordner.

    Returns:
        None: Der Test nutzt Assertions.
    """
    ref_date = datetime(2026, 12, 31)
    class_dir = tmp_path / "BachelorThesis"
    current_sem = class_dir / "2026_27_WS"
    prev_sem = class_dir / "2026_SoSe"
    old_sem = class_dir / "2025_26_WS"
    nested = current_sem / "Mueller"
    for folder in (current_sem, prev_sem, old_sem, nested):
        folder.mkdir(parents=True)

    (current_sem / ".Mueller_summary.md").write_text(
        "# Offene Aufgaben\n- 2027-01-15: Arbeit korrigieren\n",
        encoding="utf-8",
    )
    (prev_sem / ".Schmidt_summary.md").write_text(
        "## Offene Aufgaben\n- 2026-09-01: Note eintragen\n",
        encoding="utf-8",
    )
    (old_sem / ".Alt_summary.md").write_text(
        "# Offene Aufgaben\n- 2025-11-01: Darf nicht erscheinen\n",
        encoding="utf-8",
    )
    (nested / ".emails_summary.md").write_text(
        "# Offene Aufgaben\n- 2027-01-01: Unterordner ignorieren\n",
        encoding="utf-8",
    )

    tasks, semesters = collect_open_tasks_for_class(class_dir, reference_date=ref_date)

    assert semesters == ["2026_SoSe", "2026_27_WS"]
    assert tasks == [
        "2026-09-01: Note eintragen",
        "2027-01-15: Arbeit korrigieren",
    ]


def test_parse_leading_date_and_sort_todos_by_urgency():
    """Normalisiert führende Daten und sortiert dringende Aufgaben nach oben.

    Returns:
        None: Der Test nutzt Assertions.
    """
    parsed_date, normalized = parse_leading_date("15.01.2027 - Abgabe prüfen")
    assert parsed_date is not None
    assert normalized == "2027-01-15: Abgabe prüfen"

    raw_llm_output = """- Aufgabe ohne Datum B
- 2027-02-01: Spätere Frist
- 15.01.2027: Frühere Frist
- **2026-12-20**: Überfällige Aufgabe
- Aufgabe ohne Datum A
- 2027-01-15: Frühere Frist
"""
    sorted_tasks = sort_todos_by_urgency(raw_llm_output)

    assert sorted_tasks == [
        "2026-12-20: Überfällige Aufgabe",
        "2027-01-15: Frühere Frist",
        "2027-02-01: Spätere Frist",
        "Aufgabe ohne Datum A",
        "Aufgabe ohne Datum B",
    ]


def test_update_todos_overview_writes_sorted_file(tmp_path):
    """Schreibt die konsolidierte und sortierte .todos_overview.md in den Klassenordner.

    Args:
        tmp_path (Path): Temporärer Testordner.

    Returns:
        None: Der Test nutzt Assertions.
    """
    ref_date = datetime(2026, 12, 31)
    class_dir = tmp_path / "MasterThesis"
    sem_dir = class_dir / "2026_27_WS"
    sem_dir.mkdir(parents=True)
    (sem_dir / ".Test_summary.md").write_text(
        "# Offene Aufgaben\n- 2027-03-01: Vortrag planen\n- 2027-01-10: Expose lesen\n",
        encoding="utf-8",
    )

    summarizer = MagicMock()
    summarizer.consolidate_todos.return_value = (
        "- 2027-03-01: Vortrag planen\n"
        "- 2027-01-10: Expose lesen\n"
    )

    overview_path = update_todos_overview_for_class(class_dir, summarizer, reference_date=ref_date)

    assert overview_path == class_dir / TODOS_OVERVIEW_FILENAME
    assert overview_path.exists()
    content = overview_path.read_text(encoding="utf-8")
    assert content.index("2027-01-10: Expose lesen") < content.index("2027-03-01: Vortrag planen")


def test_update_todos_overview_preserves_existing_file_on_llm_failure(tmp_path):
    """Behält eine bestehende .todos_overview.md, wenn das LLM None liefert.

    Args:
        tmp_path (Path): Temporärer Testordner.

    Returns:
        None: Der Test nutzt Assertions.
    """
    ref_date = datetime(2026, 12, 31)
    class_dir = tmp_path / "MasterThesis"
    sem_dir = class_dir / "2026_27_WS"
    sem_dir.mkdir(parents=True)
    (sem_dir / ".Test_summary.md").write_text(
        "# Offene Aufgaben\n- 2027-01-10: Expose lesen\n",
        encoding="utf-8",
    )
    overview_path = class_dir / TODOS_OVERVIEW_FILENAME
    overview_path.write_text("vorheriger Stand\n", encoding="utf-8")
    os.utime(overview_path, (1_700_000_000, 1_700_000_000))
    os.utime(
        sem_dir / ".Test_summary.md",
        (1_700_000_001, 1_700_000_001),
    )

    summarizer = MagicMock()
    summarizer.consolidate_todos.return_value = None

    result = update_todos_overview_for_class(class_dir, summarizer, reference_date=ref_date)

    assert result is None
    assert overview_path.read_text(encoding="utf-8") == "vorheriger Stand\n"


def test_update_todos_overview_skips_when_overview_is_not_older(tmp_path):
    """Überspringt eine Übersicht, die mindestens so neu wie ihre neueste Summary ist.

    Args:
        tmp_path (Path): Temporärer Testordner.

    Returns:
        None: Der Test nutzt Assertions.
    """
    ref_date = datetime(2026, 12, 31)
    class_dir = tmp_path / "MasterThesis"
    sem_dir = class_dir / "2026_27_WS"
    sem_dir.mkdir(parents=True)
    summary_path = sem_dir / ".Test_summary.md"
    summary_path.write_text(
        "# Offene Aufgaben\n- 2027-01-10: Expose lesen\n",
        encoding="utf-8",
    )
    overview_path = class_dir / TODOS_OVERVIEW_FILENAME
    overview_path.write_text("aktueller Stand\n", encoding="utf-8")
    os.utime(summary_path, (1_700_000_000, 1_700_000_000))
    os.utime(overview_path, (1_700_000_001, 1_700_000_001))
    summarizer = MagicMock()

    result = update_todos_overview_for_class(
        class_dir,
        summarizer,
        reference_date=ref_date,
    )

    assert result is None
    assert overview_path.read_text(encoding="utf-8") == "aktueller Stand\n"
    summarizer.consolidate_todos.assert_not_called()


def test_indexing_handler_ignores_todos_overview_file(tmp_path):
    """Verhindert Re-Triggering durch Erstellen oder Ändern von .todos_overview.md.

    Args:
        tmp_path (Path): Temporärer Testordner.

    Returns:
        None: Der Test nutzt Assertions.
    """
    crawler = MagicMock()
    crawler.config.folders.supported_extensions = [".md", ".pdf"]
    summary_queue = MagicMock()
    okf_queue = MagicMock()
    memory_queue = MagicMock()
    handler = IndexingHandler(crawler, summary_queue, okf_queue, memory_queue)
    overview_path = tmp_path / TODOS_OVERVIEW_FILENAME
    overview_path.write_text("- Aufgabe\n", encoding="utf-8")

    created_event = MagicMock(is_directory=False, src_path=str(overview_path))
    modified_event = MagicMock(is_directory=False, src_path=str(tmp_path / ".TODOS_OVERVIEW.MD"))
    handler.on_created(created_event)
    handler.on_modified(modified_event)

    summary_queue.enqueue_path.assert_not_called()
    okf_queue.enqueue_path.assert_not_called()
    memory_queue.enqueue_path.assert_not_called()


def test_crawler_process_directory_ignores_todos_overview_file(tmp_path):
    """Prüft, dass der Crawler/Summarizer .todos_overview.md beim Einlesen ignoriert.

    Args:
        tmp_path (Path): Temporärer Testordner.

    Returns:
        None: Der Test nutzt Assertions.
    """
    config = MagicMock()
    config.folders.supported_extensions = [".md"]
    config.folders.exclude_patterns = []
    store = MagicMock()
    store.upsert_folder.return_value = 1
    store.get_folder_files.return_value = []
    store.get_summary.return_value = None
    parser = MagicMock()
    summarizer = MagicMock()
    index = MagicMock()

    class_dir = tmp_path / "EmailClass"
    class_dir.mkdir()
    (class_dir / TODOS_OVERVIEW_FILENAME).write_text("- 2027-01-10: Aufgabe\n", encoding="utf-8")

    crawler = Crawler(config, store, parser, summarizer, index)
    crawler._process_directory(class_dir)

    parser.parse.assert_not_called()
    summarizer.summarize_file.assert_not_called()
    summarizer.summarize_folder.assert_not_called()


def test_summarizer_prompts_require_deadline_or_email_date():
    """Prüft, dass Summary-Prompts Deadline, E-Mail-Datum und Zuständigkeit verlangen.

    Returns:
        None: Der Test nutzt Assertions.
    """
    summarizer = Summarizer.__new__(Summarizer)
    summarizer.owner_name = "Daniel Gaida"
    summarizer._chat_request = MagicMock(return_value="ok")

    summarizer.summarize_folder("Test", ["Eintrag"])
    folder_prompt = summarizer._chat_request.call_args.args[1]
    assert "Deadline" in folder_prompt
    assert "YYYY-MM-DD" in folder_prompt
    assert "Zuständig" in folder_prompt
    assert "Daniel Gaida" in folder_prompt

    summarizer.summarize_email_conversation("Test", "Mailinhalt")
    conv_prompt = summarizer._chat_request.call_args.args[1]
    assert "Deadline" in conv_prompt
    assert "YYYY-MM-DD" in conv_prompt
    assert "Zuständig" in conv_prompt
    assert "Daniel Gaida" in conv_prompt

    summarizer._summarize_email("mail.msg", "Mailinhalt")
    email_prompt = summarizer._chat_request.call_args.args[1]
    assert "Deadline" in email_prompt
    assert "YYYY-MM-DD" in email_prompt
    assert "Zuständig" in email_prompt

    summarizer.consolidate_todos("Test", ["2027-01-10: [Zuständig: Daniel Gaida] Prüfen"], owner_name="Daniel Gaida")
    consolidate_prompt = summarizer._chat_request.call_args.args[1]
    assert "Daniel Gaida" in consolidate_prompt
    assert "AUSSCHLIESSLICH" in consolidate_prompt


def test_watcher_initial_todos_overview_runs_when_ollama_available(tmp_path):
    """Führt initiale TODO-Übersichten im Watchdog für alle Watch-Roots aus.

    Args:
        tmp_path (Path): Temporärer Testordner.

    Returns:
        None: Der Test nutzt Assertions.
    """
    class_dir = tmp_path / "BachelorThesis"
    sem_dir = class_dir / "2026_27_WS"
    sem_dir.mkdir(parents=True)
    (sem_dir / ".Test_summary.md").write_text(
        "# Offene Aufgaben\n- 2027-01-10: Aufgabe\n",
        encoding="utf-8",
    )

    crawler = MagicMock()
    crawler.config.folders.supported_extensions = [".md", ".pdf"]
    crawler.config.data_dir = tmp_path / "data"
    crawler.config.config_dir = tmp_path / "config"
    crawler.config.llm.base_url = "http://localhost:11434"
    crawler.config.llm.connection_timeout = 0.01
    crawler.summarizer.consolidate_todos.return_value = "- 2027-01-10: Aufgabe\n"

    watcher = Watcher(crawler, watch_roots=[class_dir], debounce_seconds=0)
    watcher.queue.is_ollama_available = MagicMock(return_value=True)
    assert watcher._enqueue_initial_todos_overviews() == 1

    watcher._process_pending_todos_overviews()

    assert (class_dir / TODOS_OVERVIEW_FILENAME).exists()
    assert watcher._pending_todos_roots == []
