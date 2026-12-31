"""Utilities for memory index management."""
import os
import re
from pathlib import Path
from typing import Any, Dict, List


_LEGAL_SECTION_PATTERN = re.compile(
    r"(?im)^(?=\s*(?:§{1,2}\s*\d+[a-z]*|Art(?:ikel)?\.?\s+\d+[a-z]*))"
)
_SENTENCE_BOUNDARY_PATTERN = re.compile(r"(?<=[.!?])\s+")
_NON_TERMINAL_ABBREVIATIONS = (
    "abs.",
    "art.",
    "bzw.",
    "ca.",
    "d. h.",
    "dr.",
    "e. v.",
    "etc.",
    "ggf.",
    "insb.",
    "lit.",
    "max.",
    "min.",
    "nr.",
    "prof.",
    "s.",
    "sog.",
    "u. a.",
    "u. ä.",
    "vgl.",
    "z. b.",
)


def chunk_text(
    text: str,
    tokenizer: Any,
    chunk_size: int = 768,
    overlap: int = 128,
) -> List[str]:
    """Teilt Text struktur- und satzorientiert für den Memory-Index.

    Juristische Paragraphen und gewöhnliche Absätze werden vollständig und
    platzsparend zu Chunks gepackt. Passt die nächste Einheit nicht vollständig,
    endet der Chunk bevorzugt an dieser Strukturgrenze. Wäre er dann kürzer als
    ``overlap``, werden vollständige Anfangssätze der nächsten Einheit ergänzt.
    Zu große Einzelstrukturen werden an Satzgrenzen geteilt. Nur Text ohne
    erkennbare Satzgrenze verwendet als letzte Rückfallebene Tokenfenster.

    Args:
        text: Zu teilender Text.
        tokenizer: Tokenizer des konfigurierten Embedding-Modells.
        chunk_size: Angestrebte maximale Tokenanzahl pro Abschnitt.
        overlap: Mindestgröße regulärer Chunks und satzbasierter Überlappungswert.

    Returns:
        List[str]: Dekodierte, nicht leere Textabschnitte.

    Raises:
        ValueError: Wenn die Chunk-Konfiguration ungültig ist.
    """
    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("chunk_size muss positiv und overlap kleiner als chunk_size sein.")
    normalized_text = re.sub(
        r"[ \t]+\n",
        "\n",
        text.replace("\r\n", "\n").replace("\r", "\n"),
    ).strip()
    if not normalized_text:
        return []

    structural_units = _split_structural_units(normalized_text)
    chunks = _chunk_structural_units(structural_units, tokenizer, chunk_size, overlap)
    return _ensure_minimum_overlap(chunks, tokenizer, overlap)


def _ensure_minimum_overlap(
    chunks: List[str],
    tokenizer: Any,
    configured_overlap: int,
) -> List[str]:
    """Erzwingt den konfigurierten Mindest-Overlap zwischen allen Chunks.

    Satzgrenzen sind die bevorzugte Chunkgrenze. Sie können aber dazu führen,
    dass die satzbasierte Auswahl keinen Overlap übernimmt. In diesem Fall wird
    der Token-Suffix des Vorgängerchunks als Rückfallebene übernommen. Der
    garantierte Mindestwert beträgt die Hälfte des konfigurierten Overlaps,
    aufgerundet.

    Args:
        chunks: Bereits erzeugte Textchunks.
        tokenizer: Tokenizer des konfigurierten Embedding-Modells.
        configured_overlap: Konfigurierter maximaler Overlap in Tokens.

    Returns:
        List[str]: Chunks mit garantiertem Mindest-Overlap.
    """
    if configured_overlap <= 0 or len(chunks) < 2:
        return chunks
    minimum_overlap = (configured_overlap + 1) // 2
    ensured_chunks = [chunks[0]]
    for next_chunk in chunks[1:]:
        previous_chunk = ensured_chunks[-1]
        if _token_overlap_length(previous_chunk, next_chunk, tokenizer) < minimum_overlap:
            replacement_chunk = _prepend_token_overlap(
                previous_chunk,
                next_chunk,
                tokenizer,
                configured_overlap,
            )
            ensured_chunks.append(replacement_chunk)
        else:
            ensured_chunks.append(next_chunk)
    return ensured_chunks


def _token_overlap_length(previous_chunk: str, next_chunk: str, tokenizer: Any) -> int:
    """Ermittelt den gemeinsamen Token-Suffix und -Präfix zweier Chunks.

    Args:
        previous_chunk: Vorgängerchunk.
        next_chunk: Folgechunk.
        tokenizer: Tokenizer des Textes.

    Returns:
        int: Anzahl der am Chunkübergang identischen Tokens.
    """
    previous_tokens = _encode(tokenizer, previous_chunk)
    next_tokens = _encode(tokenizer, next_chunk)
    maximum = min(len(previous_tokens), len(next_tokens))
    for overlap_size in range(maximum, 0, -1):
        if previous_tokens[-overlap_size:] == next_tokens[:overlap_size]:
            return overlap_size
    return 0


def _prepend_token_overlap(
    previous_chunk: str,
    next_chunk: str,
    tokenizer: Any,
    configured_overlap: int,
) -> str:
    """Ergänzt einen Folgechunk tokenbasiert um den fehlenden Mindest-Overlap.

    Args:
        previous_chunk: Vorgängerchunk.
        next_chunk: Folgechunk ohne ausreichenden Overlap.
        tokenizer: Tokenizer des Textes.
        configured_overlap: Konfigurierter maximaler Overlap in Tokens.

    Returns:
        str: Folgechunk mit tokenbasiertem Overlap.
    """
    # A token suffix is not a safe textual boundary for subword tokenizers.
    # In particular, decoding a suffix can produce fragments such as
    # ``"ieren Entscheidungen"``.  If sentence overlap did not fit, use a
    # suffix of complete whitespace-delimited words as the safe fallback.
    if re.search(r"[.!?]\s", previous_chunk):
        previous_words = previous_chunk.split()
        minimum_overlap = (configured_overlap + 1) // 2
        selected_words: List[str] = []
        selected_tokens = 0
        for word in reversed(previous_words):
            word_tokens = len(_encode(tokenizer, word))
            if selected_words and selected_tokens + word_tokens > configured_overlap:
                break
            selected_words.insert(0, word)
            selected_tokens += word_tokens
            if selected_tokens >= minimum_overlap:
                break
        if selected_words:
            return " ".join([*selected_words, next_chunk]).strip()
        return next_chunk

    previous_tokens = _encode(tokenizer, previous_chunk)
    next_tokens = _encode(tokenizer, next_chunk)
    minimum_overlap = (configured_overlap + 1) // 2
    overlap_size = min(configured_overlap, len(previous_tokens))
    if overlap_size < minimum_overlap:
        return next_chunk
    overlap_tokens = previous_tokens[-overlap_size:]
    if _token_overlap_length(previous_chunk, next_chunk, tokenizer) >= minimum_overlap:
        return next_chunk
    return tokenizer.decode([*overlap_tokens, *next_tokens]).strip()


def _encode(tokenizer: Any, text: str) -> List[int]:
    """Kodiert Text ohne modellabhängige Spezialtokens.

    Args:
        tokenizer: Tokenizer des Embedding-Modells.
        text: Zu kodierender Text.

    Returns:
        List[int]: Token-IDs des Textes.
    """
    return list(tokenizer.encode(text, add_special_tokens=False))


def _split_structural_units(text: str) -> List[str]:
    """Ermittelt juristische Paragraphen oder gewöhnliche Textabsätze.

    Args:
        text: Normalisierter Dokumenttext.

    Returns:
        List[str]: Struktureinheiten in ursprünglicher Reihenfolge.
    """
    legal_starts = [match.start() for match in _LEGAL_SECTION_PATTERN.finditer(text)]
    if legal_starts:
        boundaries = ([0] if legal_starts[0] > 0 else []) + legal_starts + [len(text)]
        return [
            text[start:end].strip()
            for start, end in zip(boundaries, boundaries[1:])
            if text[start:end].strip()
        ]

    paragraphs = re.split(r"\n\s*\n+", text)
    return [paragraph.strip() for paragraph in paragraphs if paragraph.strip()]


def _split_sentences(text: str) -> List[str]:
    """Zerlegt eine Struktureinheit an belastbaren Satzgrenzen.

    Args:
        text: Inhalt eines Absatzes oder juristischen Paragraphen.

    Returns:
        List[str]: Vollständige Sätze; bekannte Abkürzungen bleiben erhalten.
    """
    sentences: List[str] = []
    sentence_start = 0
    for boundary in _SENTENCE_BOUNDARY_PATTERN.finditer(text):
        candidate = text[sentence_start : boundary.start()].strip()
        if candidate.endswith(".") and _ends_with_non_terminal_abbreviation(candidate):
            continue
        if candidate:
            sentences.append(candidate)
        sentence_start = boundary.end()
    remainder = text[sentence_start:].strip()
    if remainder:
        sentences.append(remainder)
    return sentences


def _chunk_structural_units(
    structural_units: List[str],
    tokenizer: Any,
    chunk_size: int,
    minimum_size: int,
) -> List[str]:
    """Packt möglichst viele vollständige Struktureinheiten in jeden Chunk.

    Args:
        structural_units: Absätze oder juristische Paragraphen.
        tokenizer: Tokenizer des Embedding-Modells.
        chunk_size: Maximale Tokenanzahl eines Chunks.
        minimum_size: Angestrebte Mindestgröße eines regulären Chunks.

    Returns:
        List[str]: Struktur- und satzorientierte Chunks.
    """
    chunks: List[str] = []
    current_units: List[str] = []

    for structural_unit in structural_units:
        unit_token_count = len(_encode(tokenizer, structural_unit))
        if unit_token_count > chunk_size:
            if current_units:
                current_chunk = _join_structural_units(current_units)
                if chunks:
                    current_chunk = _prepend_overlap(
                        chunks[-1],
                        current_chunk,
                        tokenizer,
                        chunk_size,
                        minimum_size,
                    )
                if len(_encode(tokenizer, current_chunk)) < minimum_size:
                    current_chunk = _extend_with_sentence_prefix(
                        current_chunk,
                        structural_unit,
                        tokenizer,
                        chunk_size,
                        minimum_size,
                    )
                chunks.append(current_chunk)
                current_units = []
            sentences = _split_sentences(structural_unit)
            if len(sentences) == 1:
                chunks.extend(
                    _chunk_unstructured_text(
                        structural_unit,
                        tokenizer,
                        chunk_size,
                        minimum_size,
                    )
                )
            else:
                unit_chunks = _chunk_sentences(
                    sentences,
                    tokenizer,
                    chunk_size,
                    minimum_size,
                )
                if chunks and unit_chunks:
                    unit_chunks[0] = _prepend_overlap(
                        chunks[-1],
                        unit_chunks[0],
                        tokenizer,
                        chunk_size,
                        minimum_size,
                    )
                chunks.extend(unit_chunks)
            continue

        candidate = _join_structural_units([*current_units, structural_unit])
        if not current_units or len(_encode(tokenizer, candidate)) <= chunk_size:
            current_units.append(structural_unit)
            continue

        current_chunk = _join_structural_units(current_units)
        if chunks:
            current_chunk = _prepend_overlap(
                chunks[-1],
                current_chunk,
                tokenizer,
                chunk_size,
                minimum_size,
            )
        if len(_encode(tokenizer, current_chunk)) < minimum_size:
            current_chunk = _extend_with_sentence_prefix(
                current_chunk,
                structural_unit,
                tokenizer,
                chunk_size,
                minimum_size,
            )
        chunks.append(current_chunk)
        current_units = [structural_unit]

    if current_units:
        final_chunk = _join_structural_units(current_units)
        if chunks:
            final_chunk = _prepend_overlap(
                chunks[-1],
                final_chunk,
                tokenizer,
                chunk_size,
                minimum_size,
            )
        if not chunks or final_chunk != chunks[-1]:
            chunks.append(final_chunk)
    return [chunk for chunk in chunks if chunk]


def _join_structural_units(structural_units: List[str]) -> str:
    """Verbindet Absätze oder Paragraphen unter Erhalt ihrer sichtbaren Grenze.

    Args:
        structural_units: Zu verbindende Struktureinheiten.

    Returns:
        str: Mit Leerzeilen verbundener Text.
    """
    return "\n\n".join(unit.strip() for unit in structural_units if unit.strip())


def _extend_with_sentence_prefix(
    chunk: str,
    following_unit: str,
    tokenizer: Any,
    chunk_size: int,
    minimum_size: int,
) -> str:
    """Ergänzt einen zu kurzen Chunk um Anfangssätze der nächsten Einheit.

    Die nächste Struktureinheit wird dadurch nicht verbraucht und erscheint im
    folgenden Chunk nochmals vollständig. Das ist der strukturierte Overlap.

    Args:
        chunk: Bisheriger, zu kurzer Chunk.
        following_unit: Nachfolgender Absatz oder Paragraph.
        tokenizer: Tokenizer des Embedding-Modells.
        chunk_size: Maximale Tokenanzahl.
        minimum_size: Angestrebte Mindestgröße.

    Returns:
        str: Bis zur Mindestgröße erweiterter Chunk, soweit dies satzweise passt.
    """
    extended_chunk = chunk
    for sentence in _split_sentences(following_unit):
        candidate = _join_structural_units([extended_chunk, sentence])
        if len(_encode(tokenizer, candidate)) > chunk_size:
            break
        extended_chunk = candidate
        if len(_encode(tokenizer, extended_chunk)) >= minimum_size:
            break
    return extended_chunk


def _prepend_overlap(
    previous_chunk: str,
    next_chunk: str,
    tokenizer: Any,
    chunk_size: int,
    overlap: int,
) -> str:
    """Stellt einen satzbasierten Overlap vor einem Folgechunk wieder her.

    Es werden möglichst viele vollständige Sätze vom Ende des vorherigen Chunks
    übernommen, bis mindestens ``overlap`` Tokens erreicht sind. Der letzte
    passende Satz darf den Zielwert überschreiten, niemals aber ``chunk_size``.

    Args:
        previous_chunk: Unmittelbar vorheriger Chunk.
        next_chunk: Nachfolgender Chunk ohne rückwärtigen Overlap.
        tokenizer: Tokenizer des Embedding-Modells.
        chunk_size: Maximale Tokenanzahl.
        overlap: Angestrebte Mindestanzahl übernommener Tokens.

    Returns:
        str: Folgechunk mit vollständigem Satzsuffix des Vorgängerchunks.
    """
    selected_sentences: List[str] = []
    selected_token_count = 0
    for sentence in reversed(_split_sentences(previous_chunk)):
        candidate = _join_structural_units(
            [" ".join([sentence, *selected_sentences]), next_chunk]
        )
        if len(_encode(tokenizer, candidate)) > chunk_size:
            break
        selected_sentences.insert(0, sentence)
        selected_token_count = len(
            _encode(tokenizer, " ".join(selected_sentences))
        )
        if selected_token_count >= overlap:
            return candidate
    if selected_sentences:
        return _join_structural_units([" ".join(selected_sentences), next_chunk])
    return next_chunk


def _ends_with_non_terminal_abbreviation(text: str) -> bool:
    """Prüft, ob ein Punkt zu einer häufigen deutschen Abkürzung gehört.

    Args:
        text: Potenzieller Satz bis einschließlich Punkt.

    Returns:
        bool: ``True``, wenn an dieser Stelle kein Satz endet.
    """
    lowered_text = text.lower()
    if any(
        lowered_text == abbreviation or lowered_text.endswith(f" {abbreviation}")
        for abbreviation in _NON_TERMINAL_ABBREVIATIONS
    ):
        return True
    last_token = lowered_text.rsplit(maxsplit=1)[-1]
    return bool(re.fullmatch(r"(?:\d+|[a-zäöü])\.", last_token))


def _chunk_sentences(
    sentences: List[str],
    tokenizer: Any,
    chunk_size: int,
    overlap: int,
) -> List[str]:
    """Packt vollständige Sätze mit satzbasiertem Overlap in Chunks.

    Args:
        sentences: Sätze einer zu großen Struktureinheit.
        tokenizer: Tokenizer des Embedding-Modells.
        chunk_size: Angestrebte maximale Chunkgröße.
        overlap: Maximale Overlap-Größe in Tokens.

    Returns:
        List[str]: An Satzgrenzen beginnende und endende Chunks.
    """
    sentence_tokens = [_encode(tokenizer, sentence) for sentence in sentences]
    chunks: List[str] = []
    current_sentences: List[str] = []
    current_token_counts: List[int] = []

    for sentence, tokens in zip(sentences, sentence_tokens):
        token_count = len(tokens)
        if token_count > chunk_size:
            if current_sentences:
                chunks.append(" ".join(current_sentences).strip())
                current_sentences = []
                current_token_counts = []
            chunks.extend(
                _chunk_unstructured_text(sentence, tokenizer, chunk_size, overlap)
            )
            continue
        candidate = " ".join([*current_sentences, sentence])
        if current_sentences and len(_encode(tokenizer, candidate)) > chunk_size:
            chunks.append(" ".join(current_sentences).strip())
            current_sentences, current_token_counts = _overlap_suffix(
                current_sentences,
                current_token_counts,
                overlap,
                chunk_size - token_count,
            )
            while current_sentences and len(
                _encode(tokenizer, " ".join([*current_sentences, sentence]))
            ) > chunk_size:
                current_sentences.pop(0)
                current_token_counts.pop(0)
        current_sentences.append(sentence)
        current_token_counts.append(token_count)

    if current_sentences:
        final_chunk = " ".join(current_sentences).strip()
        if not chunks or final_chunk != chunks[-1]:
            chunks.append(final_chunk)
    return chunks


def _overlap_suffix(
    sentences: List[str],
    token_counts: List[int],
    overlap: int,
    available_tokens: int,
) -> tuple[List[str], List[int]]:
    """Wählt den größtmöglichen Overlap aus vollständigen Sätzen.

    Args:
        sentences: Sätze des vorherigen Chunks.
        token_counts: Tokenanzahl je Satz.
        overlap: Konfigurierte maximale Overlap-Größe.
        available_tokens: Platz vor dem nächsten Satz.

    Returns:
        tuple[List[str], List[int]]: Übernommene Sätze und Tokenanzahlen.
    """
    selected_count = 0
    selected_tokens = 0
    allowed_tokens = min(overlap, max(available_tokens, 0))
    for token_count in reversed(token_counts):
        if selected_tokens + token_count > allowed_tokens:
            break
        selected_count += 1
        selected_tokens += token_count
    if selected_count == 0:
        return [], []
    return sentences[-selected_count:], token_counts[-selected_count:]


def _chunk_unstructured_text(
    text: str,
    tokenizer: Any,
    chunk_size: int,
    overlap: int,
) -> List[str]:
    """Teilt überlangen Text ohne erkennbare Satzgrenzen tokenbasiert.

    Args:
        text: Unstrukturierter Text.
        tokenizer: Tokenizer des Embedding-Modells.
        chunk_size: Maximale Tokenanzahl pro Chunk.
        overlap: Tokenbasierter Overlap der Rückfallebene.

    Returns:
        List[str]: Dekodierte, nicht leere Textfenster.
    """
    # Do not slide over encoded tokens here.  With BPE/SentencePiece this can
    # start the next decoded chunk in the middle of a word.  Build windows from
    # complete whitespace-delimited words instead and use the tokenizer only
    # to enforce the token budget.  A sentence-aware caller reaches this
    # fallback only when no reliable sentence boundary exists.
    words = text.split()
    chunks: List[str] = []
    position = 0
    while position < len(words):
        end = position
        while end < len(words):
            candidate = " ".join(words[position : end + 1])
            if len(_encode(tokenizer, candidate)) > chunk_size and end > position:
                break
            end += 1
            if len(_encode(tokenizer, candidate)) > chunk_size:
                break
        chunk = " ".join(words[position:end]).strip()
        if not chunk:
            # A single pathological word may exceed the token budget.  It is
            # still preferable to retain it than to emit an empty chunk.
            chunk = words[position]
            end = position + 1
        chunks.append(chunk)
        if end >= len(words):
            break
        overlap_words = 0
        overlap_token_count = 0
        for word in reversed(words[position:end]):
            word_token_count = len(_encode(tokenizer, word))
            if overlap_token_count + word_token_count > overlap:
                break
            overlap_token_count += word_token_count
            overlap_words += 1
        position = max(position + 1, end - overlap_words)
    return chunks


def normalize_memory_class_paths(class_paths: Dict[str, str]) -> Dict[str, str]:
    """Normalisiert Memory- und OKF-Schreibweisen auf den Memory-Quellordner.

    Args:
        class_paths: Zuordnung von E-Mail-Klassen zu Memory- oder OKF-Pfaden.

    Returns:
        Dict[str, str]: Zuordnung mit ausschließlich normalisierten Memory-Pfaden.
    """
    if not class_paths:
        return {}
    normalized_paths = {}
    for class_name, path_string in class_paths.items():
        configured_path = Path(str(path_string)).expanduser()
        if configured_path.name.lower() == "okf":
            configured_path = configured_path.parent / "Memory"
        normalized_paths[class_name] = str(configured_path)
    return normalized_paths


def resolve_memory_index_names(class_paths: Dict[str, str]) -> Dict[str, str]:
    """
    Maps each class name to its corresponding vector database folder name.

    If multiple classes share the same path, the folder name is derived from
    the prefix of the class name (before the first '_').
    Otherwise, the class name itself is used as the folder name.
    """
    path_to_classes = {}
    for class_name, path_str in normalize_memory_class_paths(class_paths).items():
        # Normalize path to handle different separators/formats
        try:
            path = os.path.normcase(str(Path(path_str).absolute()))
        except Exception:
            path = path_str
        path_to_classes.setdefault(path, []).append(class_name)

    class_to_index_name = {}
    for path, classes in path_to_classes.items():
        if len(classes) > 1:
            # Multiple classes share the path.
            # Per requirement: Use the prefix before '_' from the first class.
            # Assuming classes follow the naming convention if they share a path.
            first_class = classes[0]
            if "_" in first_class:
                index_name = first_class.split("_")[0]
            else:
                index_name = first_class
        else:
            # Single class for this path
            index_name = classes[0]

        for c in classes:
            class_to_index_name[c] = index_name

    return class_to_index_name
