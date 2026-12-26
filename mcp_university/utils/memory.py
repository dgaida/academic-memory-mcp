"""Utilities for memory index management."""
import os
from pathlib import Path
from typing import Any, Dict, List


def chunk_text(
    text: str,
    tokenizer: Any,
    chunk_size: int = 768,
    overlap: int = 128,
) -> List[str]:
    """Teilt Text anhand des Embedding-Tokenizers in überlappende Abschnitte.

    Args:
        text: Zu teilender Text.
        tokenizer: Tokenizer des konfigurierten Embedding-Modells.
        chunk_size: Maximale Tokenanzahl pro Abschnitt.
        overlap: Überlappende Tokenanzahl benachbarter Abschnitte.

    Returns:
        List[str]: Dekodierte, nicht leere Textabschnitte.

    Raises:
        ValueError: Wenn die Chunk-Konfiguration ungültig ist.
    """
    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("chunk_size muss positiv und overlap kleiner als chunk_size sein.")
    tokens = tokenizer.encode(text, add_special_tokens=False)
    chunks = []
    for position in range(0, len(tokens), chunk_size - overlap):
        chunk_tokens = tokens[position : position + chunk_size]
        chunk = tokenizer.decode(chunk_tokens).strip()
        if chunk:
            chunks.append(chunk)
        if position + chunk_size >= len(tokens):
            break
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
