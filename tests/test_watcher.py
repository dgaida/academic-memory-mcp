"""Tests für den rekursiven classifier_paths-Watchdog."""
import json
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path  # noqa: F401
from unittest.mock import MagicMock, patch

import pytest
import yaml

from mcp_university.crawler.watcher import (
    ClassifierPathLoader,
    IndexingHandler,
    MemoryIndexPathLoader,
    MemoryIndexUpdateQueue,
    MemoryOKFPathLoader,
    OKFUpdateQueue,
    RecursiveSummaryQueue,
    WatchdogTask,
    WatchdogRuntimeState,
    Watcher,
    enforce_primary_ollama_config,
    install_windows_startup_task,
    migrate_students_to_mail_semester,
)


@pytest.fixture
def mock_crawler(tmp_path):
    """Erstellt einen Crawler-Mock für Watchdog-Tests.

    Args:
        tmp_path: Temporärer pytest-Pfad.

    Returns:
        MagicMock: Vorbereiteter Crawler-Mock.
    """
    crawler = MagicMock()
    crawler.config.folders.supported_extensions = [".pdf", ".md", ".msg"]
    crawler.config.data_dir = tmp_path / "data"
    crawler.config.config_dir = tmp_path / "config"
    crawler.config.llm.base_url = "http://localhost:11434"
    crawler.config.llm.connection_timeout = 0.01
    crawler.config.okf.provider = "kiconnect"
    crawler.config.okf.model = "openai-gpt-5.6-sol"
    crawler.config.okf.fallback_model = "gemma4:31b-it"
    crawler.config.okf.base_url = None
    crawler.config.okf.temperature = 1.0
    crawler.config.okf.max_tokens = 8192
    crawler.config.okf.invalid_response_retries = 1
    crawler.config.embeddings.model = "BAAI/bge-m3"
    crawler.config.embeddings.chunk_size = 768
    crawler.config.embeddings.chunk_overlap = 128
    crawler.academic_parser = MagicMock()
    return crawler


def test_classifier_path_loader_loads_existing_unique_paths(tmp_path):
    """Testet das Laden und Deduplizieren existierender classifier_paths-Ordner."""
    first_root = tmp_path / "root_a"
    second_root = tmp_path / "root_b"
    first_root.mkdir()
    second_root.mkdir()
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    paths_file = config_dir / "classifier_paths.yaml"
    paths_file.write_text(
        yaml.safe_dump(
            {
                "class_paths": {
                    "A": str(first_root),
                    "A_Duplicate": str(first_root),
                    "B": str(second_root),
                    "Missing": str(tmp_path / "missing"),
                }
            }
        ),
        encoding="utf-8",
    )
    config = MagicMock()
    config.config_dir = config_dir

    loaded_paths = ClassifierPathLoader(config).load()

    assert loaded_paths == sorted([first_root.resolve(), second_root.resolve()], key=lambda item: str(item).lower())


def test_student_folder_moves_to_semester_of_oldest_sent_mail(tmp_path):
    """Verschiebt eine Person auch ohne Inbox in das Semester der ältesten SentItems-Mail."""
    archive_root = tmp_path / "archive"
    student_dir = archive_root / "2025_SoSe" / "Valentin"
    sent_dir = student_dir / "SentItems"
    sent_dir.mkdir(parents=True)
    mail_path = sent_dir / "20261115_120000 - Nachricht.msg"
    mail_path.write_bytes(b"mail")
    (student_dir.parent / ".Valentin_summary.md").write_text("Zusammenfassung", encoding="utf-8")
    parser = MagicMock()
    parser.mail_parser.get_email_details.return_value = {"date": "2026-11-15 12:00:00"}

    moved_count = migrate_students_to_mail_semester([archive_root], parser)

    target_student = archive_root / "2026_27_WS" / "Valentin"
    assert moved_count == 1
    assert (target_student / "SentItems" / mail_path.name).exists()
    assert not student_dir.exists()
    assert (target_student.parent / ".Valentin_summary.md").exists()


def test_student_folder_moves_back_to_older_semester(tmp_path):
    """Korrigiert auch einen Personenordner, dessen älteste Mail in einem früheren Semester liegt."""
    archive_root = tmp_path / "archive"
    inbox_dir = archive_root / "2026_27_WS" / "Valentin" / "Inbox"
    inbox_dir.mkdir(parents=True)
    mail_path = inbox_dir / "20250515_120000 - Nachricht.eml"
    mail_path.write_text("mail", encoding="utf-8")
    parser = MagicMock()
    parser.mail_parser.get_email_details.return_value = {"date": "2025-05-15"}

    moved_count = migrate_students_to_mail_semester([archive_root], parser)

    assert moved_count == 1
    assert (archive_root / "2025_SoSe" / "Valentin" / "Inbox" / mail_path.name).exists()


def test_memory_okf_path_loader_maps_memory_and_existing_okf_paths(tmp_path):
    """Testet die Ableitung eines OKF-Ziels pro eindeutigem Memory-Ordner."""
    first_memory = tmp_path / "module" / "Memory"
    second_memory = tmp_path / "pav" / "Memory"
    first_memory.mkdir(parents=True)
    second_memory.mkdir(parents=True)
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "classifier_memory_paths.yaml").write_text(
        yaml.safe_dump(
            {
                "class_paths": {
                    "Module": str(first_memory),
                    "PAV_A": str(second_memory.parent / "okf"),
                    "PAV_B": str(second_memory.parent / "okf"),
                }
            }
        ),
        encoding="utf-8",
    )
    config = MagicMock()
    config.config_dir = config_dir

    bundles = MemoryOKFPathLoader(config).load()

    assert bundles == {
        first_memory.resolve(): (first_memory.parent / "okf").resolve(),
        second_memory.resolve(): (second_memory.parent / "okf").resolve(),
    }


def test_okf_update_queue_rebuilds_changed_memory_bundle(mock_crawler, tmp_path):
    """Testet, dass eine PDF-Änderung genau das betroffene OKF-Bundle neu erzeugt."""
    memory_path = tmp_path / "subject" / "Memory"
    okf_path = tmp_path / "subject" / "okf"
    memory_path.mkdir(parents=True)
    changed_pdf = memory_path / "rules.pdf"
    changed_pdf.write_bytes(b"pdf")
    queue = OKFUpdateQueue(mock_crawler, {memory_path: okf_path}, debounce_seconds=0)
    queue.enqueue_path(changed_pdf)

    with patch.object(queue, "_rebuild") as rebuild:
        queue.process_due(force=True)

    rebuild.assert_called_once_with(memory_path.resolve(), okf_path.resolve())


def test_okf_queue_exposes_pending_and_current_task(mock_crawler, tmp_path):
    """Testet flüchtige Statusdaten einer laufenden OKF-Aufgabe."""
    memory_path = tmp_path / "subject" / "Memory"
    okf_path = tmp_path / "subject" / "okf"
    memory_path.mkdir(parents=True)
    changed_pdf = memory_path / "rules.pdf"
    changed_pdf.write_bytes(b"pdf")
    runtime_state = WatchdogRuntimeState()
    queue = OKFUpdateQueue(
        mock_crawler,
        {memory_path: okf_path},
        debounce_seconds=0,
        runtime_state=runtime_state,
    )
    queue.enqueue_path(changed_pdf)

    assert queue.pending_tasks_snapshot()[0].task_type == "okf"

    def assert_current_task(source_path, target_path):
        """Prüft den während des Rebuilds sichtbaren Status."""
        assert source_path == memory_path.resolve()
        assert target_path == okf_path.resolve()
        assert runtime_state.snapshot()["current_task"]["task_type"] == "okf"

    with patch.object(queue, "_rebuild", side_effect=assert_current_task):
        queue.process_due(force=True)

    assert runtime_state.snapshot()["current_task"] is None
    assert queue.pending_tasks_snapshot() == []


def test_runtime_state_keeps_persisted_memory_report(tmp_path):
    """Testet die defensiv kopierte Anzeige tatsächlich persistierter Chunks."""
    pdf_path = tmp_path / "Memory" / "rules.pdf"
    pdf_path.parent.mkdir()
    pdf_path.write_bytes(b"pdf")
    runtime_state = WatchdogRuntimeState()
    chunks = ["Erster Abschnitt", "Zweiter Abschnitt"]

    runtime_state.store_memory_report(
        {
            "source_file": str(pdf_path.resolve()),
            "index_name": "PAV",
            "index_path": str(tmp_path / "data" / "memory" / "PAV"),
            "embedding_model": "BAAI/bge-m3",
            "chunk_size": 768,
            "chunk_overlap": 128,
            "chunks": chunks,
            "status": "indexed",
            "qdrant_status": "persisted",
            "bm25_status": "persisted",
        }
    )
    chunks.append("Nachträgliche Änderung")
    snapshot = runtime_state.snapshot()

    assert snapshot["memory_files"][str(pdf_path.resolve())]["chunks"] == [
        "Erster Abschnitt",
        "Zweiter Abschnitt",
    ]
    assert snapshot["memory_files"][str(pdf_path.resolve())]["status"] == "indexed"


def test_runtime_state_exposes_multiple_current_tasks():
    """Testet die gleichzeitige Anzeige paralleler Watchdog-Aufgaben."""
    runtime_state = WatchdogRuntimeState()
    summary_task = WatchdogTask("summary", "archive", "Zusammenfassung", 1.0)
    memory_task = WatchdogTask("memory_index", "memory", "Indexierung", 2.0)

    runtime_state.begin_task(summary_task)
    runtime_state.begin_task(memory_task)

    snapshot = runtime_state.snapshot()
    assert [task["task_type"] for task in snapshot["current_tasks"]] == ["summary", "memory_index"]

    runtime_state.finish_task(summary_task)
    assert runtime_state.snapshot()["current_task"]["task_type"] == "memory_index"


def test_watcher_processes_summary_and_memory_index_in_parallel(mock_crawler, tmp_path):
    """Testet parallele Summary- und Memory-Verarbeitung vor dem OKF-Lauf."""
    watch_root = tmp_path / "watch"
    watch_root.mkdir()
    watcher = Watcher(mock_crawler, watch_roots=[watch_root], debounce_seconds=0)
    parallel_barrier = threading.Barrier(2)
    completed_updates = []

    def process_summary() -> None:
        """Synchronisiert den Testworker mit der Memory-Verarbeitung."""
        parallel_barrier.wait(timeout=1)
        completed_updates.append("summary")

    def process_memory() -> None:
        """Synchronisiert den Testworker mit der Summary-Verarbeitung."""
        parallel_barrier.wait(timeout=1)
        completed_updates.append("memory")

    watcher.queue.process_due = process_summary
    watcher.memory_index_queue.process_due = process_memory
    watcher.okf_queue.process_due = MagicMock(
        side_effect=lambda: completed_updates.append("okf")
    )

    with ThreadPoolExecutor(max_workers=2) as executor:
        watcher._process_due_updates(executor)

    assert set(completed_updates[:2]) == {"summary", "memory"}
    assert completed_updates[2] == "okf"


def test_watcher_uses_dedicated_parser_for_memory_index(mock_crawler, tmp_path):
    """Testet die Parser-Isolation zwischen Zusammenfassung und Memory-Worker."""
    watch_root = tmp_path / "watch"
    watch_root.mkdir()

    watcher = Watcher(mock_crawler, watch_roots=[watch_root], debounce_seconds=0)

    assert watcher.memory_index_queue.indexer.parser_factory is not mock_crawler.academic_parser


def test_memory_index_path_loader_resolves_shared_index(tmp_path):
    """Testet die Zuordnung geteilter Klassen zu einem Memory-Index."""
    memory_path = tmp_path / "pav" / "Memory"
    memory_path.mkdir(parents=True)
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "classifier_memory_paths.yaml").write_text(
        yaml.safe_dump(
            {"class_paths": {"PAV_A": str(memory_path), "PAV_B": str(memory_path.parent / "okf")}}
        ),
        encoding="utf-8",
    )
    config = MagicMock()
    config.config_dir = config_dir

    assert MemoryIndexPathLoader(config).load() == {memory_path.resolve(): "PAV"}


def test_memory_index_queue_persists_changed_file(mock_crawler, tmp_path):
    """Testet die persistente Indexierung und den GUI-Bericht einer Änderung."""
    memory_path = tmp_path / "subject" / "Memory"
    memory_path.mkdir(parents=True)
    changed_pdf = memory_path / "rules.pdf"
    changed_pdf.write_bytes(b"pdf")
    runtime_state = WatchdogRuntimeState()
    indexer = MagicMock()
    indexer.index_file.return_value = {
        "source_file": str(changed_pdf.resolve()),
        "index_name": "Subject",
        "index_path": str(tmp_path / "data" / "memory" / "Subject"),
        "embedding_model": "BAAI/bge-m3",
        "chunk_size": 768,
        "chunk_overlap": 128,
        "chunks": ["Persistierter Chunk"],
        "status": "indexed",
        "qdrant_status": "persisted",
        "bm25_status": "persisted",
    }
    queue = MemoryIndexUpdateQueue(
        indexer,
        {memory_path: "Subject"},
        [".pdf"],
        debounce_seconds=0,
        runtime_state=runtime_state,
    )

    queue.enqueue_path(changed_pdf)
    queue.process_due(force=True)

    indexer.index_file.assert_called_once_with("Subject", changed_pdf.absolute())
    report = runtime_state.snapshot()["memory_files"][str(changed_pdf.resolve())]
    assert report["chunks"] == ["Persistierter Chunk"]


def test_okf_rebuild_uses_dedicated_models_yaml_configuration(mock_crawler, tmp_path):
    """Testet, dass der Watchdog Provider und Modell der OKF-Konfiguration nutzt."""
    memory_path = tmp_path / "subject" / "Memory"
    okf_path = tmp_path / "subject" / "okf"
    memory_path.mkdir(parents=True)
    queue = OKFUpdateQueue(mock_crawler, {memory_path: okf_path}, debounce_seconds=0)

    with patch("okf.config.OKFConfig") as okf_config_class, patch("okf.pipeline.run_okf_pipeline"):
        queue._rebuild(memory_path, okf_path)

    assert okf_config_class.call_args.kwargs["api_choice"] == "kiconnect"
    assert okf_config_class.call_args.kwargs["llm"] == "openai-gpt-5.6-sol"
    assert okf_config_class.call_args.kwargs["fallback_model"] == "gemma4:31b-it"
    assert okf_config_class.call_args.kwargs["ollama_host"] is None
    assert okf_config_class.call_args.kwargs["temperature"] == 1.0
    assert okf_config_class.call_args.kwargs["max_tokens"] == 8192
    assert okf_config_class.call_args.kwargs["invalid_response_retries"] == 1


def test_indexing_handler_on_modified_enqueues_supported_file(mock_crawler, tmp_path):
    """Testet, dass geänderte unterstützte Dateien in die Queue gestellt werden."""
    root = tmp_path / "watch"
    root.mkdir()
    changed_file = root / "test.pdf"
    changed_file.write_text("content", encoding="utf-8")
    summary_queue = MagicMock()
    handler = IndexingHandler(mock_crawler, summary_queue)
    event = MagicMock()
    event.is_directory = False
    event.src_path = str(changed_file)

    handler.on_modified(event)

    summary_queue.enqueue_path.assert_called_once_with(changed_file)


def test_indexing_handler_on_modified_unsupported(mock_crawler, tmp_path):
    """Testet, dass nicht unterstützte Dateien ignoriert werden."""
    changed_file = tmp_path / "test.exe"
    changed_file.write_text("content", encoding="utf-8")
    summary_queue = MagicMock()
    handler = IndexingHandler(mock_crawler, summary_queue)
    event = MagicMock()
    event.is_directory = False
    event.src_path = str(changed_file)

    handler.on_modified(event)

    summary_queue.enqueue_path.assert_not_called()


def test_indexing_handler_on_deleted_allows_missing_supported_file(mock_crawler, tmp_path):
    """Testet, dass gelöschte unterstützte Dateien trotz fehlendem Pfad queued werden."""
    missing_file = tmp_path / "deleted.md"
    summary_queue = MagicMock()
    handler = IndexingHandler(mock_crawler, summary_queue)
    event = MagicMock()
    event.is_directory = False
    event.src_path = str(missing_file)

    handler.on_deleted(event)

    summary_queue.enqueue_path.assert_called_once_with(missing_file)


def test_indexing_handler_directory_event_enqueues_okf_update(mock_crawler, tmp_path):
    """Testet, dass Ordneränderungen einschließlich Löschungen OKF vormerken."""
    memory_path = tmp_path / "Memory"
    memory_path.mkdir()
    summary_queue = MagicMock()
    okf_queue = MagicMock()
    handler = IndexingHandler(mock_crawler, summary_queue, okf_queue)
    event = MagicMock()
    event.is_directory = True
    event.src_path = str(memory_path)

    handler.on_deleted(event)

    summary_queue.enqueue_path.assert_called_once_with(memory_path)
    okf_queue.enqueue_path.assert_called_once_with(memory_path)


def test_recursive_summary_queue_processes_when_ollama_available(mock_crawler, tmp_path):
    """Testet die rekursive Aktualisierung eines fälligen Queue-Eintrags."""
    root = tmp_path / "watch"
    root.mkdir()
    queue_path = tmp_path / "queue.json"
    summary_queue = RecursiveSummaryQueue(mock_crawler, [root], queue_path=queue_path, debounce_seconds=0)
    summary_queue.enqueue_path(root / "test.pdf")

    with patch.object(summary_queue, "is_ollama_available", return_value=True):
        summary_queue.process_due(force=True)

    mock_crawler._process_directory.assert_called_once_with(root.resolve())
    assert json.loads(queue_path.read_text(encoding="utf-8"))["pending_roots"] == []


def test_recursive_summary_queue_waits_when_ollama_unavailable(mock_crawler, tmp_path):
    """Testet, dass Queue-Einträge bei fehlendem Ollama erhalten bleiben."""
    root = tmp_path / "watch"
    root.mkdir()
    queue_path = tmp_path / "queue.json"
    summary_queue = RecursiveSummaryQueue(mock_crawler, [root], queue_path=queue_path, debounce_seconds=0)
    summary_queue.enqueue_path(root / "test.pdf")

    with patch.object(summary_queue, "is_ollama_available", return_value=False):
        summary_queue.process_due(force=True)

    mock_crawler._process_directory.assert_not_called()
    assert len(json.loads(queue_path.read_text(encoding="utf-8"))["pending_roots"]) == 1


def test_recursive_summary_queue_deduplicates_repeated_file_changes_when_unavailable(mock_crawler, tmp_path):
    """Testet, dass mehrfache Änderungen derselben Datei nur einen Queue-Eintrag erzeugen."""
    root = tmp_path / "watch"
    root.mkdir()
    queue_path = tmp_path / "queue.json"
    changed_file = root / "test.pdf"
    summary_queue = RecursiveSummaryQueue(mock_crawler, [root], queue_path=queue_path, debounce_seconds=0)

    summary_queue.enqueue_path(changed_file)
    summary_queue.enqueue_path(changed_file)
    with patch.object(summary_queue, "is_ollama_available", return_value=False):
        summary_queue.process_due(force=True)

    queue_data = json.loads(queue_path.read_text(encoding="utf-8"))
    mock_crawler._process_directory.assert_not_called()
    assert queue_data["pending_roots"] == [str(root.resolve()).lower()]


def test_enforce_primary_ollama_config_restores_models_yaml_values(tmp_path):
    """Testet, dass der Watchdog die primäre Ollama-Konfiguration aus models.yaml erzwingt."""
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "models.yaml").write_text(
        yaml.safe_dump({"llm": {"model": "primary:model", "base_url": "http://primary:11434"}}),
        encoding="utf-8",
    )
    config = MagicMock()
    config.config_dir = config_dir
    config.llm.model = "fallback:model"
    config.llm.base_url = "http://fallback:11434"

    result = enforce_primary_ollama_config(config)

    assert result.llm.model == "primary:model"
    assert result.llm.base_url == "http://primary:11434"


def test_watcher_start_schedules_classifier_roots(mock_crawler, tmp_path):
    """Testet, dass Watcher.start alle classifier_paths-Roots rekursiv registriert."""
    watch_root = tmp_path / "watch"
    watch_root.mkdir()
    with patch("mcp_university.crawler.watcher.Observer") as mock_observer_class:
        mock_observer = mock_observer_class.return_value
        watcher = Watcher(mock_crawler, watch_roots=[watch_root], debounce_seconds=0)

        with patch.object(watcher.queue, "process_due"):
            with patch("time.sleep", side_effect=KeyboardInterrupt):
                watcher.start()

        mock_observer.schedule.assert_called_once()
        assert mock_observer.schedule.call_args.kwargs["recursive"] is True
        mock_observer.start.assert_called_once()
        mock_observer.stop.assert_called_once()


def test_watcher_enqueues_initial_okf_build_for_existing_pdf(mock_crawler, tmp_path):
    """Testet die initiale OKF-Erzeugung für einen vorhandenen PDF-Memory-Ordner."""
    memory_path = tmp_path / "module" / "Memory"
    okf_path = tmp_path / "module" / "okf"
    memory_path.mkdir(parents=True)
    (memory_path / "regeln.pdf").write_bytes(b"pdf")

    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "classifier_memory_paths.yaml").write_text(
        yaml.safe_dump({"class_paths": {"BA_CPS": str(memory_path)}}),
        encoding="utf-8",
    )
    mock_crawler.config.config_dir = config_dir

    watcher = Watcher(mock_crawler, watch_roots=[memory_path], debounce_seconds=0)
    with patch.object(watcher.okf_queue, "enqueue_path") as enqueue_path:
        scheduled_count = watcher._enqueue_initial_okf_builds()

    assert scheduled_count == 1
    enqueue_path.assert_called_once_with(memory_path / "regeln.pdf")
    assert not okf_path.exists()


def test_watcher_enqueues_existing_memory_files_for_initial_sync(mock_crawler, tmp_path):
    """Testet die initiale Synchronisierung vorhandener Memory-Dateien."""
    memory_path = tmp_path / "module" / "Memory"
    memory_path.mkdir(parents=True)
    existing_pdf = memory_path / "regeln.pdf"
    ignored_file = memory_path / "bild.png"
    existing_pdf.write_bytes(b"pdf")
    ignored_file.write_bytes(b"png")
    watcher = Watcher(mock_crawler, watch_roots=[memory_path], debounce_seconds=0)
    watcher.memory_indexes = {memory_path: "BA_CPS"}

    with patch.object(watcher.memory_index_queue, "enqueue_path") as enqueue_path:
        scheduled_count = watcher._enqueue_initial_memory_indexing()

    assert scheduled_count == 1
    enqueue_path.assert_called_once_with(memory_path)


def test_watcher_does_not_enqueue_existing_or_non_pdf_okf(mock_crawler, tmp_path):
    """Testet, dass vorhandene Bundles und PDF-lose Ordner übersprungen werden."""
    existing_memory = tmp_path / "existing" / "Memory"
    existing_okf = tmp_path / "existing" / "okf"
    empty_memory = tmp_path / "empty" / "Memory"
    existing_memory.mkdir(parents=True)
    empty_memory.mkdir(parents=True)
    (existing_memory / "regeln.pdf").write_bytes(b"pdf")
    existing_okf.mkdir()
    (existing_okf / "index.md").write_text("# OKF", encoding="utf-8")

    watcher = Watcher(mock_crawler, watch_roots=[existing_memory, empty_memory], debounce_seconds=0)
    watcher.okf_bundles = {
        existing_memory: existing_okf,
        empty_memory: empty_memory.parent / "okf",
    }
    with patch.object(watcher.okf_queue, "enqueue_path") as enqueue_path:
        scheduled_count = watcher._enqueue_initial_okf_builds()

    assert scheduled_count == 0
    enqueue_path.assert_not_called()


def test_install_windows_startup_task_falls_back_to_user_startup_folder(tmp_path, monkeypatch):
    """Testet den Startup-Ordner-Fallback bei verweigertem schtasks-Zugriff."""
    appdata_path = tmp_path / "AppData" / "Roaming"
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    monkeypatch.setenv("APPDATA", str(appdata_path))

    config = MagicMock()
    config.data_dir = project_dir / "data"
    config.log_path = config.data_dir / "logs"

    denied_error = subprocess.CalledProcessError(
        returncode=1,
        cmd=["schtasks"],
        stderr="FEHLER: Zugriff verweigert",
    )

    with patch("mcp_university.crawler.watcher.os.name", "nt"):
        with patch("mcp_university.crawler.watcher.crawler_config_from_project", return_value=config):
            with patch("mcp_university.crawler.watcher.subprocess.run", side_effect=denied_error):
                startup_entry = install_windows_startup_task("MCP University Watchdog", project_dir, debug=True)

    assert startup_entry.exists()
    assert startup_entry.name == "MCP University Watchdog.cmd"
    assert "start_mcp_university_watchdog.cmd" in startup_entry.read_text(encoding="utf-8")
    startup_script = config.data_dir / "cache" / "start_mcp_university_watchdog.cmd"
    startup_content = startup_script.read_text(encoding="utf-8")
    assert "python.exe\" -u -m mcp_university.cli.main watch --debug --gui" in startup_content
    assert "watchdog-autostart.log" not in startup_content
    assert "pause" in startup_content
