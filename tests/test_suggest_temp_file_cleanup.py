"""Tests für die Ordnerbereinigung in suggest_temp_file_cleanup."""

from pathlib import Path

from scripts.suggest_temp_file_cleanup import delete_candidates, scan_roots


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
