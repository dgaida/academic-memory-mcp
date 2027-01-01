"""Tests für den Train-/Testdaten-Fallback leerer E-Mail-Klassenordner in Crawler und Watchdog."""

from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from mcp_university.crawler.crawler import Crawler
from mcp_university.crawler.watcher import Watcher


def _build_crawler_fixture(tmp_path: Path, class_dir: Path, train_dir: Path, test_dir: Path) -> Crawler:
    """Erstellt eine Crawler-Instanz mit temporären YAML-Konfigurationen und Mocks.

    Args:
        tmp_path (Path): Temporäres Testverzeichnis.
        class_dir (Path): Pfad zum leeren E-Mail-Klassenordner.
        train_dir (Path): Pfad zum simulierten Trainingsdatenordner.
        test_dir (Path): Pfad zum simulierten Testdatenordner.

    Returns:
        Crawler: Konfigurierter Crawler mit gemocktem Store, Parser, Summarizer und Index.
    """
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / "classifier_paths.yaml").write_text(
        f'class_paths:\n  Buchpublikation: "{class_dir.as_posix()}"\n',
        encoding="utf-8",
    )
    (config_dir / "train_test_folders.yaml").write_text(
        f'train_path: "{train_dir.as_posix()}"\ntest_path: "{test_dir.as_posix()}"\n',
        encoding="utf-8",
    )

    config = SimpleNamespace(
        config_dir=config_dir,
        data_dir=tmp_path / "data",
        folders=SimpleNamespace(
            exclude_patterns=[],
            supported_extensions=[".eml", ".msg", ".md", ".pdf"],
        ),
        llm=SimpleNamespace(connection_timeout=0.5, base_url="http://localhost:11434"),
    )

    store = MagicMock()
    store.upsert_folder.return_value = 1
    store.get_folder_files.return_value = []
    store.get_summary.return_value = None

    mail_parser = MagicMock()

    def _fake_details(file_path: Path) -> dict:
        """Liefert deterministische Zeitstempel aus dem Dateinamen."""
        stem_number = int(file_path.stem.split("_")[-1])
        return {"date": datetime(2026, 1, stem_number, 12, 0, tzinfo=timezone.utc)}

    mail_parser.get_email_details.side_effect = _fake_details
    academic_parser = MagicMock()
    academic_parser.mail_parser = mail_parser
    academic_parser.parse.side_effect = lambda file_path: f"Inhalt von {file_path.name}"

    summarizer = MagicMock()
    summarizer.summarize_file.side_effect = lambda name, content: f"Summary({name})"
    summarizer.summarize_folder.return_value = "# Gesamtübersicht\nZusammenfassung aus Train/Test."

    index = MagicMock()
    return Crawler(config, store, academic_parser, summarizer, index)


def test_empty_class_folder_summarizes_last_10_inbox_and_sent_from_train_test(
    tmp_path: Path,
) -> None:
    """Prüft, dass für einen leeren Klassenordner die je 10 neuesten Train-/Test-Mails genutzt werden."""
    class_dir = tmp_path / "Publikationen" / "Bücher" / "EMailArchiv"
    class_dir.mkdir(parents=True)

    train_dir = tmp_path / "MailTrainingData"
    test_dir = tmp_path / "MailTestData"
    inbox_train = train_dir / "Buchpublikation" / "Inbox"
    sent_test = test_dir / "Buchpublikation" / "SentItems"
    inbox_train.mkdir(parents=True)
    sent_test.mkdir(parents=True)

    for day in range(1, 13):
        (inbox_train / f"inbox_{day:02d}.eml").write_text("dummy", encoding="utf-8")
        (sent_test / f"sent_{day:02d}.eml").write_text("dummy", encoding="utf-8")

    crawler = _build_crawler_fixture(tmp_path, class_dir, train_dir, test_dir)
    folder_summary, changed = crawler._process_directory(class_dir)

    assert changed is True
    assert folder_summary == "# Gesamtübersicht\nZusammenfassung aus Train/Test."

    expected_summary_file = class_dir.parent / f".{class_dir.name}_summary.md"
    assert expected_summary_file.exists()

    summarized_names = [call.args[0] for call in crawler.summarizer.summarize_file.call_args_list]
    assert len(summarized_names) == 20
    # Nur die jeweils neuesten 10 (Tage 03..12), nicht 01 oder 02
    assert "inbox_12.eml" in summarized_names
    assert "inbox_03.eml" in summarized_names
    assert "inbox_02.eml" not in summarized_names
    assert "sent_12.eml" in summarized_names
    assert "sent_03.eml" in summarized_names
    assert "sent_01.eml" not in summarized_names


def test_empty_class_folder_skips_fallback_when_summary_exists_case_insensitive(
    tmp_path: Path,
) -> None:
    """Prüft, dass keine erneute Train-/Test-Zusammenfassung startet, wenn schon eine ._summary.md existiert."""
    class_dir = tmp_path / "Publikationen" / "Bücher" / "EMailArchiv"
    class_dir.mkdir(parents=True)
    (class_dir.parent / ".emailarchiv_summary.md").write_text("# Gesamtübersicht\nAlt.", encoding="utf-8")

    train_dir = tmp_path / "MailTrainingData"
    test_dir = tmp_path / "MailTestData"
    inbox_train = train_dir / "Buchpublikation" / "Inbox"
    inbox_train.mkdir(parents=True)
    (inbox_train / "inbox_01.eml").write_text("dummy", encoding="utf-8")

    crawler = _build_crawler_fixture(tmp_path, class_dir, train_dir, test_dir)
    folder_summary, changed = crawler._process_directory(class_dir)

    assert folder_summary is None
    assert changed is False
    crawler.summarizer.summarize_file.assert_not_called()
    crawler.summarizer.summarize_folder.assert_not_called()


def test_watcher_enqueues_empty_class_folders_without_summary(tmp_path: Path) -> None:
    """Prüft, dass der Watchdog leere Klassenordner ohne Summary-Datei initial vormerkt."""
    empty_without_summary = tmp_path / "Buchpublikation" / "EMailArchiv"
    empty_without_summary.mkdir(parents=True)

    empty_with_summary = tmp_path / "TH_Berufung" / "EMailArchiv"
    empty_with_summary.mkdir(parents=True)
    (empty_with_summary.parent / ".emailarchiv_summary.md").write_text(
        "# Gesamtübersicht\nVorhanden.",
        encoding="utf-8",
    )

    non_empty_without_summary = tmp_path / "Campus" / "EMailArchiv"
    non_empty_without_summary.mkdir(parents=True)
    (non_empty_without_summary / "mail.eml").write_text("dummy", encoding="utf-8")

    train_dir = tmp_path / "MailTrainingData"
    test_dir = tmp_path / "MailTestData"
    crawler = _build_crawler_fixture(tmp_path, empty_without_summary, train_dir, test_dir)
    watcher = Watcher(
        crawler=crawler,
        watch_roots=[empty_without_summary, empty_with_summary, non_empty_without_summary],
        queue_path=tmp_path / "queue.json",
    )

    enqueued_count = watcher._enqueue_initial_empty_class_summaries()
    assert enqueued_count == 1
    pending_paths = [Path(task.path) for task in watcher.queue.pending_tasks_snapshot()]
    assert pending_paths == [empty_without_summary.resolve()]
