"""Tests für die Ordnerbereinigung in suggest_temp_file_cleanup."""

from pathlib import Path

from scripts.suggest_temp_file_cleanup import delete_candidates, scan_roots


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
