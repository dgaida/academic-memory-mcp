"""Tests for test_crawler.py."""
from datetime import datetime, timedelta
from unittest.mock import MagicMock

import yaml

from mcp_university.crawler.crawler import Crawler
from mcp_university.config import Config

def test_crawler_file_processing(tmp_path):
    """Test function docstring."""
    config = Config()
    config.folders.folders = [str(tmp_path)]
    store = MagicMock()
    parser = MagicMock()
    summarizer = MagicMock()
    index = MagicMock()

    # Setup mocks
    parser.parse.return_value = "content"
    summarizer.summarize_file.return_value = "# Summary"
    store.get_file.return_value = None

    crawler = Crawler(config, store, parser, summarizer, index)

    test_file = tmp_path / "test.txt"
    test_file.write_text("hello")

    summary, changed = crawler._process_file(test_file, 1)

    assert summary == "# Summary"
    assert store.upsert_file.called
    assert index.add_document.called

def test_crawler_folder_summary_file_creation(tmp_path):
    """Testet die Erstellung der versteckten Ordner-Zusammenfassungsdatei."""
    root_path = tmp_path / "root"
    sub_path = root_path / "subdir"
    sub_path.mkdir(parents=True)

    config = MagicMock()
    config.folders.folders = [str(sub_path)]
    config.folders.supported_extensions = [".txt"]
    config.folders.exclude_patterns = []

    store = MagicMock()
    parser = MagicMock()
    summarizer = MagicMock()
    index = MagicMock()

    # Mock behavior
    test_file = sub_path / "test.txt"
    test_file.write_text("content")

    parser.parse.return_value = "parsed content"
    summarizer.summarize_file.return_value = "file summary"
    summarizer.summarize_folder.return_value = "folder summary content"
    store.get_file.return_value = None
    store.upsert_folder.return_value = 1
    store.upsert_file.return_value = 10

    crawler = Crawler(config, store, parser, summarizer, index)

    # Process the directory
    crawler._process_directory(sub_path)

    # Verify summary file creation
    # Since we passed sub_path and no parent_id, it is treated as a root folder.
    # It should save in the parent as .subdir_summary.md
    expected_summary_path = root_path / ".subdir_summary.md"
    assert expected_summary_path.exists()
    assert expected_summary_path.read_text() == "folder summary content"


def test_dataset_email_collection_filters_one_year_and_logs_count(tmp_path, caplog):
    """Testet die einjährige Train-/Test-Mailgrenze und die Konsolenausgabe.

    Args:
        tmp_path: Temporärer pytest-Pfad.
        caplog: Pytest-Logging-Fixture.

    Returns:
        None
    """
    archive_root = tmp_path / "archive"
    student_dir = archive_root / "ClassA" / "2026_SoSe" / "Student"
    (student_dir / "Inbox").mkdir(parents=True)
    archive_mail = student_dir / "Inbox" / "archive.msg"
    archive_mail.write_text("archive")
    dataset_root = tmp_path / "train"
    dataset_inbox = dataset_root / "ClassA" / "Inbox" / "Student"
    dataset_inbox.mkdir(parents=True)
    recent_mail = dataset_inbox / "recent.msg"
    old_mail = dataset_inbox / "old.msg"
    recent_mail.write_text("recent")
    old_mail.write_text("old")

    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "classifier_paths.yaml").write_text(
        yaml.safe_dump({"class_paths": {"ClassA": str(archive_root / "ClassA")}}),
        encoding="utf-8",
    )
    (config_dir / "train_test_folders.yaml").write_text(
        yaml.safe_dump({"train_path": str(dataset_root)}),
        encoding="utf-8",
    )

    config = MagicMock()
    config.config_dir = config_dir
    parser = MagicMock()
    parser.mail_parser.get_email_details.side_effect = lambda path: {
        "date": datetime.now() - timedelta(days=30 if path.name == "recent.msg" else 366),
        "from_email": "student@example.org",
        "to": [],
        "cc": [],
    }
    crawler = Crawler(config, MagicMock(), parser, MagicMock(), MagicMock())

    with caplog.at_level("INFO"):
        files = crawler._find_dataset_email_files(student_dir, "Inbox")

    assert files == [recent_mail]
    assert "1 passende Mails gefunden und berücksichtigt" in caplog.text


def test_dataset_email_summary_is_added_to_inbox_summary(tmp_path):
    """Testet, dass aktuelle Dataset-Mails in die Inbox-Zusammenfassung eingehen.

    Args:
        tmp_path: Temporärer pytest-Pfad.

    Returns:
        None
    """
    student_dir = tmp_path / "archive" / "ClassA" / "2026_SoSe" / "Student"
    inbox_dir = student_dir / "Inbox"
    inbox_dir.mkdir(parents=True)
    archive_mail = inbox_dir / "archive.msg"
    archive_mail.write_text("archive")
    dataset_mail = tmp_path / "train" / "ClassA" / "Inbox" / "Student" / "mail.msg"
    dataset_mail.parent.mkdir(parents=True)
    dataset_mail.write_text("mail")
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "classifier_paths.yaml").write_text(
        yaml.safe_dump({"class_paths": {"ClassA": str(tmp_path / "archive" / "ClassA")}}),
        encoding="utf-8",
    )
    (config_dir / "train_test_folders.yaml").write_text(
        yaml.safe_dump({"train_path": str(tmp_path / "train")}),
        encoding="utf-8",
    )

    config = MagicMock()
    config.config_dir = config_dir
    config.folders.exclude_patterns = []
    config.folders.supported_extensions = [".msg"]
    parser = MagicMock()
    parser.mail_parser.get_email_details.side_effect = lambda path: {
        "date": datetime.now(),
        "from_email": "student@example.org",
        "to": [{"email": "student@example.org"}],
        "cc": [],
    }
    parser.mail_parser.parse.return_value = "parsed dataset mail"
    summarizer = MagicMock()
    summarizer.summarize_file.return_value = "dataset summary"
    summarizer.summarize_folder.return_value = "inbox summary"
    store = MagicMock()
    store.upsert_folder.return_value = 1
    crawler = Crawler(config, store, parser, summarizer, MagicMock())

    crawler._process_directory(inbox_dir)

    assert "dataset summary" in summarizer.summarize_folder.call_args.args[1][0]


def test_student_with_real_inbox_and_virtual_sentitems_gets_combined_summary(tmp_path):
    """Testet kombinierte Summary nach Prüfung realer und virtueller Richtungen.

    Args:
        tmp_path: Temporärer pytest-Pfad.

    Returns:
        None
    """
    student_dir = tmp_path / "archive" / "ClassA" / "2026_SoSe" / "Student"
    inbox_dir = student_dir / "Inbox"
    inbox_dir.mkdir(parents=True)
    (inbox_dir / "inbox.msg").write_text("inbox")
    virtual_sent = tmp_path / "train" / "ClassA" / "SentItems" / "sent.msg"
    virtual_sent.parent.mkdir(parents=True)
    virtual_sent.write_text("sent")
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "classifier_paths.yaml").write_text(
        yaml.safe_dump({"class_paths": {"ClassA": str(tmp_path / "archive" / "ClassA")}}),
        encoding="utf-8",
    )
    (config_dir / "train_test_folders.yaml").write_text(
        yaml.safe_dump({"train_path": str(tmp_path / "train")}), encoding="utf-8"
    )
    config = MagicMock()
    config.config_dir = config_dir
    config.folders.exclude_patterns = []
    config.folders.supported_extensions = [".msg"]
    config.folders.summarize_emails_individually = False
    config.user.email = "prof@example.org"
    parser = MagicMock()
    parser.mail_parser.get_email_details.side_effect = lambda path: {
        "date": datetime.now(),
        "from_email": "student@example.org" if path.name == "inbox.msg" else "prof@example.org",
        "from_name": "Student",
        "to": [{"email": "student@example.org", "name": "Student"}],
        "cc": [],
    }
    parser.mail_parser.parse.return_value = "mail content"
    summarizer = MagicMock()
    summarizer.summarize_email_conversation.return_value = "combined"
    summarizer.summarize_folder.return_value = "folder"
    store = MagicMock()
    store.upsert_folder.return_value = 1
    store._get_connection.return_value.execute.return_value.fetchone.return_value = None
    crawler = Crawler(config, store, parser, summarizer, MagicMock())

    crawler._process_directory(student_dir)

    assert (student_dir / ".emails_summary.md").exists()
    assert not (student_dir / ".Inbox_summary.md").exists()


def test_student_with_only_inbox_gets_inbox_summary_after_sentitems_check(tmp_path, caplog):
    """Testet Inbox-Summary erst nach erfolgloser virtueller SentItems-Prüfung.

    Args:
        tmp_path: Temporärer pytest-Pfad.
        caplog: Pytest-Logging-Fixture.

    Returns:
        None
    """
    student_dir = tmp_path / "archive" / "ClassA" / "2026_SoSe" / "Student"
    inbox_dir = student_dir / "Inbox"
    inbox_dir.mkdir(parents=True)
    (inbox_dir / "inbox.msg").write_text("inbox")
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "classifier_paths.yaml").write_text(
        yaml.safe_dump({"class_paths": {"ClassA": str(tmp_path / "archive" / "ClassA")}}),
        encoding="utf-8",
    )
    (config_dir / "train_test_folders.yaml").write_text("{}", encoding="utf-8")
    config = MagicMock()
    config.config_dir = config_dir
    config.folders.exclude_patterns = []
    config.folders.supported_extensions = [".msg"]
    config.user.email = "prof@example.org"
    parser = MagicMock()
    parser.mail_parser.get_email_details.return_value = {
        "date": datetime.now(), "from_email": "student@example.org", "to": [], "cc": []
    }
    parser.mail_parser.parse.return_value = "mail content"
    summarizer = MagicMock()
    summarizer.summarize_email_conversation.return_value = "inbox only"
    summarizer.summarize_folder.return_value = "folder"
    store = MagicMock()
    store.upsert_folder.return_value = 1
    crawler = Crawler(config, store, parser, summarizer, MagicMock())

    with caplog.at_level("INFO"):
        crawler._process_directory(student_dir)

    assert (student_dir / ".Inbox_summary.md").exists()
    assert not (student_dir / ".emails_summary.md").exists()
    assert "Inbox=1, SentItems=0" in caplog.text
