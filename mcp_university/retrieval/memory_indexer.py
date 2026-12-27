"""Gemeinsame Ingestion für klassenspezifische Memory-Indizes."""

import hashlib
import logging
from pathlib import Path
from typing import Any

from academic_parser.factory import ParserFactory
from transformers import AutoTokenizer

from mcp_university.retrieval.index import SearchIndex
from mcp_university.utils.memory import chunk_text

logger = logging.getLogger(__name__)


class MemoryIndexer:
    """Parst Memory-Dateien und ersetzt ihre persistenten Qdrant-/BM25-Chunks."""

    def __init__(self, config: Any, parser_factory: ParserFactory) -> None:
        """Initialisiert den Indexer mit zentraler Modellkonfiguration.

        Args:
            config: Anwendungskonfiguration.
            parser_factory: Parser-Fabrik für die unterstützten Dateitypen.

        Returns:
            None
        """
        self.config = config
        self.parser_factory = parser_factory
        self._tokenizer: Any = None
        self._indexes: dict[str, SearchIndex] = {}

    @property
    def tokenizer(self) -> Any:
        """Lädt den Tokenizer des Embedding-Modells bei der ersten Verwendung.

        Returns:
            Any: HuggingFace-Tokenizer des konfigurierten Modells.
        """
        if self._tokenizer is None:
            self._tokenizer = AutoTokenizer.from_pretrained(self.config.embeddings.model)
        return self._tokenizer

    def get_index(self, index_name: str) -> SearchIndex:
        """Gibt den persistenten klassenspezifischen Memory-Index zurück.

        Args:
            index_name: Aufgelöster Name des Memory-Index.

        Returns:
            SearchIndex: Qdrant-/BM25-Suchindex unter ``data/memory``.
        """
        if index_name not in self._indexes:
            index_path = self.config.data_dir / "memory" / index_name
            self._indexes[index_name] = SearchIndex(
                location=str(index_path),
                embedding_model_name=self.config.embeddings.model,
                use_qmd=False,
            )
        return self._indexes[index_name]

    def index_file(self, index_name: str, file_path: Path) -> dict[str, Any]:
        """Ersetzt die Chunks einer vorhandenen Datei im Memory-Index.

        Args:
            index_name: Zielindex der zugeordneten E-Mail-Klasse.
            file_path: Zu parsende Quelldatei.

        Returns:
            dict[str, Any]: Status, Indexmetadaten und persistierte Chunks.
        """
        resolved_path = file_path.resolve()
        source_hash = self._calculate_file_hash(resolved_path)
        search_index = self.get_index(index_name)
        if search_index.source_has_content_hash(str(resolved_path), source_hash):
            logger.debug(
                f"Unveränderte Memory-Datei wird nicht erneut indexiert: {resolved_path}, "
                f"Index={index_name}"
            )
            return self._report(resolved_path, index_name, [], "skipped")
        content = self.parser_factory.parse(resolved_path)
        if not content:
            search_index.replace_source_documents(str(resolved_path), [])
            raise ValueError(f"Kein Text aus Memory-Datei extrahiert: {resolved_path}")
        chunks = chunk_text(
            content,
            self.tokenizer,
            chunk_size=self.config.embeddings.chunk_size,
            overlap=self.config.embeddings.chunk_overlap,
        )
        documents = [
            {
                "doc_id": f"{resolved_path}_chunk_{chunk_index}",
                "content": chunk,
                "metadata": {
                    "source_file": str(resolved_path),
                    "memory_index": index_name,
                    "chunk_index": chunk_index,
                    "source_hash": source_hash,
                },
            }
            for chunk_index, chunk in enumerate(chunks)
        ]
        search_index.replace_source_documents(str(resolved_path), documents)
        logger.info(
            f"Memory-Datei persistent indexiert: {resolved_path}, Index={index_name}, "
            f"Chunks={len(chunks)}, Modell={self.config.embeddings.model}"
        )
        return self._report(resolved_path, index_name, chunks, "indexed")

    def delete_file(self, index_name: str, file_path: Path) -> dict[str, Any]:
        """Entfernt alle persistenten Chunks einer gelöschten Memory-Datei.

        Args:
            index_name: Zielindex der zugeordneten E-Mail-Klasse.
            file_path: Nicht mehr vorhandener Quellpfad.

        Returns:
            dict[str, Any]: Status und Indexmetadaten der Löschung.
        """
        absolute_path = file_path.absolute()
        self.get_index(index_name).replace_source_documents(str(absolute_path), [])
        logger.info(f"Memory-Datei aus Index entfernt: {absolute_path}, Index={index_name}")
        return self._report(absolute_path, index_name, [], "deleted")

    def delete_tree(self, index_name: str, directory: Path) -> None:
        """Entfernt alle indexierten Quellen unterhalb eines gelöschten Ordners.

        Args:
            index_name: Zielindex der zugeordneten E-Mail-Klasse.
            directory: Gelöschter Verzeichnisbaum.

        Returns:
            None
        """
        self.get_index(index_name).remove_missing_source_documents(directory.absolute(), [])
        logger.info(f"Memory-Verzeichnis aus Index entfernt: {directory}, Index={index_name}")

    def sync_directory(self, index_name: str, directory: Path) -> list[dict[str, Any]]:
        """Synchronisiert alle unterstützten Dateien eines Memory-Verzeichnisses.

        Args:
            index_name: Zielindex der zugeordneten E-Mail-Klasse.
            directory: Vorhandener Memory-Ordner oder Unterordner.

        Returns:
            list[dict[str, Any]]: Berichte aller erfolgreich indexierten Dateien.
        """
        supported_extensions = {
            extension.lower() for extension in self.config.folders.supported_extensions
        }
        source_files = [
            file_path
            for file_path in directory.rglob("*")
            if file_path.is_file() and file_path.suffix.lower() in supported_extensions
        ]
        reports = []
        for source_file in source_files:
            try:
                report = self.index_file(index_name, source_file)
                if report["status"] != "skipped":
                    reports.append(report)
            except (OSError, ValueError) as exc:
                logger.warning(f"Memory-Datei konnte nicht synchronisiert werden: {source_file}: {exc}")
        self.get_index(index_name).remove_missing_source_documents(directory, source_files)
        return reports

    @staticmethod
    def _calculate_file_hash(file_path: Path) -> str:
        """Berechnet den SHA-256-Hash einer Memory-Quelldatei.

        Args:
            file_path: Zu prüfende Quelldatei.

        Returns:
            str: Hexadezimaler SHA-256-Inhalts-Hash.
        """
        digest = hashlib.sha256()
        with file_path.open("rb") as file_handle:
            for block in iter(lambda: file_handle.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()

    def _report(
        self,
        file_path: Path,
        index_name: str,
        chunks: list[str],
        status: str,
    ) -> dict[str, Any]:
        """Erzeugt GUI-kompatible Metadaten einer Indexoperation.

        Args:
            file_path: Betroffene Quelldatei.
            index_name: Zielindex.
            chunks: Tatsächlich persistierte Chunks.
            status: Ergebnisstatus der Operation.

        Returns:
            dict[str, Any]: Vollständiger Indexierungsbericht.
        """
        return {
            "source_file": str(file_path),
            "index_name": index_name,
            "index_path": str(self.config.data_dir / "memory" / index_name),
            "embedding_model": self.config.embeddings.model,
            "chunk_size": self.config.embeddings.chunk_size,
            "chunk_overlap": self.config.embeddings.chunk_overlap,
            "chunks": list(chunks),
            "status": status,
            "qdrant_status": "persisted" if status == "indexed" else "removed",
            "bm25_status": "persisted" if status == "indexed" else "removed",
        }
