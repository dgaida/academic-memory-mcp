"""Tests for configurable Memory index chunking."""

from pathlib import Path
from unittest.mock import MagicMock

from mcp_university.utils.memory import chunk_text
from scripts.index_memory import process_memory_folder


class NumericTokenizer:
    """Minimal tokenizer that preserves integer token positions."""

    def encode(self, text: str, add_special_tokens: bool = False) -> list[int]:
        """Converts whitespace-separated integers into token IDs.

        Args:
            text: Whitespace-separated integers.
            add_special_tokens: Unused tokenizer compatibility argument.

        Returns:
            list[int]: Parsed token IDs.
        """
        return [int(token) for token in text.split()]

    def decode(self, tokens: list[int]) -> str:
        """Converts token IDs back into whitespace-separated text.

        Args:
            tokens: Token IDs to decode.

        Returns:
            str: Decoded token sequence.
        """
        return " ".join(str(token) for token in tokens)


def test_chunk_text_uses_configurable_size_and_overlap() -> None:
    """Test that adjacent chunks use the requested token overlap.

    Returns:
        None
    """
    chunks = chunk_text(
        "0 1 2 3 4 5 6 7 8 9",
        NumericTokenizer(),
        chunk_size=4,
        overlap=1,
    )

    assert chunks == ["0 1 2 3", "3 4 5 6", "6 7 8 9"]


def test_empty_memory_folder_removes_stale_sources(tmp_path: Path) -> None:
    """Test that an empty folder removes previously indexed source chunks.

    Args:
        tmp_path: Temporary test directory.

    Returns:
        None
    """
    index = MagicMock()

    process_memory_folder(
        "PAV",
        tmp_path,
        index,
        MagicMock(),
        NumericTokenizer(),
    )

    index.remove_missing_source_documents.assert_called_once_with(tmp_path, [])


def test_empty_parser_result_removes_old_file_chunks(tmp_path: Path) -> None:
    """Test that a now-empty parser result removes old chunks for its source.

    Args:
        tmp_path: Temporary test directory.

    Returns:
        None
    """
    source_file = tmp_path / "rules.pdf"
    source_file.write_bytes(b"pdf")
    index = MagicMock()
    parser_factory = MagicMock()
    parser_factory.parse.return_value = ""

    process_memory_folder(
        "PAV",
        tmp_path,
        index,
        parser_factory,
        NumericTokenizer(),
    )

    index.replace_source_documents.assert_called_once_with(str(source_file), [])
