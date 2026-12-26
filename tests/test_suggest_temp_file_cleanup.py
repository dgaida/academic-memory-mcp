"""Tests für die Ordnerbereinigung in suggest_temp_file_cleanup."""

import os
from pathlib import Path

from pytest import CaptureFixture

from scripts.suggest_temp_file_cleanup import (
    DeletionCandidate,
    delete_candidates,
    filter_persistent_exclusions,
    load_persistent_exclusions,
    print_persistent_exclusions,
    save_persistent_exclusions,
    scan_roots,
)


def test_orphaned_folder_summary_file_is_deleted(tmp_path: Path) -> None:
    """Prüft, dass verwaiste Ordner-Zusammenfassungen vorgeschlagen und gelöscht werden.

    Args:
        tmp_path (Path): Temporärer Testordner.

    Returns:
        None: Der Test prüft per assert.
    """
    orphaned_summary = tmp_path / ".2024_SoSe_summary.md"
    orphaned_summary.write_text("x", encoding="utf-8")
    orphaned_named_summary = tmp_path / ".Beutel_summary.md"
    orphaned_named_summary.write_text("x", encoding="utf-8")

    existing_folder = tmp_path / "2025_WiSe"
    existing_folder.mkdir()
    (existing_folder / "keep.txt").write_text("x", encoding="utf-8")
    existing_summary = tmp_path / ".2025_WiSe_summary.md"
    existing_summary.write_text("x", encoding="utf-8")

    generic_summary = tmp_path / ".emails_summary.md"
    generic_summary.write_text("x", encoding="utf-8")
    inbox_summary = tmp_path / ".Inbox_summary.md"
    inbox_summary.write_text("x", encoding="utf-8")
    sent_items_summary = tmp_path / ".SentItems_summary.md"
    sent_items_summary.write_text("x", encoding="utf-8")

    candidates, _ = scan_roots([tmp_path], age_months=4, unnamed_attachment_kb=10)
    file_candidates = [candidate for candidate in candidates if not candidate.is_folder]
    assert [candidate.path for candidate in file_candidates] == [orphaned_summary, orphaned_named_summary]

    deleted_count, error_count = delete_candidates(candidates, set())
    assert (deleted_count, error_count) == (2, 0)
    assert not orphaned_summary.exists()
    assert not orphaned_named_summary.exists()
    assert existing_summary.exists()
    assert generic_summary.exists()
    assert inbox_summary.exists()
    assert sent_items_summary.exists()


def test_orphaned_folder_summary_file_is_found_recursively(tmp_path: Path) -> None:
    """Prüft, dass verwaiste Ordner-Zusammenfassungen in Unterordnern gefunden werden.

    Args:
        tmp_path (Path): Temporärer Testordner.

    Returns:
        None: Der Test prüft per assert.
    """
    archive_root = tmp_path / "EMailArchiv"
    semester_folder = archive_root / "2022_23_WS"
    semester_folder.mkdir(parents=True)
    (semester_folder / "keep.txt").write_text("x", encoding="utf-8")
    orphaned_summary = semester_folder / ".Beutel_summary.md"
    orphaned_summary.write_text("x", encoding="utf-8")

    candidates, _ = scan_roots([archive_root], age_months=4, unnamed_attachment_kb=10)
    assert orphaned_summary in [candidate.path for candidate in candidates]


def test_okf_summary_next_to_memory_and_okf_is_deleted(tmp_path: Path) -> None:
    """Prüft die Bereinigung der OKF-Zusammenfassung einer E-Mailklasse.

    Args:
        tmp_path (Path): Temporärer Testordner.

    Returns:
        None: Der Test prüft den Löschvorschlag und die Löschung.
    """
    (tmp_path / "Memory").mkdir()
    (tmp_path / "okf").mkdir()
    okf_summary = tmp_path / ".okf_summary.md"
    okf_summary.write_text("x", encoding="utf-8")

    candidates, _ = scan_roots([tmp_path], age_months=4, unnamed_attachment_kb=10)

    assert okf_summary in [candidate.path for candidate in candidates]
    okf_candidates = [candidate for candidate in candidates if candidate.path == okf_summary]
    deleted_count, error_count = delete_candidates(okf_candidates, set())
    assert (deleted_count, error_count) == (1, 0)
    assert not okf_summary.exists()


def test_okf_summary_without_memory_is_kept(tmp_path: Path) -> None:
    """Prüft, dass eine OKF-Zusammenfassung außerhalb einer E-Mailklasse bleibt.

    Args:
        tmp_path (Path): Temporärer Testordner.

    Returns:
        None: Der Test prüft, dass kein Löschvorschlag entsteht.
    """
    (tmp_path / "okf").mkdir()
    okf_summary = tmp_path / ".okf_summary.md"
    okf_summary.write_text("x", encoding="utf-8")

    candidates, _ = scan_roots([tmp_path], age_months=4, unnamed_attachment_kb=10)

    assert okf_summary not in [candidate.path for candidate in candidates]


def test_extracted_email_markdown_with_msg_is_deleted(tmp_path: Path) -> None:
    """Prüft, dass extrahierte Mail-Markdowns bei vorhandener MSG vorgeschlagen werden.

    Args:
        tmp_path (Path): Temporärer Testordner.

    Returns:
        None: Der Test prüft per assert.
    """
    email_name = "20261116_234523 - Re_ AW_ Praxisprojekt"
    msg_file = tmp_path / f"{email_name}.msg"
    extracted_markdown = tmp_path / f"{email_name}_extracted.md"
    msg_file.write_text("msg", encoding="utf-8")
    extracted_markdown.write_text("markdown", encoding="utf-8")

    unmatched_markdown = tmp_path / "20261117_123456 - Ohne Original_extracted.md"
    unmatched_markdown.write_text("markdown", encoding="utf-8")
    invalid_name = tmp_path / "Praxisprojekt_extracted.md"
    invalid_name.write_text("markdown", encoding="utf-8")
    (tmp_path / "Praxisprojekt.msg").write_text("msg", encoding="utf-8")

    candidates, _ = scan_roots([tmp_path], age_months=4, unnamed_attachment_kb=10)
    file_candidates = [candidate.path for candidate in candidates if not candidate.is_folder]
    assert file_candidates == [extracted_markdown]

    deleted_count, error_count = delete_candidates(candidates, set())
    assert (deleted_count, error_count) == (1, 0)
    assert not extracted_markdown.exists()
    assert msg_file.exists()
    assert unmatched_markdown.exists()
    assert invalid_name.exists()


def test_folder_with_only_generated_md_files_is_deleted(tmp_path: Path) -> None:
    """Prüft, dass Ordner mit ausschließlich .*.md-Dateien vorgeschlagen und gelöscht werden.

    Args:
        tmp_path (Path): Temporärer Testordner.

    Returns:
        None: Der Test prüft per assert.
    """
    only_generated = tmp_path / "only_generated"
    only_generated.mkdir()
    (only_generated / ".emails_summary.md").write_text("x", encoding="utf-8")

    mixed = tmp_path / "mixed"
    mixed.mkdir()
    (mixed / ".emails_summary.md").write_text("x", encoding="utf-8")
    (mixed / "keep.pdf").write_text("x", encoding="utf-8")

    with_subfolder = tmp_path / "with_subfolder"
    (with_subfolder / "child").mkdir(parents=True)
    (with_subfolder / "child" / "keep.txt").write_text("x", encoding="utf-8")
    (with_subfolder / ".emails_summary.md").write_text("x", encoding="utf-8")

    empty = tmp_path / "empty"
    empty.mkdir()

    candidates, _ = scan_roots([tmp_path], age_months=4, unnamed_attachment_kb=10)
    folder_candidates = [candidate for candidate in candidates if candidate.is_folder]
    assert [candidate.path for candidate in folder_candidates] == [empty, only_generated]

    deleted_count, error_count = delete_candidates(candidates, set())
    assert (deleted_count, error_count) == (2, 0)
    assert not only_generated.exists()
    assert (mixed / ".emails_summary.md").exists()
    assert (with_subfolder / ".emails_summary.md").exists()
    assert not empty.exists()


def test_old_folder_summary_debug_files_are_suggested(tmp_path: Path) -> None:
    """Prüft, dass alte Ordner-Summary-Debugdateien vorgeschlagen werden.

    Args:
        tmp_path (Path): Temporärer Testordner.

    Returns:
        None: Der Test prüft die erkannten Löschkandidaten.
    """
    debug_files = [
        tmp_path / ".folder_summary_items_debug.txt",
        tmp_path / ".folder_summary_combined_debug.txt",
    ]
    for debug_file in debug_files:
        debug_file.write_text("debug", encoding="utf-8")
        old_timestamp = debug_file.stat().st_mtime - 200 * 24 * 60 * 60
        os.utime(debug_file, (old_timestamp, old_timestamp))

    candidates, _ = scan_roots([tmp_path], age_months=4, unnamed_attachment_kb=10)

    assert {candidate.path for candidate in candidates} == set(debug_files)


def test_persistent_exclusions_are_saved_loaded_and_filtered(
    tmp_path: Path,
    capsys: CaptureFixture[str],
) -> None:
    """Prüft das dauerhafte Speichern und Anwenden interaktiver Ausnahmen.

    Args:
        tmp_path (Path): Temporärer Testordner.
        capsys: Pytest-Fixture zum Erfassen der Konsolenausgabe.

    Returns:
        None: Der Test prüft per assert.
    """
    exclusions_path = tmp_path / "exclusions.txt"
    first_candidate = DeletionCandidate(tmp_path / "keep.md", "Test")
    second_candidate = DeletionCandidate(tmp_path / "delete.md", "Test")
    candidates = [first_candidate, second_candidate]

    saved_names = save_persistent_exclusions(
        exclusions_path,
        candidates,
        excluded_numbers={1},
        existing_names={"Already-kept.md"},
    )
    assert saved_names == {"Already-kept.md", "keep.md"}
    assert load_persistent_exclusions(exclusions_path) == saved_names

    print_persistent_exclusions(exclusions_path, saved_names)
    output = capsys.readouterr().out
    assert str(exclusions_path) in output
    assert "Already-kept.md" in output
    assert "keep.md" in output

    active_candidates, skipped_candidates = filter_persistent_exclusions(
        candidates,
        {"KEEP.MD"},
    )
    assert active_candidates == [second_candidate]
    assert skipped_candidates == [first_candidate]
