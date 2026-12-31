"""Tests for configurable Memory index chunking."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from mcp_university.retrieval.memory_indexer import MemoryIndexer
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


class WordTokenizer:
    """Minimal reversible tokenizer for natural-language chunking tests."""

    def __init__(self) -> None:
        """Initializes the token vocabulary.

        Returns:
            None
        """
        self.words: list[str] = []

    def encode(self, text: str, add_special_tokens: bool = False) -> list[int]:
        """Converts whitespace-separated words into stable token IDs.

        Args:
            text: Text to tokenize.
            add_special_tokens: Unused tokenizer compatibility argument.

        Returns:
            list[int]: Token IDs for all words.
        """
        token_ids = []
        for word in text.split():
            if word not in self.words:
                self.words.append(word)
            token_ids.append(self.words.index(word))
        return token_ids

    def decode(self, tokens: list[int]) -> str:
        """Converts stable token IDs back into words.

        Args:
            tokens: Token IDs to decode.

        Returns:
            str: Decoded token sequence.
        """
        return " ".join(self.words[token] for token in tokens)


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


def test_chunk_text_guarantees_half_configured_overlap() -> None:
    """Test that structural chunking never produces a zero-overlap transition.

    Returns:
        None
    """
    tokenizer = WordTokenizer()
    chunks = chunk_text(
        "Erster langer Absatz mit vielen Wörtern.\n\n"
        "Zweiter langer Absatz mit vielen Wörtern.",
        tokenizer,
        chunk_size=7,
        overlap=4,
    )

    previous_tokens = tokenizer.encode(chunks[0])
    next_tokens = tokenizer.encode(chunks[1])
    assert any(
        previous_tokens[-overlap_size:] == next_tokens[:overlap_size]
        for overlap_size in range(2, min(len(previous_tokens), len(next_tokens)) + 1)
    )


@pytest.mark.parametrize(
    ("chunk_size", "configured_overlap", "token_count"),
    [
        (256, 64, 1_536),
        (512, 128, 3_072),
        (768, 128, 4_608),
    ],
)
def test_chunk_text_guarantees_half_configured_overlap_for_typical_chunk_sizes(
    chunk_size: int,
    configured_overlap: int,
    token_count: int,
) -> None:
    """Test the overlap guarantee with realistic Memory chunk configurations.

    Args:
        chunk_size: Maximum number of tokens per chunk.
        configured_overlap: Requested overlap between adjacent chunks.
        token_count: Number of unique input tokens.

    Returns:
        None
    """
    tokenizer = NumericTokenizer()
    paragraph_size = chunk_size * 3 // 4
    paragraphs = [
        " ".join(str(token) for token in range(start, min(start + paragraph_size, token_count)))
        for start in range(0, token_count, paragraph_size)
    ]

    chunks = chunk_text(
        "\n\n".join(paragraphs),
        tokenizer,
        chunk_size=chunk_size,
        overlap=configured_overlap,
    )

    minimum_overlap = (configured_overlap + 1) // 2
    assert len(chunks) >= 3
    for previous_chunk, next_chunk in zip(chunks, chunks[1:]):
        previous_tokens = tokenizer.encode(previous_chunk)
        next_tokens = tokenizer.encode(next_chunk)
        assert any(
            previous_tokens[-overlap_size:] == next_tokens[:overlap_size]
            for overlap_size in range(
                minimum_overlap,
                min(len(previous_tokens), len(next_tokens)) + 1,
            )
        )


def test_chunk_text_packs_complete_paragraphs() -> None:
    """Test that complete paragraphs share a chunk while they fit.

    Returns:
        None
    """
    chunks = chunk_text(
        "Erster Absatz mit Inhalt.\n\nZweiter Absatz bleibt eigenständig.",
        WordTokenizer(),
        chunk_size=20,
        overlap=4,
    )

    assert chunks == [
        "Erster Absatz mit Inhalt.\n\nZweiter Absatz bleibt eigenständig."
    ]


def test_chunk_text_packs_complete_legal_sections() -> None:
    """Test that complete legal sections share a chunk while they fit.

    Returns:
        None
    """
    chunks = chunk_text(
        "§ 1 Zweck\nDiese Ordnung gilt.\n\n(2) Sie regelt Details.\n§ 2 Frist\nDie Frist endet heute.",
        WordTokenizer(),
        chunk_size=30,
        overlap=4,
    )

    assert chunks == [
        "§ 1 Zweck\nDiese Ordnung gilt.\n\n(2) Sie regelt Details.\n\n"
        "§ 2 Frist\nDie Frist endet heute."
    ]


def test_short_heading_is_combined_with_following_paragraph() -> None:
    """Test that a heading never becomes a standalone short chunk.

    Returns:
        None
    """
    chunks = chunk_text(
        "Kurze Überschrift\n\nDer folgende Absatz erläutert den Inhalt vollständig.",
        WordTokenizer(),
        chunk_size=12,
        overlap=4,
    )

    assert chunks == [
        "Kurze Überschrift\n\nDer folgende Absatz erläutert den Inhalt vollständig."
    ]


def test_short_chunk_uses_sentence_prefix_from_following_paragraph() -> None:
    """Test minimum size using complete sentences from the following paragraph.

    Returns:
        None
    """
    chunks = chunk_text(
        "Kurze Überschrift\n\nDieser Satz liefert Kontext. Ein weiterer Satz bleibt hier.",
        WordTokenizer(),
        chunk_size=7,
        overlap=4,
    )

    assert chunks == [
        "Kurze Überschrift\n\nDieser Satz liefert Kontext.",
        "Dieser Satz liefert Kontext.",
        "Dieser Satz liefert Kontext. Ein weiterer Satz bleibt hier.",
    ]


def test_three_complete_paragraphs_are_greedily_packed() -> None:
    """Test greedy packing until the next complete paragraph no longer fits.

    Returns:
        None
    """
    chunks = chunk_text(
        "Absatz eins hier.\n\nAbsatz zwei hier.\n\nAbsatz drei hier.\n\n"
        "Absatz vier ist deutlich umfangreicher als alle vorherigen Absätze.",
        WordTokenizer(),
        chunk_size=10,
        overlap=4,
    )

    assert chunks == [
        "Absatz eins hier.\n\nAbsatz zwei hier.\n\nAbsatz drei hier.",
        "drei hier. Absatz vier ist deutlich umfangreicher als alle vorherigen Absätze.",
    ]


@pytest.mark.parametrize(
    ("text", "chunk_size", "overlap"),
    [
        (
            "Die Kommission kann nach sorgfältiger Prüfung Entscheidungen "
            "nachvollziehbar begründen. Anschließend werden die Ergebnisse "
            "veröffentlicht.",
            7,
            4,
        ),
        (
            "Ein sehr langer Text ohne Satzzeichen enthält dennoch viele "
            "vollständige Wörter und darf niemals mitten in einem Wort beginnen.",
            6,
            2,
        ),
        (
            "Alpha eins. Beta zwei. Gamma drei. Delta vier. Epsilon fünf.",
            4,
            2,
        ),
    ],
)
def test_every_successor_starts_at_sentence_or_word_boundary(
    text: str,
    chunk_size: int,
    overlap: int,
) -> None:
    """Ensure no chunk starts with a decoded subword fragment.

    Args:
        text: Document content to chunk.
        chunk_size: Maximum number of tokenizer tokens.
        overlap: Configured overlap in tokenizer tokens.

    Returns:
        None
    """
    chunks = chunk_text(text, WordTokenizer(), chunk_size=chunk_size, overlap=overlap)

    assert chunks
    for chunk in chunks[1:]:
        first_word = chunk.lstrip().split(maxsplit=1)[0]
        assert first_word
        assert first_word[0].isalnum() or first_word[0] in "(\"'§"
        assert not first_word.startswith(("ieren", "en", "ung", "lich"))


def test_reported_mid_word_fragment_is_never_created() -> None:
    """Regression test for the reported ``-ieren`` chunk prefix.

    Returns:
        None
    """
    text = (
        "Die Kommission kann nach sorgfältiger Prüfung Entscheidungen "
        "nachvollziehbar begründen. Danach dokumentiert sie die Ergebnisse "
        "und veröffentlicht sie."
    )

    chunks = chunk_text(text, WordTokenizer(), chunk_size=6, overlap=4)

    assert all(not chunk.lstrip().startswith("ieren") for chunk in chunks)
    assert all(not chunk.lstrip().startswith("nachvollzieh-") for chunk in chunks)
    assert all(chunk == chunk.strip() for chunk in chunks)


def test_sentence_overlap_is_preferred_over_token_suffix_overlap() -> None:
    """Ensure overlap is a complete sentence whenever one is available.

    Returns:
        None
    """
    tokenizer = WordTokenizer()
    chunks = chunk_text(
        "Erster vollständiger Satz. Zweiter vollständiger Satz. "
        "Dritter vollständiger Satz.",
        tokenizer,
        chunk_size=5,
        overlap=4,
    )

    assert len(chunks) >= 2
    for chunk in chunks[1:]:
        assert not chunk.startswith("ständiger")
        assert not chunk.startswith("satz")
        assert chunk[0].isalnum() or chunk[0] in "(\"'§"


def test_unstructured_fallback_overlaps_complete_words_only() -> None:
    """Ensure token-budget fallback advances by words, not subword tokens.

    Returns:
        None
    """
    tokenizer = WordTokenizer()
    text = " ".join(f"Wort{number}" for number in range(30))

    chunks = chunk_text(text, tokenizer, chunk_size=5, overlap=2)

    assert len(chunks) > 1
    original_words = set(text.split())
    for chunk in chunks:
        words = chunk.split()
        assert words
        assert set(words) <= original_words
        assert all(word in original_words for word in words)
    for previous_chunk, next_chunk in zip(chunks, chunks[1:]):
        assert next_chunk.split()[0] in original_words


def test_structural_chunks_retain_sentence_overlap() -> None:
    """Test that every structural successor repeats complete predecessor sentences.

    Returns:
        None
    """
    chunks = chunk_text(
        "Erster Satz hier. Zweiter Satz hier.\n\n"
        "Dritter Absatz enthält mehrere zusätzliche Wörter.",
        WordTokenizer(),
        chunk_size=10,
        overlap=3,
    )

    assert chunks == [
        "Erster Satz hier. Zweiter Satz hier.",
        "Zweiter Satz hier.\n\nDritter Absatz enthält mehrere zusätzliche Wörter.",
    ]


def test_large_paragraph_chunks_only_at_sentence_boundaries() -> None:
    """Test sentence-aligned chunks and overlap in an oversized paragraph.

    Returns:
        None
    """
    chunks = chunk_text(
        "Alpha eins. Beta zwei. Gamma drei.",
        WordTokenizer(),
        chunk_size=4,
        overlap=2,
    )

    assert chunks == ["Alpha eins. Beta zwei.", "Beta zwei. Gamma drei."]


def test_sentence_splitter_keeps_common_abbreviations_together() -> None:
    """Test that abbreviations do not create artificial sentence boundaries.

    Returns:
        None
    """
    chunks = chunk_text(
        "Dies gilt z. B. heute verbindlich. Danach endet die Frist.",
        WordTokenizer(),
        chunk_size=8,
        overlap=0,
    )

    assert chunks == [
        "Dies gilt z. B. heute verbindlich.",
        "Danach endet die Frist.",
    ]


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


def test_memory_indexer_skips_unchanged_file_before_parsing(tmp_path: Path) -> None:
    """Test that a persisted matching hash avoids parsing and re-embedding.

    Args:
        tmp_path: Temporary directory containing the source file.

    Returns:
        None
    """
    source_file = tmp_path / "rules.md"
    source_file.write_text("unchanged content", encoding="utf-8")
    config = MagicMock()
    config.data_dir = tmp_path / "data"
    config.embeddings.model = "test-model"
    config.embeddings.chunk_size = 768
    config.embeddings.chunk_overlap = 128
    parser_factory = MagicMock()
    index = MagicMock()
    index.source_has_content_hash.return_value = True
    indexer = MemoryIndexer(config, parser_factory)
    indexer.get_index = MagicMock(return_value=index)

    report = indexer.index_file("PAV", source_file)

    assert report["status"] == "skipped"
    parser_factory.parse.assert_not_called()
    index.replace_source_documents.assert_not_called()


def test_memory_indexer_persists_source_hash_for_changed_file(tmp_path: Path) -> None:
    """Test that newly indexed chunks contain the source content hash.

    Args:
        tmp_path: Temporary directory containing the source file.

    Returns:
        None
    """
    source_file = tmp_path / "rules.md"
    source_file.write_text("0 1 2", encoding="utf-8")
    config = MagicMock()
    config.data_dir = tmp_path / "data"
    config.embeddings.model = "test-model"
    config.embeddings.chunk_size = 10
    config.embeddings.chunk_overlap = 2
    parser_factory = MagicMock()
    parser_factory.parse.return_value = "0 1 2"
    index = MagicMock()
    index.source_has_content_hash.return_value = False
    indexer = MemoryIndexer(config, parser_factory)
    indexer.get_index = MagicMock(return_value=index)
    indexer._tokenizer = NumericTokenizer()

    indexer.index_file("PAV", source_file)

    documents = index.replace_source_documents.call_args.args[1]
    expected_hash = MemoryIndexer._calculate_file_hash(source_file.resolve())
    assert documents[0]["metadata"]["source_hash"] == expected_hash
