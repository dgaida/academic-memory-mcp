"""Schnittstelle zum hybriden Suchindex (qmd oder native Qdrant+BM25)."""
from contextlib import contextmanager
import hashlib
import json
import logging
import os
from pathlib import Path
import pickle
import re
import subprocess
import tempfile
import threading
import time
from typing import Any, Dict, Iterator, List, Optional
import numpy as np
from mcp_university.config import get_config
from mcp_university.utils.torch_utils import get_device

try:
    import portalocker
    PORTALOCKER_AVAILABLE = True
except ImportError:
    portalocker = None
    PORTALOCKER_AVAILABLE = False

try:
    from qdrant_client import QdrantClient, models
    from sentence_transformers import SentenceTransformer
    from rank_bm25 import BM25Okapi
    NATIVE_AVAILABLE = True
except ImportError:
    NATIVE_AVAILABLE = False

logger = logging.getLogger(__name__)

_MODEL_CACHE = {}
DEFAULT_LOCK_TIMEOUT_SECONDS = 30.0
QDRANT_RETRY_INTERVAL_SECONDS = 0.2


def get_model(model_name: str, offline: bool = False) -> Any:
    """Gibt ein SentenceTransformer-Modell aus dem Cache zurück oder lädt es.

    Args:
        model_name (str): Name oder Pfad des SentenceTransformer-Modells.
        offline (bool): Wenn True, wird ausschließlich lokal geladen.

    Returns:
        Any: Geladenes SentenceTransformer-Modell.
    """
    if model_name in _MODEL_CACHE:
        return _MODEL_CACHE[model_name]

    logger.info(f"Loading SentenceTransformer model: {model_name}")
    device = str(get_device())
    try:
        logger.info(f"Versuche Embedding-Modell lokal zu laden: {model_name} auf {device}")
        model = SentenceTransformer(model_name, local_files_only=True, device=device)
        logger.info(f"ERFOLG: Modell {model_name} wurde LOKAL geladen.")
    except Exception as e:
        if offline:
            logger.error(f"Modell {model_name} nicht lokal gefunden und Offline-Modus ist aktiv: {e}")
            raise
        logger.info(f"Modell nicht lokal gefunden. Lade von Hugging Face: {model_name}")
        model = SentenceTransformer(model_name, device=device)

    _MODEL_CACHE[model_name] = model
    return model

class SearchIndex:
    """Schnittstelle zum Suchindex.

    Nutzt vorrangig das 'qmd' CLI-Tool. Falls nicht vorhanden, wird eine native
    Python-Implementierung als Fallback verwendet.
    """

    def __init__(
        self,
        location: str,
        embedding_model_name: str = "BAAI/bge-m3",
        store: Any = None,
        lock_timeout: float = DEFAULT_LOCK_TIMEOUT_SECONDS,
        use_qmd: bool = True,
    ) -> None:
        """Initialisiert den SearchIndex.

        Args:
            location (str): Pfad zum Speicherort des Index.
            embedding_model_name (str): Name des Embedding-Modells.
            store (MetadataStore, optional): Metadaten-Speicher zur Anreicherung der Ergebnisse.
            lock_timeout (float): Maximale Wartezeit in Sekunden auf den Dateilock.
            use_qmd: Ob die globale qmd-Suche diesem Index vorgeschaltet wird.
        """
        self.location = Path(location)
        self.store = store
        self.location.mkdir(parents=True, exist_ok=True)
        self.embedding_model_name = embedding_model_name
        self.lock_timeout = lock_timeout
        self.lock_path = self.location / ".search_index.lock"
        self.client: Optional[Any] = None
        self._thread_lock = threading.RLock()
        self._corpus_mtime: Optional[float] = None
        self._bm25_mtime: Optional[float] = None
        self._model = None

        self.use_shell = os.name == 'nt'
        self._qmd_available = use_qmd and self._check_qmd()

        if self._qmd_available:
            logger.info("Using qmd CLI as primary search backend.")
        elif use_qmd:
            logger.warning("qmd CLI not found. Falling back to native Python implementation. Install with: npm install -g @tobilu/qmd")
            if not NATIVE_AVAILABLE:
                logger.error("Native search dependencies missing. Search will be unavailable.")
        else:
            logger.debug("qmd ist für diesen klassenspezifischen Index deaktiviert.")

        # Initialize native components anyway as fallback
        if NATIVE_AVAILABLE:
            self._init_native()

    def _check_qmd(self) -> bool:
        """Prüft, ob das qmd-Tool verfügbar ist.

        Returns:
            bool: True, wenn die qmd-CLI verfügbar ist.
        """
        try:
            logger.debug("Checking for qmd CLI availability...")
            result = subprocess.run(["qmd", "--version"],
                           capture_output=True,
                           shell=self.use_shell,
                           check=True,
                           text=True)
            logger.debug(f"qmd version: {result.stdout.strip()}")
            return True
        except (subprocess.CalledProcessError, FileNotFoundError) as e:
            logger.debug(f"qmd check failed: {e}")
            return False

    @property
    def model(self) -> Any:
        """Gibt das SentenceTransformer-Modell zurück (Lazy Loading).

        Returns:
            Any: Das geladene SentenceTransformer-Modell.
        """
        config = get_config()
        return get_model(self.embedding_model_name, offline=config.offline)

    def _init_native(self) -> None:
        """Initialisiert die native Fallback-Suche."""
        logger.info(f"Initializing native search with model: {self.embedding_model_name}")
        self.collection_name = "university_documents"

        self.bm25_path = self.location / "bm25_index.pkl"
        self.corpus_path = self.location / "corpus.json"

        with self._index_lock():
            self._load_bm25()

    @contextmanager
    def _index_lock(self) -> Iterator[None]:
        """Synchronisiert Index-Zugriffe innerhalb und zwischen Prozessen.

        Yields:
            Iterator[None]: Kontext mit gehaltenem Thread- und Dateilock.
        """
        self.location.mkdir(parents=True, exist_ok=True)
        with self._thread_lock:
            if not PORTALOCKER_AVAILABLE or portalocker is None:
                yield
                return

            try:
                with portalocker.Lock(
                    str(self.lock_path),
                    mode="a+",
                    timeout=self.lock_timeout,
                    check_interval=0.1,
                    fail_when_locked=False,
                ):
                    yield
            except Exception as exc:
                logger.error(f"Fehler beim Erwerben des Index-Locks {self.lock_path}: {exc}")
                raise

    def _open_qdrant_client(self) -> Any:
        """Öffnet den lokalen QdrantClient mit kurzem Retry bei fremdem Lock.

        Returns:
            Any: Geöffnete QdrantClient-Instanz.
        """
        deadline = time.monotonic() + min(self.lock_timeout, 5.0)
        while True:
            try:
                return QdrantClient(path=str(self.location))
            except RuntimeError as exc:
                if "already accessed by another instance" not in str(exc):
                    raise
                if time.monotonic() >= deadline:
                    logger.error(
                        f"Qdrant-Speicher {self.location} wird weiterhin von einem anderen "
                        "Prozess gesperrt (ggf. laufenden Watchdog neu starten)."
                    )
                    raise
                time.sleep(QDRANT_RETRY_INTERVAL_SECONDS)

    @contextmanager
    def _qdrant_session(self, ensure_collection: bool = True) -> Iterator[Any]:
        """Öffnet einen QdrantClient für eine Operation und schließt ihn danach wieder.

        Args:
            ensure_collection (bool): Ob sichergestellt werden soll, dass die Collection existiert.

        Yields:
            Iterator[Any]: Aktive QdrantClient-Instanz.
        """
        if self.client is not None:
            with self._thread_lock:
                if ensure_collection:
                    self._ensure_collection(self.client)
                yield self.client
                return

        with self._index_lock():
            qdrant_client = self._open_qdrant_client()
            try:
                if ensure_collection:
                    self._ensure_collection(qdrant_client)
                yield qdrant_client
            finally:
                if hasattr(qdrant_client, "close"):
                    try:
                        qdrant_client.close()
                    except Exception as close_exc:
                        logger.warning(f"Fehler beim Schließen des QdrantClient: {close_exc}")

    def _ensure_collection(self, client: Optional[Any] = None) -> None:
        """Stellt sicher, dass die Qdrant-Collection existiert.

        Args:
            client (Optional[Any]): Zu verwendender QdrantClient. Falls None, wird self.client genutzt.
        """
        target_client = client or self.client
        if target_client is None:
            return

        collections = target_client.get_collections().collections
        exists = any(c.name == self.collection_name for c in collections)

        if not exists:
            logger.info(f"Creating Qdrant collection: {self.collection_name}")
            dummy_vector = self.model.encode("dummy") if self.model else [0]*1024
            vector_size = len(dummy_vector)
            target_client.create_collection(
                collection_name=self.collection_name,
                vectors_config=models.VectorParams(
                    size=vector_size,
                    distance=models.Distance.COSINE
                )
            )

    def _get_mtime(self, file_path: Path) -> Optional[float]:
        """Ermittelt die Änderungszeit einer Datei, falls sie existiert.

        Args:
            file_path (Path): Zu prüfender Dateipfad.

        Returns:
            Optional[float]: Änderungszeitstempel oder None.
        """
        if not file_path.exists():
            return None
        return file_path.stat().st_mtime

    def _sync_bm25_if_changed(self) -> None:
        """Lädt Corpus und BM25-Index neu, falls ein anderer Prozess sie aktualisiert hat."""
        current_corpus_mtime = self._get_mtime(self.corpus_path)
        current_bm25_mtime = self._get_mtime(self.bm25_path)
        if current_corpus_mtime != self._corpus_mtime or current_bm25_mtime != self._bm25_mtime:
            self._load_bm25()

    def _write_corpus_locked(self) -> None:
        """Schreibt den Corpus atomar in corpus.json (erfordert gehaltenen Lock)."""
        self.corpus_path.parent.mkdir(parents=True, exist_ok=True)
        temp_fd, temp_path_str = tempfile.mkstemp(
            dir=str(self.corpus_path.parent),
            prefix=".corpus_",
            suffix=".tmp",
        )
        temp_path = Path(temp_path_str)
        try:
            with os.fdopen(temp_fd, "w", encoding="utf-8") as file_handle:
                json.dump(self.corpus, file_handle, ensure_ascii=False, indent=2)
            os.replace(temp_path, self.corpus_path)
        finally:
            if temp_path.exists():
                temp_path.unlink(missing_ok=True)
        self._corpus_mtime = self._get_mtime(self.corpus_path)

    def _load_bm25(self) -> None:
        """Loads the BM25 index and corpus."""
        self.corpus = []
        self.bm25 = None
        if self.corpus_path.exists():
            logger.debug(f"Loading corpus from {self.corpus_path}")
            with open(self.corpus_path, "r", encoding="utf-8") as f:
                self.corpus = json.load(f)
            if self.bm25_path.exists():
                logger.debug(f"Loading BM25 index from {self.bm25_path}")
                with open(self.bm25_path, "rb") as f:
                    self.bm25 = pickle.load(f)
            else:
                self._rebuild_bm25()
        self._corpus_mtime = self._get_mtime(self.corpus_path)
        self._bm25_mtime = self._get_mtime(self.bm25_path)

    def _rebuild_bm25(self) -> None:
        """Rebuilds the BM25 index from corpus."""
        if not self.corpus:
            if self.bm25_path.exists():
                self.bm25_path.unlink(missing_ok=True)
            self.bm25 = None
            self._bm25_mtime = None
            return
        logger.info(f"Rebuilding BM25 index for {len(self.corpus)} documents")
        tokenized_corpus = [doc["content"].lower().split() for doc in self.corpus]
        self.bm25 = BM25Okapi(tokenized_corpus)
        self.bm25_path.parent.mkdir(parents=True, exist_ok=True)
        temp_fd, temp_path_str = tempfile.mkstemp(
            dir=str(self.bm25_path.parent),
            prefix=".bm25_",
            suffix=".tmp",
        )
        temp_path = Path(temp_path_str)
        try:
            with os.fdopen(temp_fd, "wb") as file_handle:
                pickle.dump(self.bm25, file_handle)
            os.replace(temp_path, self.bm25_path)
        finally:
            if temp_path.exists():
                temp_path.unlink(missing_ok=True)
        self._bm25_mtime = self._get_mtime(self.bm25_path)

    def add_document(self, doc_id: str, content: str, metadata: Dict[str, Any]) -> None:
        """Fügt ein Dokument zum Index hinzu (Native Implementierung).

        Args:
            doc_id (str): Eindeutige Dokument-ID (Pfad).
            content (str): Zu indexierender Textinhalt.
            metadata (Dict[str, Any]): Metadaten des Dokuments.
        """
        if not NATIVE_AVAILABLE:
            return

        logger.debug(f"Adding document to native index: {doc_id}")
        vector = self.model.encode(content).tolist()
        doc_hash = int(hashlib.md5(doc_id.encode()).hexdigest(), 16) % (2**63 - 1)

        with self._qdrant_session(ensure_collection=True) as qdrant_client:
            self._sync_bm25_if_changed()
            qdrant_client.upsert(
                collection_name=self.collection_name,
                points=[
                    models.PointStruct(
                        id=doc_hash,
                        vector=vector,
                        payload={"doc_id": doc_id, "content": content, **metadata}
                    )
                ]
            )

            self.corpus = [doc for doc in self.corpus if doc["doc_id"] != doc_id]
            self.corpus.append({"doc_id": doc_id, "content": content, "metadata": metadata})
            self._write_corpus_locked()
            self._rebuild_bm25()

    def delete_document(self, doc_id: str) -> None:
        """Löscht ein Dokument aus dem Index (Native Implementierung).

        Args:
            doc_id (str): ID (Pfad) des Dokuments.
        """
        if not NATIVE_AVAILABLE:
            return

        logger.debug(f"Deleting document from native index: {doc_id}")
        doc_hash = int(hashlib.md5(doc_id.encode()).hexdigest(), 16) % (2**63 - 1)

        with self._qdrant_session(ensure_collection=True) as qdrant_client:
            self._sync_bm25_if_changed()
            # Lösche aus Qdrant
            qdrant_client.delete(
                collection_name=self.collection_name,
                points_selector=models.PointIdsList(points=[doc_hash])
            )

            # Lösche aus Corpus und BM25
            self.corpus = [doc for doc in self.corpus if doc["doc_id"] != doc_id]
            self._write_corpus_locked()
            self._rebuild_bm25()


    def add_documents(self, documents: List[Dict[str, Any]]) -> None:
        """Fügt mehrere Dokumente zum Index hinzu.

        Args:
            documents (List[Dict[str, Any]]): Liste von Dokumenten mit 'doc_id', 'content' und 'metadata'.
        """
        if not NATIVE_AVAILABLE or not documents:
            return

        logger.info(f"Adding {len(documents)} documents to native index")

        contents = [doc["content"] for doc in documents]
        vectors = self.model.encode(contents).tolist()

        points = []
        new_corpus_entries = []
        doc_ids_to_remove = set()

        for doc, vector in zip(documents, vectors):
            doc_id = doc["doc_id"]
            content = doc["content"]
            metadata = doc.get("metadata", {})
            doc_hash = int(hashlib.md5(doc_id.encode()).hexdigest(), 16) % (2**63 - 1)

            points.append(models.PointStruct(
                id=doc_hash,
                vector=vector,
                payload={"doc_id": doc_id, "content": content, **metadata}
            ))

            doc_ids_to_remove.add(doc_id)
            new_corpus_entries.append({"doc_id": doc_id, "content": content, "metadata": metadata})

        with self._qdrant_session(ensure_collection=True) as qdrant_client:
            self._sync_bm25_if_changed()
            # Batch Upsert in Qdrant
            qdrant_client.upsert(
                collection_name=self.collection_name,
                points=points
            )

            # Update local corpus
            self.corpus = [doc for doc in self.corpus if doc["doc_id"] not in doc_ids_to_remove]
            self.corpus.extend(new_corpus_entries)
            self._write_corpus_locked()
            self._rebuild_bm25()

    def replace_source_documents(
        self,
        source_file: str,
        documents: List[Dict[str, Any]],
    ) -> None:
        """Ersetzt alle Chunks einer Quelldatei atomar im lokalen Suchbestand.

        Args:
            source_file: Pfad der geparsten Quelldatei.
            documents: Neue Chunks mit ``doc_id``, ``content`` und ``metadata``.

        Returns:
            None
        """
        if not NATIVE_AVAILABLE:
            return
        normalized_source = os.path.normcase(os.path.abspath(source_file))
        vectors = self.model.encode([document["content"] for document in documents]).tolist() if documents else []
        with self._qdrant_session(ensure_collection=True) as qdrant_client:
            self._sync_bm25_if_changed()
            old_documents = [
                document
                for document in self.corpus
                if os.path.normcase(os.path.abspath(str(document.get("metadata", {}).get("source_file", ""))))
                == normalized_source
            ]
            old_point_ids = [
                int(hashlib.md5(document["doc_id"].encode()).hexdigest(), 16) % (2**63 - 1)
                for document in old_documents
            ]
            if old_point_ids:
                qdrant_client.delete(
                    collection_name=self.collection_name,
                    points_selector=models.PointIdsList(points=old_point_ids),
                )
            self.corpus = [document for document in self.corpus if document not in old_documents]

            points = []
            for document, vector in zip(documents, vectors):
                metadata = document.get("metadata", {})
                document_id = document["doc_id"]
                point_id = int(hashlib.md5(document_id.encode()).hexdigest(), 16) % (2**63 - 1)
                points.append(
                    models.PointStruct(
                        id=point_id,
                        vector=vector,
                        payload={"doc_id": document_id, "content": document["content"], **metadata},
                    )
                )
                self.corpus.append(
                    {"doc_id": document_id, "content": document["content"], "metadata": metadata}
                )
            if points:
                qdrant_client.upsert(collection_name=self.collection_name, points=points)
            self._write_corpus_locked()
            self._rebuild_bm25()

    def source_has_content_hash(self, source_file: str, content_hash: str) -> bool:
        """Prüft, ob eine Quelle bereits mit demselben Inhalt indexiert ist.

        Args:
            source_file: Pfad der Quelldatei.
            content_hash: SHA-256-Hash des aktuellen Dateiinhalts.

        Returns:
            bool: True, wenn vorhandene Chunks denselben Inhalts-Hash tragen.
        """
        if not NATIVE_AVAILABLE:
            return False
        self._sync_bm25_if_changed()
        normalized_source = os.path.normcase(os.path.abspath(source_file))
        source_documents = [
            document
            for document in self.corpus
            if os.path.normcase(
                os.path.abspath(str(document.get("metadata", {}).get("source_file", "")))
            )
            == normalized_source
        ]
        return bool(source_documents) and all(
            document.get("metadata", {}).get("source_hash") == content_hash
            for document in source_documents
        )

    def remove_missing_source_documents(
        self,
        source_root: Path,
        existing_sources: List[Path],
    ) -> None:
        """Entfernt Chunks gelöschter Dateien unterhalb eines Memory-Ordners.

        Args:
            source_root: Überwachter Memory-Wurzelordner.
            existing_sources: Aktuell vorhandene und unterstützte Quelldateien.

        Returns:
            None
        """
        normalized_root = os.path.normcase(os.path.abspath(str(source_root)))
        existing = {
            os.path.normcase(os.path.abspath(str(source_path))) for source_path in existing_sources
        }
        indexed_sources = {
            os.path.normcase(os.path.abspath(str(document.get("metadata", {}).get("source_file", ""))))
            for document in self.corpus
        }
        for indexed_source in indexed_sources:
            try:
                belongs_to_root = os.path.commonpath([normalized_root, indexed_source]) == normalized_root
            except ValueError:
                belongs_to_root = False
            if belongs_to_root and indexed_source not in existing:
                self.replace_source_documents(indexed_source, [])

    def search(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        """Führt eine Suche aus, bevorzugt via qmd.

        Args:
            query (str): Die Suchanfrage.
            top_k (int): Maximale Anzahl der Treffer.

        Returns:
            List[Dict[str, Any]]: Gefundene Dokumente mit Relevanz-Scores.
        """
        logger.info(f"Searching for: '{query}' (top_k={top_k})")

        if self._qmd_available:
            logger.debug("Attempting search via qmd CLI")
            qmd_results = self._search_qmd(query, top_k)
            if qmd_results:
                logger.debug(f"qmd returned {len(qmd_results)} results")
                return qmd_results
            logger.debug("qmd search returned no results, falling back to native")

        if NATIVE_AVAILABLE:
            logger.debug("Executing native search (Qdrant + BM25)")
            return self._search_native(query, top_k)

        logger.error("No search implementation available.")
        return []

    def _enrich_with_summary(self, path: str, default_content: str) -> str:
        """Versucht, den Inhalt durch die gespeicherte Zusammenfassung zu ersetzen.

        Args:
            path (str): Dateipfad des Dokuments.
            default_content (str): Fallback-Inhalt, falls keine Zusammenfassung existiert.

        Returns:
            str: Gespeicherte Zusammenfassung oder Fallback-Inhalt.
        """
        if not self.store:
            return default_content

        try:
            file_data = self.store.get_file(path)
            if file_data:
                # file_data: (id, path, hash, mtime, type, last_indexed, folder_id)
                file_id = file_data[0]
                summary = self.store.get_summary("file", file_id)
                if summary:
                    return summary
        except Exception as e:
            logger.warning(f"Failed to fetch summary for {path}: {e}")

        return default_content

    def _search_qmd(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        """Sucht mittels qmd CLI.

        Args:
            query (str): Die Suchanfrage.
            top_k (int): Maximale Anzahl der Treffer.

        Returns:
            List[Dict[str, Any]]: Gefundene Dokumente aus qmd.
        """
        try:
            # Try 'query' (hybrid) first
            logger.debug("Executing 'qmd query'...")
            result = subprocess.run([
                "qmd", "query", query, "--json", "-n", str(top_k)
            ], capture_output=True, text=True, shell=self.use_shell)

            if result.returncode != 0:
                logger.debug(f"'qmd query' failed (rc={result.returncode}), trying 'qmd search'...")
                # Fallback to simple 'search'
                result = subprocess.run([
                    "qmd", "search", query, "--json", "-n", str(top_k)
                ], capture_output=True, text=True, shell=self.use_shell)

            if result.returncode == 0:
                stdout = result.stdout
                match = re.search(r'\[\s*\{.*\}\s*\]', stdout, re.DOTALL)
                if match:
                    json_results = json.loads(match.group(0))
                    formatted = []
                    for res in json_results:
                        path = res.get("file", res.get("path", ""))
                        content = res.get("snippet", "")
                        # Immer die Zusammenfassung bevorzugen, falls vorhanden
                        content = self._enrich_with_summary(path, content)

                        formatted.append({
                            "path": path,
                            "content": content,
                            "filename": res.get("title", ""),
                            "score": res.get("score", 0),
                            "metadata": res
                        })
                    return formatted
                else:
                    logger.debug("No JSON array found in qmd output.")
            else:
                logger.debug(f"qmd CLI returned error: {result.stderr}")
        except Exception as e:
            logger.error(f"qmd search failed: {e}")
        return []

    def _search_native(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        """Sucht mittels nativer Python-Implementierung.

        Args:
            query (str): Die Suchanfrage.
            top_k (int): Maximale Anzahl der Treffer.

        Returns:
            List[Dict[str, Any]]: Sortierte Treffer aus Qdrant- und BM25-Suche.
        """
        logger.debug("Encoding query vector...")
        query_vector = self.model.encode(query).tolist()

        logger.debug("Querying Qdrant...")
        with self._qdrant_session(ensure_collection=True) as qdrant_client:
            self._sync_bm25_if_changed()
            query_res = qdrant_client.query_points(
                collection_name=self.collection_name,
                query=query_vector,
                limit=top_k * 2
            )
            bm25_index = self.bm25
            corpus_snapshot = list(self.corpus)

        dense_results = getattr(query_res, "points", query_res)

        results_map = {}
        for res in dense_results:
            path = res.payload["doc_id"]
            content = self._enrich_with_summary(path, res.payload["content"])
            results_map[path] = {
                "path": path,
                "content": content,
                "filename": res.payload.get("filename", ""),
                "score": res.score,
                "metadata": res.payload
            }

        if bm25_index:
            logger.debug("Executing BM25 scoring...")
            tokenized_query = query.lower().split()
            scores = bm25_index.get_scores(tokenized_query)
            top_n = np.argsort(scores)[::-1][:top_k * 2]
            for idx in top_n:
                if scores[idx] > 0:
                    doc = corpus_snapshot[idx]
                    path = doc["doc_id"]
                    if path in results_map:
                        results_map[path]["score"] += float(scores[idx]) * 0.1
                    else:
                        content = self._enrich_with_summary(path, doc["content"])
                        results_map[path] = {
                            "path": path,
                            "content": content,
                            "score": float(scores[idx]),
                            "metadata": doc["metadata"],
                            "filename": doc["metadata"].get("filename", "")
                        }

        sorted_results = sorted(results_map.values(), key=lambda x: x["score"], reverse=True)
        logger.debug(f"Native search found {len(sorted_results)} candidates.")
        return sorted_results[:top_k]


def perform_search(query: str, cfg: Any, store: Any, idx: Any) -> None:
    """Führt eine hybride Suche über die indexierten Dokumente aus und generiert eine Antwort.

    Args:
        query: Der Suchbegriff oder die Frage.
        cfg: Die Konfiguration des Systems.
        store: Der Metadatenspeicher.
        idx: Der Suchindex.
    """
    from ..summarizer.engine import Summarizer

    results = idx.search(query)

    print("\n" + "="*50)
    print("SUCHERGEBNISSE")
    print("="*50 + "\n")

    context_parts = []
    for res in results:
        print(f"[{res['score']:.2f}] {res['filename']} ({res['path']})")
        print(f"  {res['content'][:200]}...\n")
        context_parts.append(f"Quelle: {res['filename']}\nInhalt: {res['content']}")

    if results:
        print("="*50)
        print("GENERIERTE ANTWORT")
        print("="*50 + "\n")

        summarizer = Summarizer(cfg.llm.model, cfg.llm.base_url)
        context = "\n\n---\n\n".join(context_parts)
        answer = summarizer.answer_question(query, context)

        if answer:
            print(answer)
        else:
            print("Fehler beim Generieren der Antwort.")
        print("\n" + "="*50)
    else:
        print("Keine relevanten Dokumente gefunden.")
