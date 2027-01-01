"""Tests für die Dienste der Academic-Memory-Arbeitszentrale."""

from datetime import date
import json
from pathlib import Path
import sys
from unittest.mock import patch

from mcp_university.gui.dashboard_services import (
    EmailAddressStore,
    SummaryContextRetriever,
    build_file_tree,
    collect_dashboard_tasks,
    count_student_mails,
    load_email_clusters,
    load_web_sources,
    run_email_workflow,
    set_task_completed,
    web_sources_for_classes,
)


def test_address_store_accepts_only_full_addresses(tmp_path: Path) -> None:
    """Prüft Initialisierung, Normalisierung und Präfixsuche.

    Args:
        tmp_path: Temporäres Testverzeichnis.

    Returns:
        None.
    """
    source = tmp_path / "student_domains.md"
    source.write_text("@example.org\nMax.Mustermann@example.org\n", encoding="utf-8")
    store = EmailAddressStore(tmp_path / "addresses.db")

    assert store.initialize_from_domains_file(source) == 1
    assert store.add("ERIKA.MUSTERFRAU@example.org", "Erika Musterfrau") is True
    assert store.add("@invalid.example") is False
    assert [item["address"] for item in store.suggest("muster")] == [
        "erika.musterfrau@example.org",
        "max.mustermann@example.org",
    ]


def test_cluster_loader_preserves_all_defined_clusters(tmp_path: Path) -> None:
    """Prüft, dass alle definierten Cluster ohne Zusammenführung geladen werden.

    Args:
        tmp_path: Temporäres Testverzeichnis.

    Returns:
        None.
    """
    source = tmp_path / "clusters.json"
    source.write_text(
        json.dumps(
            {
                "clusters": [
                    {"name": f"Cluster {index}", "classes": [f"Class{index}"]}
                    for index in range(7)
                ]
                + [{"name": "Divers & Unklassifiziert", "classes": ["Divers"]}]
                + [{"name": "Divers", "classes": ["Overflow"]}]
            }
        ),
        encoding="utf-8",
    )

    clusters = load_email_clusters(source, {"Missing": tmp_path})

    assert len(clusters) == 9
    divers = next(cluster for cluster in clusters if cluster["name"] == "Divers & Unklassifiziert")
    assert divers["classes"] == ["Divers"]
    assert clusters[-1] == {"name": "Divers", "description": "", "classes": ["Overflow"]}


def test_web_sources_support_shared_and_multiple_links(tmp_path: Path) -> None:
    """Lädt geteilte Quellen sowie mehrere Links einer Klasse für die Arbeitszentrale.

    Args:
        tmp_path: Temporäres Testverzeichnis.

    Returns:
        None.
    """
    source = tmp_path / "web_sources.yaml"
    source.write_text(
        "ClassA:\n"
        "ClassB:\n"
        "  - url: https://example.org/shared\n"
        "    name: Gemeinsame Quelle\n"
        "  - url: https://example.org/second\n"
        "    name: Zweite Quelle\n"
        "ClassC:\n"
        "  url: https://example.org/shared\n"
        "  name: Duplikat\n",
        encoding="utf-8",
    )

    sources = load_web_sources(source)
    links = web_sources_for_classes(["ClassA", "ClassB", "ClassC"], sources)

    assert sources["ClassA"] == sources["ClassB"]
    assert links == [
        {"name": "Gemeinsame Quelle", "url": "https://example.org/shared"},
        {"name": "Zweite Quelle", "url": "https://example.org/second"},
    ]


def test_tasks_are_filtered_and_can_be_completed(tmp_path: Path) -> None:
    """Prüft Zeitfenster, überfällige Aufgaben und Markdown-Persistenz.

    Args:
        tmp_path: Temporäres Testverzeichnis.

    Returns:
        None.
    """
    todo_path = tmp_path / ".todos_overview.md"
    todo_path.write_text(
        "# Aufgaben\n\n- 2026-12-31: Überfällig\n- [ ] 2027-01-05: Bald\n- 2027-02-01: Später\n",
        encoding="utf-8",
    )

    tasks = collect_dashboard_tasks({"Testklasse": tmp_path}, date(2027, 1, 1), days=7)

    assert [task.text for task in tasks] == [
        "2026-12-31: Überfällig",
        "2027-01-05: Bald",
    ]
    set_task_completed(tasks[0])
    assert "- [x] 2026-12-31: Überfällig" in todo_path.read_text(encoding="utf-8")


def test_count_student_mails_separates_directions(tmp_path: Path) -> None:
    """Prüft den Workflow-Zähler für Inbox und SentItems.

    Args:
        tmp_path: Temporäres Testverzeichnis.

    Returns:
        None.
    """
    (tmp_path / "Inbox").mkdir()
    (tmp_path / "SentItems").mkdir()
    (tmp_path / "Inbox" / "one.msg").write_text("", encoding="utf-8")
    (tmp_path / "SentItems" / "two.eml").write_text("", encoding="utf-8")
    (tmp_path / "SentItems" / "ignore.txt").write_text("", encoding="utf-8")

    assert count_student_mails(tmp_path) == {"Inbox": 1, "SentItems": 1, "total": 2}


def test_file_tree_filter_keeps_matching_ancestors(tmp_path: Path) -> None:
    """Prüft die Dateinamensuche in der Explorer-Baumstruktur.

    Args:
        tmp_path: Temporäres Testverzeichnis.

    Returns:
        None.
    """
    matching_folder = tmp_path / "Semester"
    matching_folder.mkdir()
    (matching_folder / "Pruefungsordnung.pdf").write_text("", encoding="utf-8")
    (matching_folder / "unrelated.txt").write_text("", encoding="utf-8")

    tree = build_file_tree([tmp_path], query="pruefung")

    assert tree[0]["children"][0]["children"][0]["label"] == "Pruefungsordnung.pdf"
    assert len(tree[0]["children"][0]["children"]) == 1


def test_file_tree_attaches_parallel_summary_to_folder(tmp_path: Path) -> None:
    """Blendet parallele Summary-Dateien aus und hängt ihren Inhalt an den Ordner.

    Args:
        tmp_path: Temporäres Testverzeichnis.

    Returns:
        None.
    """
    semester = tmp_path / "2026_27_WS"
    semester.mkdir()
    summary = "Wichtige Informationen zum Wintersemester mit weiteren Details."
    (tmp_path / ".2026_27_WS_summary.md").write_text(summary, encoding="utf-8")

    tree = build_file_tree([tmp_path])
    root = tree[0]
    folder_node = root["children"][0]

    assert [child["label"] for child in root["children"]] == ["2026_27_WS"]
    assert folder_node["summary"] == summary
    assert folder_node["summary_preview"] == summary
    assert folder_node["summary_path"].endswith(".2026_27_WS_summary.md")


def test_file_tree_searches_folder_summary_content(tmp_path: Path) -> None:
    """Findet Ordner über Begriffe in der ausgeblendeten Zusammenfassung.

    Args:
        tmp_path: Temporäres Testverzeichnis.

    Returns:
        None.
    """
    semester = tmp_path / "Semester"
    semester.mkdir()
    (tmp_path / ".Semester_summary.md").write_text(
        "Enthält Hinweise zur Prüfungsanmeldung.",
        encoding="utf-8",
    )

    tree = build_file_tree([tmp_path], query="prüfungsanmeldung")

    assert tree[0]["children"][0]["label"] == "Semester"


def test_context_retriever_includes_summary_and_email_sources(tmp_path: Path) -> None:
    """Durchsucht lokale Zusammenfassungen und relevante E-Mail-Metadaten gemeinsam.

    Args:
        tmp_path: Temporäres Testverzeichnis.

    Returns:
        None.
    """
    summary_path = tmp_path / ".emails_summary.md"
    summary_path.write_text(
        "Prüfung Prüfung Prüfung und Terminplanung",
        encoding="utf-8",
    )
    retriever = SummaryContextRetriever(
        {"PAV": tmp_path},
        llm=type(
            "FakeLlm",
            (),
            {"chat": lambda self, messages: {"message": {"content": "Prüfung"}}},
        )(),
    )
    email_path = tmp_path / "20270101 - Prüfungstermin.msg"
    email_items = [
        {
            "email_class": "PAV",
            "path": str(email_path),
            "subject": "Prüfungstermin abstimmen",
            "date": "2027-01-01",
            "from": "student@example.org",
            "to": [],
        }
    ]

    hits = retriever.search("Prüfung", ["PAV"], top_k=5, email_items=email_items)

    assert {hit.source_kind for hit in hits} == {"Zusammenfassung", "E-Mail"}
    assert {hit.path for hit in hits} == {summary_path, email_path}


def test_run_email_workflow_passes_expected_process_sorted_emails_args(tmp_path: Path) -> None:
    """Prüft den Aufruf von process_sorted_emails.py aus der Arbeitszentrale.

    Args:
        tmp_path: Temporäres Testverzeichnis.

    Returns:
        None.
    """
    student_mails_root = tmp_path / "StudentMails"
    recorded_commands: list[list[str]] = []

    class FakeCompleted:
        returncode = 0

    def fake_run(command: list[str], **kwargs: object) -> FakeCompleted:
        recorded_commands.append(command)
        return FakeCompleted()

    with patch("mcp_university.gui.dashboard_services.subprocess.run", side_effect=fake_run):
        results = run_email_workflow(tmp_path, student_mails_root)

    assert results == [
        ("process_sorted_emails", 0),
        ("replenish_datasets", 0),
        ("suggest_temp_file_cleanup", 0),
    ]
    assert recorded_commands[0] == [
        sys.executable,
        "scripts/process_sorted_emails.py",
        "--config",
        str(Path("config") / "classifier_paths.yaml"),
        "--age-months",
        "3",
        "--use-mcp",
        str(student_mails_root),
    ]
