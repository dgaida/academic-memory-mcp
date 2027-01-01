"""Watchdog für rekursive Zusammenfassungen von classifier_paths-Ordnern."""
import json
import logging
import os
import shutil
import subprocess
import sys
import time
import re
import sqlite3
from concurrent.futures import Executor, Future, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from threading import Event, Lock
from typing import Any, Iterable, List, Optional
from urllib.parse import urljoin
from urllib.request import urlopen

import yaml
from academic_parser.factory import ParserFactory
from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from mcp_university.retrieval.memory_indexer import MemoryIndexer
from mcp_university.metadata.tag_store import EmailTagStore
from mcp_university.utils.email_tagger import (
    TAGS_SUGGESTIONS_FILENAME,
    apply_approved_tags_for_cluster,
    cluster_tags_suggestions_path,
    default_email_tags_db_path,
    load_class_paths,
)
from mcp_university.utils.memory import normalize_memory_class_paths, resolve_memory_index_names
from mcp_university.utils.semester import get_semester

from .crawler import Crawler
from .todos_overview import TODOS_OVERVIEW_FILENAME, update_todos_overview_for_class

logger = logging.getLogger(__name__)

SEMESTER_FOLDER_PATTERN = re.compile(r"^(?P<year>\d{4})(?:_(?P<end_year>\d{2}))?_(?P<term>SoSe|WS)$", re.IGNORECASE)


def migrate_students_to_mail_semester(
    watch_roots: Iterable[Path],
    academic_parser: Any,
) -> int:
    """Verschiebt Studentenordner in das Semester ihrer ältesten Archivmail.

    Es werden ausschließlich Klassenarchive mit unmittelbaren Semesterordnern,
    Studentenordnern sowie ``Inbox`` und ``SentItems`` betrachtet. Die zugehörige
    ``.<Student>_summary.md`` wird gemeinsam mit dem Studentenordner verschoben.

    Args:
        watch_roots (Iterable[Path]): Konfigurierte Klassenarchiv-Wurzeln.
        academic_parser (Any): Parser mit ``mail_parser.get_email_details``.

    Returns:
        int: Anzahl verschobener Studentenordner.
    """
    moved_count = 0
    for root in watch_roots:
        if not root.is_dir():
            continue
        semester_dirs = [path for path in root.iterdir() if path.is_dir() and _semester_sort_key(path.name)]
        for semester_dir in semester_dirs:
            for student_dir in (path for path in semester_dir.iterdir() if path.is_dir()):
                oldest_date = _oldest_student_mail_date(student_dir, academic_parser)
                if oldest_date is None:
                    continue
                target_name = _semester_for_date(oldest_date)
                target_key = _semester_sort_key(target_name)
                current_key = _semester_sort_key(semester_dir.name)
                if target_key is None or current_key is None or target_key == current_key:
                    continue
                target_semester = root / target_name
                target_student = target_semester / student_dir.name
                source_semester_name = semester_dir.name
                try:
                    target_semester.mkdir(parents=True, exist_ok=True)
                    _merge_or_move_student(student_dir, target_student)
                    summary_path = semester_dir / f".{student_dir.name}_summary.md"
                    target_summary = target_semester / summary_path.name
                    if summary_path.exists() and not target_summary.exists():
                        shutil.move(str(summary_path), str(target_summary))
                    elif summary_path.exists():
                        summary_path.unlink()
                    moved_count += 1
                    logger.info(
                        "Studentenordner anhand der ältesten Mail von %s nach %s verschoben: %s",
                        source_semester_name,
                        target_name,
                        student_dir,
                    )
                except OSError as exc:
                    logger.warning("Studentenordner konnte nicht verschoben werden: %s (%s)", student_dir, exc)
    return moved_count


def _semester_sort_key(name: str) -> Optional[tuple[int, int]]:
    """Erzeugt einen chronologischen Vergleichsschlüssel für einen Semesternamen.

    Args:
        name (str): Semesterordnername.

    Returns:
        Optional[tuple[int, int]]: Jahr und Halbjahresindex oder None.
    """
    match = SEMESTER_FOLDER_PATTERN.match(name)
    if not match:
        return None
    return int(match.group("year")), 1 if match.group("term").casefold() == "sose" else 0


def _semester_for_date(value: Any) -> str:
    """Wandelt ein Parserdatum in einen Semesterordnernamen um.

    Args:
        value (Any): Parserdatum als datetime oder ISO-/deutscher Datumsstring.

    Returns:
        str: Semestername.
    """
    if isinstance(value, datetime):
        return get_semester(value)
    text = str(value or "")
    try:
        return get_semester(datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None))
    except ValueError:
        pass
    for format_string in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d.%m.%Y"):
        try:
            return get_semester(datetime.strptime(text[:19], format_string))
        except ValueError:
            continue
    return ""


def _oldest_student_mail_date(student_dir: Path, academic_parser: Any) -> Optional[str]:
    """Ermittelt das älteste Parserdatum aus Inbox und SentItems.

    Args:
        student_dir (Path): Studentenordner.
        academic_parser (Any): Parser für Mailmetadaten.

    Returns:
        Optional[str]: Ältestes Datum als ISO-sortierbarer Text.
    """
    dates = []
    for folder_name in ("Inbox", "SentItems"):
        folder = student_dir / folder_name
        if not folder.is_dir():
            continue
        for mail_path in folder.iterdir():
            if mail_path.suffix.lower() not in {".eml", ".msg"}:
                continue
            try:
                details = academic_parser.mail_parser.get_email_details(mail_path)
                date_value = details.get("date") if isinstance(details, dict) else None
                semester_name = _semester_for_date(date_value)
                if semester_name:
                    semester_key = _semester_sort_key(semester_name)
                    if semester_key is not None:
                        dates.append((semester_key, str(date_value)))
            except (OSError, ValueError, TypeError) as exc:
                logger.debug("Maildatum konnte nicht gelesen werden: %s (%s)", mail_path, exc)
    if not dates:
        return None
    return min(dates, key=lambda item: item[0])[1]


def _merge_or_move_student(source: Path, target: Path) -> None:
    """Verschiebt einen Studentenordner oder führt ihn am Ziel zusammen.

    Args:
        source (Path): Ursprünglicher Studentenordner.
        target (Path): Zielordner.

    Returns:
        None
    """
    if not target.exists():
        shutil.move(str(source), str(target))
        return
    for child in list(source.iterdir()):
        destination = target / child.name
        if child.is_dir() and destination.exists():
            for nested in list(child.iterdir()):
                shutil.move(str(nested), str(destination / nested.name))
            child.rmdir()
        elif not destination.exists():
            shutil.move(str(child), str(destination))
    source.rmdir()


@dataclass(frozen=True)
class WatchdogTask:
    """Beschreibt eine sichtbare Aufgabe des laufenden Watchdogs.

    Args:
        task_type: Technischer Aufgabentyp.
        path: Betroffener Quellpfad.
        label: Deutsche Bezeichnung für die GUI.
        enqueued_at: Zeitpunkt der letzten Vormerkung.
    """

    task_type: str
    path: str
    label: str
    enqueued_at: float


class WatchdogRuntimeState:
    """Hält flüchtigen, threadsicheren GUI-Zustand eines Watchdog-Laufs."""

    def __init__(self) -> None:
        """Initialisiert einen leeren Laufzeitstatus im Arbeitsspeicher."""
        self.started_at = time.time()
        self._lock = Lock()
        self._current_tasks: set[WatchdogTask] = set()
        self._memory_files: dict[str, dict[str, Any]] = {}

    def begin_task(self, task: WatchdogTask) -> None:
        """Markiert eine Aufgabe als aktuell laufend.

        Args:
            task: Laufende Watchdog-Aufgabe.

        Returns:
            None
        """
        with self._lock:
            self._current_tasks.add(task)

    def finish_task(self, task: WatchdogTask) -> None:
        """Entfernt eine Aufgabe aus der Anzeige der aktuellen Verarbeitung.

        Args:
            task: Abgeschlossene oder fehlgeschlagene Aufgabe.

        Returns:
            None
        """
        with self._lock:
            self._current_tasks.discard(task)

    def store_memory_report(self, report: dict[str, Any]) -> None:
        """Speichert den Bericht einer persistenten Memory-Indexierung für die GUI.

        Args:
            report: Indexstatus, Konfiguration und tatsächlich persistierte Chunks.

        Returns:
            None
        """
        normalized_path = str(report["source_file"])
        with self._lock:
            stored_report = dict(report)
            stored_report["chunks"] = list(report.get("chunks", []))
            stored_report["indexed_at"] = time.time()
            self._memory_files[normalized_path] = stored_report

    def snapshot(self) -> dict[str, Any]:
        """Liefert eine vom internen Zustand unabhängige Momentaufnahme.

        Returns:
            dict[str, Any]: Startzeit, aktuelle Aufgabe und Memory-Indexberichte.
        """
        with self._lock:
            current_tasks = sorted(
                self._current_tasks,
                key=lambda task: (task.enqueued_at, task.task_type, task.path),
            )
            return {
                "started_at": self.started_at,
                # Das Einzelfeld bleibt für bestehende API-Nutzer erhalten.
                "current_task": self._task_to_dict(current_tasks[0] if current_tasks else None),
                "current_tasks": [self._task_to_dict(task) for task in current_tasks],
                "memory_files": {
                    path: {**report, "chunks": list(report.get("chunks", []))}
                    for path, report in self._memory_files.items()
                },
            }

    @staticmethod
    def _task_to_dict(task: Optional[WatchdogTask]) -> Optional[dict[str, Any]]:
        """Konvertiert eine Aufgabe in ein GUI-kompatibles Dictionary.

        Args:
            task: Optionale Watchdog-Aufgabe.

        Returns:
            Optional[dict[str, Any]]: Serialisierbare Aufgabe oder None.
        """
        if task is None:
            return None
        return {
            "task_type": task.task_type,
            "path": task.path,
            "label": task.label,
            "enqueued_at": task.enqueued_at,
        }


class MemoryOKFPathLoader:
    """Lädt eindeutige Memory-Quellen und zugehörige OKF-Ziele."""

    def __init__(self, config: Any, paths_config: Optional[Path] = None) -> None:
        """Initialisiert den Loader.

        Args:
            config: Anwendungskonfiguration mit ``config_dir``.
            paths_config: Optionaler Pfad zu ``classifier_memory_paths.yaml``.

        Returns:
            None
        """
        self.config = config
        self.paths_config = paths_config or config.config_dir / "classifier_memory_paths.yaml"

    def load(self) -> dict[Path, Path]:
        """Lädt bestehende Memory-Ordner und leitet benachbarte OKF-Ziele ab.

        Ein bereits konfigurierter ``okf``-Pfad wird auf seinen parallelen
        ``Memory``-Ordner zurückgeführt. Für einen Memory-Pfad ist das Ziel
        immer ``<Elternordner>/okf``.

        Returns:
            dict[Path, Path]: Zuordnung von Memory-Quellen zu OKF-Zielen.
        """
        if not self.paths_config.exists():
            logger.warning(f"Keine Memory-Konfiguration gefunden: {self.paths_config}")
            return {}
        try:
            raw_config = yaml.safe_load(self.paths_config.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError) as exc:
            logger.error(f"Memory-Konfiguration konnte nicht geladen werden: {exc}")
            return {}

        bundles: dict[Path, Path] = {}
        for raw_path in raw_config.get("class_paths", {}).values():
            if not raw_path:
                continue
            configured_path = Path(str(raw_path)).expanduser()
            if configured_path.name.lower() == "okf":
                memory_path = configured_path.parent / "Memory"
                okf_path = configured_path
            else:
                memory_path = configured_path
                okf_path = configured_path.parent / "okf"
            if memory_path.exists() and memory_path.is_dir():
                bundles[memory_path.resolve()] = okf_path.resolve()
            else:
                logger.warning(f"Memory-Pfad existiert nicht oder ist kein Ordner: {memory_path}")
        return dict(sorted(bundles.items(), key=lambda item: str(item[0]).lower()))


class MemoryIndexPathLoader:
    """Ordnet jedem konfigurierten Memory-Ordner seinen persistenten Index zu."""

    def __init__(self, config: Any, paths_config: Optional[Path] = None) -> None:
        """Initialisiert den Loader.

        Args:
            config: Anwendungskonfiguration mit ``config_dir``.
            paths_config: Optionaler Pfad zu ``classifier_memory_paths.yaml``.

        Returns:
            None
        """
        self.config = config
        self.paths_config = paths_config or config.config_dir / "classifier_memory_paths.yaml"

    def load(self) -> dict[Path, str]:
        """Lädt eindeutige Memory-Quellen und ihre aufgelösten Indexnamen.

        Returns:
            dict[Path, str]: Zuordnung eines Memory-Ordners zum Indexnamen.
        """
        if not self.paths_config.exists():
            return {}
        try:
            raw_config = yaml.safe_load(self.paths_config.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError) as exc:
            logger.error(f"Memory-Konfiguration konnte nicht geladen werden: {exc}")
            return {}
        normalized_paths = normalize_memory_class_paths(raw_config.get("class_paths", {}))
        class_to_index = resolve_memory_index_names(normalized_paths)
        result = {}
        for class_name, memory_path in normalized_paths.items():
            path = Path(memory_path)
            if path.exists() and path.is_dir():
                result[path.resolve()] = class_to_index[class_name]
        return dict(sorted(result.items(), key=lambda item: str(item[0]).lower()))


class MemoryIndexUpdateQueue:
    """Indexiert geänderte Memory-Dateien persistent in Qdrant und BM25."""

    def __init__(
        self,
        indexer: MemoryIndexer,
        memory_indexes: dict[Path, str],
        supported_extensions: Iterable[str],
        debounce_seconds: float = 5.0,
        runtime_state: Optional[WatchdogRuntimeState] = None,
    ) -> None:
        """Initialisiert die Memory-Index-Warteschlange.

        Args:
            indexer: Gemeinsame Memory-Ingestion.
            memory_indexes: Zuordnung von Memory-Ordnern zu Indexnamen.
            supported_extensions: Indexierbare Dateiendungen.
            debounce_seconds: Ruhezeit vor der Verarbeitung.
            runtime_state: Laufzeitstatus für die GUI.

        Returns:
            None
        """
        self.indexer = indexer
        self.memory_indexes = {path.resolve(): name for path, name in memory_indexes.items()}
        self.supported_extensions = {extension.lower() for extension in supported_extensions}
        self.debounce_seconds = debounce_seconds
        self.runtime_state = runtime_state
        self._pending: dict[Path, float] = {}
        self._lock = Lock()

    def enqueue_path(self, changed_path: Path) -> None:
        """Merkt eine geänderte oder gelöschte Memory-Datei vor.

        Args:
            changed_path: Betroffener Datei- oder Ordnerpfad.

        Returns:
            None
        """
        if changed_path.suffix and changed_path.suffix.lower() not in self.supported_extensions:
            return
        if self._find_memory_root(changed_path) is None:
            return
        with self._lock:
            self._pending[changed_path.absolute()] = time.time()
        logger.info(f"Memory-Indexierung vorgemerkt: {changed_path}")

    def process_due(self, force: bool = False) -> None:
        """Verarbeitet fällige Dateiänderungen und persistiert deren Chunks.

        Args:
            force: Ignoriert die Debounce-Zeit.

        Returns:
            None
        """
        now = time.time()
        with self._lock:
            due_paths = [
                path for path, changed_at in self._pending.items()
                if force or now - changed_at >= self.debounce_seconds
            ]
        for changed_path in due_paths:
            memory_root = self._find_memory_root(changed_path)
            if memory_root is None:
                self._mark_done(changed_path)
                continue
            index_name = self.memory_indexes[memory_root]
            task = WatchdogTask(
                "memory_index",
                str(changed_path),
                "Memory-Chunks persistent indexieren",
                now,
            )
            try:
                if self.runtime_state:
                    self.runtime_state.begin_task(task)
                if changed_path.exists() and changed_path.is_dir():
                    self._index_directory(index_name, changed_path)
                elif changed_path.exists():
                    report = self.indexer.index_file(index_name, changed_path)
                    if self.runtime_state and report["status"] != "skipped":
                        self.runtime_state.store_memory_report(report)
                elif changed_path.suffix:
                    report = self.indexer.delete_file(index_name, changed_path)
                    if self.runtime_state:
                        self.runtime_state.store_memory_report(report)
                else:
                    self.indexer.delete_tree(index_name, changed_path)
                self._mark_done(changed_path)
            except Exception as exc:
                logger.exception(f"Memory-Indexierung fehlgeschlagen für {changed_path}: {exc}")
            finally:
                if self.runtime_state:
                    self.runtime_state.finish_task(task)

    def pending_tasks_snapshot(self) -> list[WatchdogTask]:
        """Liefert die vorgemerkten Memory-Indexierungen.

        Returns:
            list[WatchdogTask]: Sichtbare Aufgaben für die GUI.
        """
        with self._lock:
            return [
                WatchdogTask("memory_index", str(path), "Memory-Chunks persistent indexieren", changed_at)
                for path, changed_at in sorted(self._pending.items(), key=lambda item: str(item[0]).lower())
            ]

    def _index_directory(self, index_name: str, directory: Path) -> None:
        """Indexiert alle unterstützten Dateien eines geänderten Verzeichnisses.

        Args:
            index_name: Zielindex.
            directory: Zu synchronisierendes Verzeichnis.

        Returns:
            None
        """
        reports = self.indexer.sync_directory(index_name, directory)
        if self.runtime_state:
            for report in reports:
                self.runtime_state.store_memory_report(report)

    def _find_memory_root(self, changed_path: Path) -> Optional[Path]:
        """Findet den längsten passenden Memory-Wurzelordner.

        Args:
            changed_path: Zu prüfender Pfad.

        Returns:
            Optional[Path]: Passender Memory-Ordner oder None.
        """
        path_key = os.path.normcase(os.path.abspath(str(changed_path)))
        matches = []
        for memory_root in self.memory_indexes:
            root_key = os.path.normcase(os.path.abspath(str(memory_root)))
            if path_key == root_key or path_key.startswith(root_key + os.sep):
                matches.append(memory_root)
        return max(matches, key=lambda path: len(str(path))) if matches else None

    def _mark_done(self, changed_path: Path) -> None:
        """Entfernt einen erfolgreich verarbeiteten Pfad aus der Queue.

        Args:
            changed_path: Abgeschlossener Pfad.

        Returns:
            None
        """
        with self._lock:
            self._pending.pop(changed_path, None)


class OKFUpdateQueue:
    """Bündelt Memory-Änderungen und erzeugt betroffene OKF-Bundles neu."""

    def __init__(
        self,
        crawler: Crawler,
        bundles: dict[Path, Path],
        debounce_seconds: float = 5.0,
        runtime_state: Optional[WatchdogRuntimeState] = None,
    ) -> None:
        """Initialisiert die OKF-Warteschlange.

        Args:
            crawler: Crawler mit zentraler Modellkonfiguration.
            bundles: Zuordnung von Memory-Quellen zu OKF-Zielen.
            debounce_seconds: Ruhezeit vor einer Neuerzeugung.
            runtime_state: Flüchtiger Status für die Watchdog-GUI.

        Returns:
            None
        """
        self.crawler = crawler
        self.bundles = {source.resolve(): target.resolve() for source, target in bundles.items()}
        self.debounce_seconds = debounce_seconds
        self._pending: dict[Path, float] = {}
        self._lock = Lock()
        self.runtime_state = runtime_state

    def enqueue_path(self, changed_path: Path) -> None:
        """Merkt das Bundle eines geänderten Memory-Pfads vor.

        Args:
            changed_path: Geänderte Datei oder geänderter Ordner.

        Returns:
            None
        """
        path_key = str(changed_path.resolve() if changed_path.exists() else changed_path.absolute()).lower()
        for memory_path in self.bundles:
            memory_key = str(memory_path).lower()
            if path_key == memory_key or path_key.startswith(memory_key + os.sep):
                with self._lock:
                    self._pending[memory_path] = time.time()
                logger.info(f"OKF-Neuerzeugung vorgemerkt: {self.bundles[memory_path]}")
                return

    def process_due(self, force: bool = False) -> None:
        """Erzeugt fällige OKF-Bundles mit dem konfigurierten OKF-Modell neu.

        Args:
            force: Ignoriert die Debounce-Zeit.

        Returns:
            None
        """
        now = time.time()
        with self._lock:
            due_sources = [
                source
                for source, changed_at in self._pending.items()
                if force or now - changed_at >= self.debounce_seconds
            ]
        for memory_path in due_sources:
            task = WatchdogTask(
                task_type="okf",
                path=str(memory_path),
                label="OKF-Bundle erzeugen",
                enqueued_at=now,
            )
            try:
                if self.runtime_state:
                    self.runtime_state.begin_task(task)
                self._rebuild(memory_path, self.bundles[memory_path])
                with self._lock:
                    self._pending.pop(memory_path, None)
            except Exception as exc:
                logger.exception(f"OKF-Neuerzeugung für {memory_path} fehlgeschlagen: {exc}")
            finally:
                if self.runtime_state:
                    self.runtime_state.finish_task(task)

    def pending_tasks_snapshot(self) -> list[WatchdogTask]:
        """Liefert alle vorgemerkten OKF-Aufgaben threadsicher.

        Returns:
            list[WatchdogTask]: Nach Pfad sortierte Aufgaben.
        """
        with self._lock:
            return [
                WatchdogTask("okf", str(path), "OKF-Bundle erzeugen", changed_at)
                for path, changed_at in sorted(self._pending.items(), key=lambda item: str(item[0]).lower())
            ]

    def _rebuild(self, memory_path: Path, okf_path: Path) -> None:
        """Entfernt generierte Artefakte und baut ein Bundle vollständig neu.

        Args:
            memory_path: Quellordner mit PDF-Dokumenten.
            okf_path: Zielordner des OKF-Bundles.

        Returns:
            None
        """
        from okf.config import OKFConfig
        from okf.pipeline import run_okf_pipeline

        logger.info(f"Erzeuge OKF-Bundle neu: {memory_path} -> {okf_path}")
        okf_path.parent.mkdir(parents=True, exist_ok=True)
        # Persistentes Staging: Bei einem Abbruch bleiben Parser- und
        # Extraktions-Checkpoints für den nächsten Lauf erhalten.
        staging_path = okf_path.parent / f".{okf_path.name}.okf-build"
        staging_path.mkdir(parents=True, exist_ok=True)
        okf_config = OKFConfig(
            okf_dir=staging_path,
            pdf_dir=memory_path,
            spec_file=self.crawler.config.config_dir / "SPEC.md",
            secrets_file=self.crawler.config.config_dir / "secrets.env",
            api_choice=self.crawler.config.okf.provider,
            llm=self.crawler.config.okf.model,
            fallback_model=self.crawler.config.okf.fallback_model,
            ollama_host=self.crawler.config.okf.base_url,
            temperature=self.crawler.config.okf.temperature,
            max_tokens=self.crawler.config.okf.max_tokens,
            invalid_response_retries=self.crawler.config.okf.invalid_response_retries,
        )
        run_okf_pipeline(okf_config)
        okf_path.mkdir(parents=True, exist_ok=True)
        for directory_name in ("documents", "concepts", "entities", "definitions", "tables"):
            generated_directory = okf_path / directory_name
            if generated_directory.exists():
                shutil.rmtree(generated_directory)
            staged_directory = staging_path / directory_name
            if staged_directory.exists():
                shutil.move(str(staged_directory), str(generated_directory))
        staged_index = staging_path / "index.md"
        if staged_index.exists():
            shutil.copy2(staged_index, okf_path / "index.md")
        shutil.rmtree(staging_path)
        logger.info(f"OKF-Bundle aktualisiert: {okf_path}")

class ClassifierPathLoader:
    """Lädt die zu überwachenden Wurzelordner aus classifier_paths.yaml."""

    def __init__(self, config: Any, paths_config: Optional[Path] = None) -> None:
        """Initialisiert den Loader.

        Args:
            config (Any): Anwendungskonfiguration mit config_dir.
            paths_config (Optional[Path]): Optionaler expliziter Pfad zur classifier_paths-Datei.
        """
        self.config = config
        self.paths_config = paths_config

    def load(self) -> List[Path]:
        """Lädt eindeutige, existierende Watch-Roots aus classifier_paths.yaml.

        Returns:
            List[Path]: Sortierte Liste existierender Ordnerpfade.
        """
        paths_file = self._resolve_paths_file()
        if not paths_file:
            logger.warning("Keine classifier_paths.yaml gefunden; es werden keine Ordner überwacht.")
            return []

        try:
            with open(paths_file, "r", encoding="utf-8") as file_handle:
                raw_config = yaml.safe_load(file_handle) or {}
        except Exception as exc:
            logger.error(f"Fehler beim Laden von {paths_file}: {exc}")
            return []

        configured_paths = raw_config.get("class_paths", {})
        if not isinstance(configured_paths, dict):
            logger.warning(f"class_paths in {paths_file} ist kein Dictionary.")
            return []

        return self._deduplicate_existing_paths(configured_paths.values())

    def _resolve_paths_file(self) -> Optional[Path]:
        """Ermittelt die zu ladende classifier_paths-Datei.

        Returns:
            Optional[Path]: Pfad zur Datei oder None, wenn keine Datei existiert.
        """
        candidates = []
        if self.paths_config:
            candidates.append(self.paths_config)
        candidates.append(self.config.config_dir / "classifier_paths.yaml")
        candidates.append(self.config.config_dir / "classifier_paths.yaml.example")

        for candidate in candidates:
            if candidate.exists():
                return candidate
        return None

    def _deduplicate_existing_paths(self, raw_paths: Iterable[Any]) -> List[Path]:
        """Normalisiert, dedupliziert und filtert konfigurierte Ordner.

        Args:
            raw_paths (Iterable[Any]): Rohwerte aus der YAML-Datei.

        Returns:
            List[Path]: Eindeutige, existierende Ordner.
        """
        unique_paths = {}
        for raw_path in raw_paths:
            if not raw_path:
                continue
            path = Path(str(raw_path)).expanduser()
            if not path.exists() or not path.is_dir():
                logger.warning(f"Classifier-Pfad existiert nicht oder ist kein Ordner: {path}")
                continue
            resolved_path = path.resolve()
            unique_paths[str(resolved_path).lower() if os.name == "nt" else str(resolved_path)] = resolved_path
        return sorted(unique_paths.values(), key=lambda item: str(item).lower())


class RecursiveSummaryQueue:
    """Persistente Warteschlange für rekursive Ordnerzusammenfassungen."""

    def __init__(
        self,
        crawler: Crawler,
        watch_roots: List[Path],
        queue_path: Optional[Path] = None,
        debounce_seconds: float = 5.0,
        runtime_state: Optional[WatchdogRuntimeState] = None,
    ) -> None:
        """Initialisiert die Queue.

        Args:
            crawler (Crawler): Crawler mit bestehender Zusammenfassungslogik.
            watch_roots (List[Path]): Überwachte Wurzelordner.
            queue_path (Optional[Path]): Pfad der persistenten Queue-Datei.
            debounce_seconds (float): Wartezeit zum Bündeln schneller Dateiänderungen.
            runtime_state: Flüchtiger Status für die Watchdog-GUI.
        """
        self.crawler = crawler
        self.watch_roots = [root.resolve() for root in watch_roots]
        self.queue_path = queue_path or crawler.config.data_dir / "cache" / "watchdog_queue.json"
        self.debounce_seconds = debounce_seconds
        self._lock = Lock()
        self._pending_roots: set[str] = set()
        self._last_event_at: dict[str, float] = {}
        self.runtime_state = runtime_state
        self._load()

    def enqueue_path(self, changed_path: Path) -> None:
        """Stellt den Wurzelordner eines geänderten Pfades in die Queue.

        Args:
            changed_path (Path): Geänderter Datei- oder Ordnerpfad.
        """
        root = self._find_root_for_path(changed_path)
        if not root:
            logger.debug(f"Ignoriere Änderung außerhalb der Watch-Roots: {changed_path}")
            return
        self.enqueue_root(root)

    def enqueue_root(self, root: Path) -> None:
        """Stellt einen überwachten Wurzelordner in die Queue.

        Args:
            root (Path): Zu aktualisierender Wurzelordner.
        """
        root_key = self._path_key(root.resolve())
        with self._lock:
            self._pending_roots.add(root_key)
            self._last_event_at[root_key] = time.time()
            self._save_locked()
        logger.info(f"Zusammenfassung für Watch-Root vorgemerkt: {root}")

    def process_due(self, force: bool = False) -> None:
        """Verarbeitet fällige Queue-Einträge, sofern Ollama erreichbar ist.

        Args:
            force (bool): Wenn True, wird die Debounce-Zeit ignoriert.
        """
        if not self._pending_roots_snapshot():
            return

        if not self.is_ollama_available():
            logger.warning(
                f"Ollama ist unter {self._primary_base_url()} nicht erreichbar; "
                "Änderungen bleiben in der Watchdog-Queue."
            )
            return

        now = time.time()
        for root_key in self._pending_roots_snapshot():
            with self._lock:
                last_event_at = self._last_event_at.get(root_key, 0)
            if not force and now - last_event_at < self.debounce_seconds:
                continue

            root = Path(root_key)
            if not root.exists() or not root.is_dir():
                logger.warning(f"Watch-Root existiert nicht mehr und wird aus der Queue entfernt: {root}")
                self._mark_done(root_key)
                continue

            try:
                task = WatchdogTask(
                    task_type="summary",
                    path=str(root),
                    label="Rekursive Zusammenfassung aktualisieren",
                    enqueued_at=last_event_at,
                )
                if self.runtime_state:
                    self.runtime_state.begin_task(task)
                logger.info(f"Starte rekursive Aktualisierung der Zusammenfassungen: {root}")
                migrate_students_to_mail_semester([root], self.crawler.academic_parser)
                self.crawler._process_directory(root)
                try:
                    raw_owner = getattr(getattr(self.crawler.config, "user", None), "name", None)
                    owner_name = raw_owner.strip() if isinstance(raw_owner, str) and raw_owner.strip() else None
                    update_todos_overview_for_class(
                        root, self.crawler.summarizer, owner_name=owner_name
                    )
                except Exception as todo_exc:
                    logger.exception(
                        f"Fehler bei Aktualisierung der TODO-Übersicht für {root}: {todo_exc}"
                    )
                self._mark_done(root_key)
                logger.info(f"Rekursive Aktualisierung abgeschlossen: {root}")
            except Exception as exc:
                logger.exception(f"Fehler bei rekursiver Aktualisierung von {root}: {exc}")
            finally:
                if self.runtime_state:
                    self.runtime_state.finish_task(task)

    def pending_tasks_snapshot(self) -> list[WatchdogTask]:
        """Liefert alle vorgemerkten Zusammenfassungsaufgaben threadsicher.

        Returns:
            list[WatchdogTask]: Nach Pfad sortierte Aufgaben.
        """
        with self._lock:
            return [
                WatchdogTask(
                    "summary",
                    root_key,
                    "Rekursive Zusammenfassung aktualisieren",
                    self._last_event_at.get(root_key, 0.0),
                )
                for root_key in sorted(self._pending_roots)
            ]

    def is_ollama_available(self) -> bool:
        """Prüft die Erreichbarkeit der primären Ollama-base_url aus models.yaml.

        Returns:
            bool: True, wenn der Ollama-Server antwortet.
        """
        base_url = self._primary_base_url()
        tags_url = urljoin(str(base_url).rstrip("/") + "/", "api/tags")
        try:
            with urlopen(tags_url, timeout=self.crawler.config.llm.connection_timeout):
                return True
        except (OSError, ValueError):
            return False

    def _primary_base_url(self) -> str:
        """Liest die primäre Ollama-base_url direkt aus models.yaml.

        Returns:
            str: Primäre Ollama-base_url ohne Fallback-Umschaltung.
        """
        models_path = self.crawler.config.config_dir / "models.yaml"
        try:
            with open(models_path, "r", encoding="utf-8") as file_handle:
                models_data = yaml.safe_load(file_handle) or {}
            return str(models_data.get("llm", {}).get("base_url") or self.crawler.config.llm.base_url)
        except Exception as exc:
            logger.warning(f"models.yaml konnte für die Ollama-Prüfung nicht gelesen werden: {exc}")
            return str(self.crawler.config.llm.base_url)

    def _pending_roots_snapshot(self) -> List[str]:
        """Gibt einen threadsicheren Snapshot der offenen Queue zurück.

        Returns:
            List[str]: Liste offener Root-Pfade als Strings.
        """
        with self._lock:
            return sorted(self._pending_roots)

    def _mark_done(self, root_key: str) -> None:
        """Entfernt einen erfolgreich verarbeiteten Root aus der Queue.

        Args:
            root_key (str): Normalisierter Root-Pfad.
        """
        with self._lock:
            self._pending_roots.discard(root_key)
            self._last_event_at.pop(root_key, None)
            self._save_locked()

    def _find_root_for_path(self, changed_path: Path) -> Optional[Path]:
        """Findet den passenden Watch-Root für einen geänderten Pfad.

        Args:
            changed_path (Path): Geänderter Pfad.

        Returns:
            Optional[Path]: Passender Watch-Root oder None.
        """
        changed_key = self._path_key(changed_path)
        matching_roots = []
        for root in self.watch_roots:
            root_key = self._path_key(root)
            if changed_key == root_key or changed_key.startswith(root_key + os.sep):
                matching_roots.append(root)
        if not matching_roots:
            return None
        return max(matching_roots, key=lambda item: len(str(item)))

    def _path_key(self, path: Path) -> str:
        """Normalisiert einen Pfad für Vergleiche und Queue-Speicherung.

        Args:
            path (Path): Zu normalisierender Pfad.

        Returns:
            str: Normalisierter Pfadschlüssel.
        """
        absolute_path = Path(path).expanduser()
        try:
            absolute_path = absolute_path.resolve()
        except OSError:
            absolute_path = absolute_path.absolute()
        path_key = str(absolute_path)
        return path_key.lower() if os.name == "nt" else path_key

    def _load(self) -> None:
        """Lädt offene Queue-Einträge aus der JSON-Datei."""
        if not self.queue_path.exists():
            return
        try:
            data = json.loads(self.queue_path.read_text(encoding="utf-8"))
            queued_roots = data.get("pending_roots", []) if isinstance(data, dict) else []
            now = time.time()
            with self._lock:
                for root in queued_roots:
                    root_key = self._path_key(Path(root))
                    self._pending_roots.add(root_key)
                    self._last_event_at[root_key] = now
            logger.info(f"Watchdog-Queue geladen: {len(queued_roots)} Einträge.")
        except Exception as exc:
            logger.warning(f"Watchdog-Queue konnte nicht geladen werden: {exc}")

    def _save_locked(self) -> None:
        """Speichert die Queue; muss mit gehaltenem Lock aufgerufen werden."""
        self.queue_path.parent.mkdir(parents=True, exist_ok=True)
        data = {"pending_roots": sorted(self._pending_roots)}
        self.queue_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


class IndexingHandler(FileSystemEventHandler):
    """Watchdog-Handler, der Dateiänderungen in die rekursive Zusammenfassungsqueue stellt."""

    def __init__(
        self,
        crawler: Crawler,
        summary_queue: RecursiveSummaryQueue,
        okf_queue: Optional[OKFUpdateQueue] = None,
        memory_index_queue: Optional[MemoryIndexUpdateQueue] = None,
    ) -> None:
        """Initialisiert den Handler.

        Args:
            crawler (Crawler): Crawler mit Konfiguration und unterstützten Dateitypen.
            summary_queue (RecursiveSummaryQueue): Queue für rekursive Root-Aktualisierungen.
            okf_queue (Optional[OKFUpdateQueue]): Queue für OKF-Neuerzeugungen.
            memory_index_queue: Queue für persistente Memory-Chunks.

        Returns:
            None
        """
        self.crawler = crawler
        self.summary_queue = summary_queue
        self.okf_queue = okf_queue
        self.memory_index_queue = memory_index_queue

    def on_modified(self, event: FileSystemEvent) -> None:
        """Behandelt geänderte Dateien.

        Args:
            event (FileSystemEvent): Watchdog-Dateisystemereignis.
        """
        self._handle_event(event)

    def on_created(self, event: FileSystemEvent) -> None:
        """Behandelt neu angelegte Dateien.

        Args:
            event (FileSystemEvent): Watchdog-Dateisystemereignis.
        """
        self._handle_event(event)

    def on_deleted(self, event: FileSystemEvent) -> None:
        """Behandelt gelöschte Dateien.

        Args:
            event (FileSystemEvent): Watchdog-Dateisystemereignis.
        """
        self._handle_event(event, allow_missing=True)

    def on_moved(self, event: FileSystemEvent) -> None:
        """Behandelt verschobene Dateien.

        Args:
            event (FileSystemEvent): Watchdog-Dateisystemereignis.
        """
        self._handle_event(event, allow_missing=True)
        destination_path = getattr(event, "dest_path", None)
        if destination_path:
            self._handle_path(Path(destination_path), allow_missing=True)

    def _handle_event(self, event: FileSystemEvent, allow_missing: bool = False) -> None:
        """Prüft ein Watchdog-Event und stellt relevante Pfade in die Queue.

        Args:
            event (FileSystemEvent): Watchdog-Dateisystemereignis.
            allow_missing (bool): True für Lösch-/Move-Events, deren Quellpfad nicht mehr existiert.
        """
        if event.is_directory:
            directory_path = Path(event.src_path)
            self.summary_queue.enqueue_path(directory_path)
            if self.okf_queue:
                self.okf_queue.enqueue_path(directory_path)
            if self.memory_index_queue:
                self.memory_index_queue.enqueue_path(directory_path)
            return
        self._handle_path(Path(event.src_path), allow_missing=allow_missing)

    def _handle_path(self, path: Path, allow_missing: bool = False) -> None:
        """Prüft einen einzelnen Pfad und stellt ihn bei unterstütztem Typ in die Queue.

        Args:
            path (Path): Ereignispfad.
            allow_missing (bool): True, wenn der Pfad nicht mehr existieren muss.
        """
        if path.name.startswith(".") and path.name.endswith("_summary.md"):
            return
        if path.name.casefold() == TODOS_OVERVIEW_FILENAME.casefold():
            return
        if path.name.casefold() == TAGS_SUGGESTIONS_FILENAME.casefold():
            return
        if path.name in {".folder_summary_items_debug.txt", ".folder_summary_combined_debug.txt"}:
            return
        if path.suffix.lower() not in self.crawler.config.folders.supported_extensions:
            return
        if not allow_missing and not path.exists():
            return
        logger.info(f"Dateiänderung erkannt, rekursive Zusammenfassung wird vorgemerkt: {path}")
        self.summary_queue.enqueue_path(path)
        if self.memory_index_queue:
            self.memory_index_queue.enqueue_path(path)
        if self.okf_queue and path.suffix.lower() == ".pdf":
            self.okf_queue.enqueue_path(path)


class Watcher:
    """Überwacht classifier_paths-Ordner rekursiv und aktualisiert Zusammenfassungen."""

    def __init__(
        self,
        crawler: Crawler,
        watch_roots: Optional[List[Path]] = None,
        queue_path: Optional[Path] = None,
        debounce_seconds: float = 5.0,
        poll_interval_seconds: float = 10.0,
        runtime_state: Optional[WatchdogRuntimeState] = None,
    ) -> None:
        """Initialisiert den Watcher.

        Args:
            crawler (Crawler): Crawler mit bestehender rekursiver Zusammenfassungslogik.
            watch_roots (Optional[List[Path]]): Optional explizite Watch-Roots.
            queue_path (Optional[Path]): Optionaler Queue-Dateipfad.
            debounce_seconds (float): Wartezeit zum Bündeln schneller Änderungen.
            poll_interval_seconds (float): Intervall für Queue-Verarbeitungsversuche.
            runtime_state: Optionaler flüchtiger Status für eine GUI.
        """
        self.crawler = crawler
        self.watch_roots = watch_roots or ClassifierPathLoader(crawler.config).load()
        self.okf_bundles = MemoryOKFPathLoader(crawler.config).load()
        self.memory_indexes = MemoryIndexPathLoader(crawler.config).load()
        self.observer = Observer()
        self.runtime_state = runtime_state or WatchdogRuntimeState()
        self.queue = RecursiveSummaryQueue(
            crawler, self.watch_roots, queue_path, debounce_seconds, self.runtime_state
        )
        self.okf_queue = OKFUpdateQueue(
            crawler, self.okf_bundles, debounce_seconds, self.runtime_state
        )
        self.memory_index_queue = MemoryIndexUpdateQueue(
            MemoryIndexer(
                crawler.config,
                ParserFactory(crawler.config.data_dir / "cache" / "memory_watchdog"),
            ),
            self.memory_indexes,
            crawler.config.folders.supported_extensions,
            debounce_seconds,
            self.runtime_state,
        )
        self.poll_interval_seconds = poll_interval_seconds
        self._stop_event = Event()
        self._pending_todos_roots: list[Path] = []
        self._todos_lock = Lock()
        self._pending_tag_classes: list[tuple[str, Path]] = []
        self._tag_lock = Lock()
        self._tag_script_path = Path(__file__).resolve().parents[2] / "scripts" / "tag_emails.py"
        self._tag_store = EmailTagStore(default_email_tags_db_path())

    def start(self) -> None:
        """Startet die rekursive Überwachung und Queue-Verarbeitung."""
        handler = IndexingHandler(
            self.crawler,
            self.queue,
            self.okf_queue,
            self.memory_index_queue,
        )
        initial_semester_moves = migrate_students_to_mail_semester(
            self.watch_roots,
            self.crawler.academic_parser,
        )
        initial_okf_builds = self._enqueue_initial_okf_builds()
        initial_memory_files = self._enqueue_initial_memory_indexing()
        initial_empty_class_summaries = self._enqueue_initial_empty_class_summaries()
        initial_todos_count = self._enqueue_initial_todos_overviews()
        initial_tags_count = self._enqueue_initial_tag_suggestions()
        scheduled_roots = 0
        all_roots = set(self.watch_roots) | set(self.okf_bundles)
        existing_okf_count = sum(1 for path in set(self.okf_bundles.values()) if (path / "index.md").exists())
        print(
            f"Watchdog startet: {len(all_roots)} Ordner, "
            f"{initial_semester_moves} Personenordner nach Mailsemester verschoben, "
            f"{len(self.okf_bundles)} Memory-Ordner, {existing_okf_count} vorhandene OKF-Bundles, "
            f"{initial_memory_files} Memory-Ordner, {initial_okf_builds} OKF-Erzeugungen, "
            f"{initial_empty_class_summaries} leere Klassen-Summaries, "
            f"{initial_todos_count} TODO-Übersichten und {initial_tags_count} E-Mail-Tagging-Läufe "
            "initial vorgemerkt."
        )
        for folder in sorted(all_roots, key=lambda item: str(item).lower()):
            path = Path(folder)
            if path.exists() and path.is_dir():
                self.observer.schedule(handler, str(path), recursive=True)
                scheduled_roots += 1
                logger.info(f"Überwache rekursiv: {path}")
            else:
                logger.warning(f"Watch-Root existiert nicht oder ist kein Ordner: {path}")

        if scheduled_roots == 0:
            logger.warning("Keine gültigen classifier_paths-Ordner zum Überwachen gefunden.")

        self.observer.start()
        logger.info("Watchdog für rekursive Zusammenfassungen gestartet.")
        next_queue_check = 0.0
        try:
            with ThreadPoolExecutor(max_workers=2, thread_name_prefix="watchdog-worker") as executor:
                while not self._stop_event.is_set():
                    now = time.time()
                    if now >= next_queue_check:
                        self._process_due_updates(executor)
                        next_queue_check = now + self.poll_interval_seconds
                    time.sleep(1)
        except KeyboardInterrupt:
            logger.info("Watchdog wird beendet.")
        finally:
            self.observer.stop()
            self.observer.join()

    def stop(self) -> None:
        """Fordert das threadsichere Beenden des Watchdogs an.

        Returns:
            None
        """
        self._stop_event.set()

    def _process_due_updates(self, executor: Executor) -> None:
        """Verarbeitet Zusammenfassungen und Memory-Index parallel.

        Die OKF-Neuerzeugung läuft anschließend separat, damit nicht gleichzeitig
        zwei Operationen auf demselben Memory-Dokumentbestand arbeiten.

        Args:
            executor: Executor mit mindestens zwei parallelen Workern.

        Returns:
            None
        """
        parallel_updates: list[tuple[str, Future[Any]]] = [
            ("rekursive Zusammenfassungen", executor.submit(self._process_summary_and_todos)),
            ("persistente Memory-Indexierung", executor.submit(self.memory_index_queue.process_due)),
        ]
        for update_name, future in parallel_updates:
            try:
                future.result()
            except Exception as exc:
                logger.exception(f"Unerwarteter Fehler bei {update_name}: {exc}")
        self.okf_queue.process_due()

    def _process_summary_and_todos(self) -> None:
        """Verarbeitet fällige Zusammenfassungen und danach offene TODO-Übersichten.

        Beide Schritte nutzen das lokale Ollama-Modell und laufen daher sequenziell
        im selben Worker, parallel zur Memory-Indexierung.

        Returns:
            None
        """
        migrate_students_to_mail_semester(
            self.watch_roots,
            self.crawler.academic_parser,
        )
        self.queue.process_due()
        self._process_pending_todos_overviews()
        self._apply_newer_tag_approvals()
        self._process_pending_tag_suggestions()

    def _enqueue_initial_empty_class_summaries(self) -> int:
        """Merkt leere E-Mail-Klassenordner ohne parallele Summary-Datei initial vor.

        Da leere Ordner keine Dateisystem-Events auslösen, stellt diese Prüfung beim
        Start des Watchdogs sicher, dass der Crawler den Train-/Testdaten-Fallback
        für diese Klassen auslöst.

        Returns:
            int: Anzahl der vorgemerkten leeren E-Mail-Klassenordner.
        """
        enqueued_count = 0
        for root in self.watch_roots:
            root_path = Path(root)
            if not root_path.is_dir():
                continue
            if self.crawler._find_existing_summary_file(root_path, None):
                continue
            if not self._is_email_class_dir_empty(root_path):
                continue
            self.queue.enqueue_root(root_path)
            enqueued_count += 1
            logger.info(
                "Leerer E-Mail-Klassenordner ohne Summary-Datei für Train-/Test-Fallback vorgemerkt: %s",
                root_path,
            )
        return enqueued_count

    @staticmethod
    def _is_email_class_dir_empty(dir_path: Path) -> bool:
        """Prüft, ob ein E-Mail-Klassenordner keine relevanten Dateien oder Unterordner enthält.

        Args:
            dir_path (Path): Zu prüfender Ordner.

        Returns:
            bool: ``True``, wenn der Ordner keine Einträge außer ggf. Metadatendateien enthält.
        """
        ignored_names = {
            TODOS_OVERVIEW_FILENAME.casefold(),
            TAGS_SUGGESTIONS_FILENAME.casefold(),
        }
        try:
            for entry in dir_path.iterdir():
                entry_name_lower = entry.name.casefold()
                if entry_name_lower in ignored_names:
                    continue
                if entry.is_file() and entry.name.startswith(".") and entry_name_lower.endswith("_summary.md"):
                    continue
                return False
        except OSError as exc:
            logger.warning("Konnte E-Mail-Klassenordner %s nicht prüfen: %s", dir_path, exc)
            return False
        return True

    def _enqueue_initial_todos_overviews(self) -> int:
        """Merkt alle definierten E-Mailklassen-Ordner für eine initiale TODO-Übersicht vor.

        Returns:
            int: Anzahl der vorgemerkten E-Mailklassen-Ordner.
        """
        with self._todos_lock:
            self._pending_todos_roots = list(self.watch_roots)
            return len(self._pending_todos_roots)

    def _process_pending_todos_overviews(self) -> None:
        """Erstellt ``.todos_overview.md`` für alle vorgemerkten E-Mailklassen-Ordner.

        Bleibt Ollama nicht erreichbar, verbleiben die Ordner für den nächsten Poll
        in der Liste.

        Returns:
            None
        """
        with self._todos_lock:
            pending_roots = list(self._pending_todos_roots)
        if not pending_roots:
            return
        if not self.queue.is_ollama_available():
            logger.warning(
                "Ollama ist nicht erreichbar; TODO-Übersichten bleiben vorgemerkt."
            )
            return

        remaining_roots: list[Path] = []
        for root in pending_roots:
            task = WatchdogTask(
                task_type="todos",
                path=str(root),
                label="TODO-Übersicht aktualisieren",
                enqueued_at=time.time(),
            )
            try:
                self.runtime_state.begin_task(task)
                raw_owner = getattr(getattr(self.crawler.config, "user", None), "name", None)
                owner_name = raw_owner.strip() if isinstance(raw_owner, str) and raw_owner.strip() else None
                update_todos_overview_for_class(
                    root, self.crawler.summarizer, owner_name=owner_name
                )
            except Exception as exc:
                logger.exception(f"Fehler bei TODO-Übersicht für {root}: {exc}")
                remaining_roots.append(root)
            finally:
                self.runtime_state.finish_task(task)
        with self._todos_lock:
            self._pending_todos_roots = remaining_roots

    def _enqueue_initial_tag_suggestions(self) -> int:
        """Merkt alle konfigurierten E-Mailklassen für das Tag-Vorschlags-Skript vor.

        Returns:
            int: Anzahl der vorgemerkten E-Mailklassen.
        """
        watch_root_keys = {str(Path(root).resolve()).casefold() for root in self.watch_roots}
        class_paths = load_class_paths(self.crawler.config.config_dir / "classifier_paths.yaml")
        pending: list[tuple[str, Path]] = []
        for class_name, class_dir in class_paths.items():
            if not class_dir.is_dir():
                continue
            if str(class_dir.resolve()).casefold() in watch_root_keys:
                pending.append((class_name, class_dir))
        with self._tag_lock:
            self._pending_tag_classes = pending
            return len(self._pending_tag_classes)

    def _process_pending_tag_suggestions(self) -> None:
        """Ruft ``scripts/tag_emails.py`` für alle vorgemerkten E-Mailklassen auf.

        Bleibt Ollama nicht erreichbar oder fehlt das Skript, verbleiben die
        Klassen für den nächsten Poll in der Liste.

        Returns:
            None
        """
        with self._tag_lock:
            pending_classes = list(self._pending_tag_classes)
        if not pending_classes:
            return
        if not self._tag_script_path.exists():
            logger.warning("E-Mail-Tagger-Skript nicht gefunden: %s", self._tag_script_path)
            return
        if not self.queue.is_ollama_available():
            logger.warning(
                "Ollama ist nicht erreichbar; E-Mail-Tagging bleibt vorgemerkt."
            )
            return

        remaining_classes: list[tuple[str, Path]] = []
        for class_name, class_dir in pending_classes:
            task = WatchdogTask(
                task_type="email_tags",
                path=str(class_dir),
                label=f"Tag-Vorschläge erstellen ({class_name})",
                enqueued_at=time.time(),
            )
            try:
                self.runtime_state.begin_task(task)
                subprocess.run(
                    [
                        sys.executable,
                        str(self._tag_script_path),
                        "--class",
                        class_name,
                        "--skip-clusters",
                    ],
                    check=True,
                )
            except (subprocess.CalledProcessError, OSError) as exc:
                logger.exception(
                    "Fehler beim Ausführen von %s für Klasse '%s': %s",
                    self._tag_script_path,
                    class_name,
                    exc,
                )
                remaining_classes.append((class_name, class_dir))
            finally:
                self.runtime_state.finish_task(task)
        with self._tag_lock:
            self._pending_tag_classes = remaining_classes
        if not remaining_classes:
            try:
                subprocess.run(
                    [sys.executable, str(self._tag_script_path), "--clusters-only"],
                    check=True,
                )
            except (subprocess.CalledProcessError, OSError) as exc:
                logger.exception("Cluster-Tag-Vorschläge konnten nicht aktualisiert werden: %s", exc)

    def _apply_newer_tag_approvals(self) -> None:
        """Übernimmt manuell freigegebene Tags aus Cluster-Vorschlagsdateien.

        Eine Datei wird nur angewendet, wenn ihr Änderungszeitpunkt neuer als
        der letzte Vorschlags- oder Anwendungslauf des Clusters in SQLite ist.
        Damit verarbeitet der Watchdog Nutzeränderungen genau einmal und
        überschreibt keine unveränderten finalen Tags erneut.

        Returns:
            None.
        """
        clusters_path = self.crawler.config.data_dir / "cache" / "email_class_clusters.json"
        if not clusters_path.is_file():
            return
        cluster_payload = json.loads(clusters_path.read_text(encoding="utf-8"))
        for cluster in cluster_payload.get("clusters", []):
            cluster_name = str(cluster.get("name", "Divers"))
            cluster_classes = [str(item) for item in cluster.get("classes", [])]
            suggestions_path = cluster_tags_suggestions_path(cluster_name, clusters_path.parent)
            if not suggestions_path.is_file():
                continue
            suggestion_run = self._tag_store.get_cluster_suggestion_run(cluster_name)
            last_database_update = float(
                suggestion_run.get("updated_at", 0.0) if suggestion_run else 0.0
            )
            try:
                suggestions_modified_at = suggestions_path.stat().st_mtime
            except OSError as exc:
                logger.warning(
                    "Änderungszeit von %s konnte nicht gelesen werden: %s",
                    suggestions_path,
                    exc,
                )
                continue
            if suggestions_modified_at <= last_database_update:
                continue
            task = WatchdogTask(
                task_type="email_tags_apply",
                path=str(suggestions_path),
                label=f"Freigegebene Cluster-Tags übernehmen ({cluster_name})",
                enqueued_at=time.time(),
            )
            try:
                self.runtime_state.begin_task(task)
                result = apply_approved_tags_for_cluster(
                    cluster_name,
                    cluster_classes,
                    suggestions_path,
                    self._tag_store,
                )
                logger.info(
                    "Watchdog-Übernahme der Cluster-Tags für '%s': %s",
                    cluster_name,
                    result.get("status"),
                )
            except (OSError, ValueError, sqlite3.Error) as exc:
                logger.exception(
                    "Freigegebene Tags aus %s konnten nicht übernommen werden: %s",
                    suggestions_path,
                    exc,
                )
            finally:
                self.runtime_state.finish_task(task)

    def status_snapshot(self) -> dict[str, Any]:
        """Liefert den vollständigen flüchtigen Zustand für die GUI.

        Returns:
            dict[str, Any]: Laufzeitstatus einschließlich aller offenen Aufgaben.
        """
        snapshot = self.runtime_state.snapshot()
        pending_tasks = (
            self.queue.pending_tasks_snapshot()
            + self.memory_index_queue.pending_tasks_snapshot()
            + self.okf_queue.pending_tasks_snapshot()
        )
        snapshot["pending_tasks"] = [
            {
                "task_type": task.task_type,
                "path": task.path,
                "label": task.label,
                "enqueued_at": task.enqueued_at,
                "enqueued_at_text": datetime.fromtimestamp(task.enqueued_at).strftime("%d.%m.%Y %H:%M:%S"),
            }
            for task in sorted(pending_tasks, key=lambda item: (item.enqueued_at, item.path))
        ]
        return snapshot

    def _enqueue_initial_memory_indexing(self) -> int:
        """Stellt vorhandene Memory-Dateien beim Start zur Synchronisierung ein.

        Returns:
            int: Anzahl der initial vorgemerkten Quelldateien.
        """
        scheduled_count = 0
        for memory_path in self.memory_indexes:
            self.memory_index_queue.enqueue_path(memory_path)
            scheduled_count += 1
        return scheduled_count

    def _enqueue_initial_okf_builds(self) -> int:
        """Stellt fehlende OKF-Bundles vorhandener PDF-Sammlungen in die Queue.

        Beim ersten Start gibt es für bereits vorhandene Dateien kein
        ``on_created``-Ereignis. Daher wird für jeden konfigurierten Memory-
        Ordner mit mindestens einer PDF eine Neuerzeugung vorgemerkt, sofern
        ``okf/index.md`` noch fehlt.

        Returns:
            int: Anzahl der für die initiale Erzeugung vorgemerkten Bundles.
        """
        scheduled_count = 0
        for memory_path, okf_path in self.okf_bundles.items():
            if not memory_path.exists() or not memory_path.is_dir():
                continue
            if (okf_path / "index.md").exists():
                continue
            try:
                pdf_paths = [
                    file_path
                    for file_path in memory_path.rglob("*")
                    if file_path.is_file() and file_path.suffix.lower() == ".pdf"
                ]
            except OSError as exc:
                logger.warning(
                    f"PDF-Prüfung für initiale OKF-Erzeugung fehlgeschlagen: "
                    f"{memory_path}: {exc}"
                )
                continue
            if not pdf_paths:
                continue

            self.okf_queue.enqueue_path(pdf_paths[0])
            scheduled_count += 1
            logger.info(
                f"Initiale OKF-Erzeugung vorgemerkt: {memory_path} -> {okf_path}"
            )
        return scheduled_count


def enforce_primary_ollama_config(config: Any) -> Any:
    """Setzt die LLM-Konfiguration auf die primäre models.yaml-base_url zurück.

    Args:
        config (Any): Geladene Anwendungskonfiguration.

    Returns:
        Any: Dieselbe Konfiguration mit primärer LLM-base_url und primärem Modell.
    """
    models_path = config.config_dir / "models.yaml"
    try:
        with open(models_path, "r", encoding="utf-8") as file_handle:
            models_data = yaml.safe_load(file_handle) or {}
        llm_data = models_data.get("llm", {})
        if llm_data.get("base_url"):
            config.llm.base_url = llm_data["base_url"]
        if llm_data.get("model"):
            config.llm.model = llm_data["model"]
    except Exception as exc:
        logger.warning(f"Primäre Ollama-Konfiguration konnte nicht erzwungen werden: {exc}")
    return config


def install_windows_startup_task(
    task_name: str,
    project_dir: Path,
    debug: bool = False,
    gui: bool = True,
) -> Path:
    """Installiert den Watchdog für den Windows-Autostart.

    Args:
        task_name (str): Name der geplanten Windows-Aufgabe bzw. des Startup-Eintrags.
        project_dir (Path): Projektverzeichnis, in dem der Watchdog gestartet wird.
        debug (bool): Wenn True, startet der Watchdog mit Debug-Logging.
        gui (bool): Wenn True, startet der Watchdog mit NiceGUI-Oberfläche.

    Returns:
        Path: Pfad zum tatsächlich installierten Autostart-Eintrag.
    """
    if os.name != "nt":
        raise RuntimeError("Windows-Autostart kann nur unter Windows installiert werden.")

    startup_script = _write_watchdog_startup_script(project_dir, debug, gui)
    task_command = f'cmd /c "{startup_script}"'
    try:
        subprocess.run(
            [
                "schtasks",
                "/Create",
                "/TN",
                task_name,
                "/TR",
                task_command,
                "/SC",
                "ONLOGON",
                "/F",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        logger.info(f"Windows-Autostart-Aufgabe installiert: {task_name}")
        return startup_script
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        logger.warning(
            f"Geplante Aufgabe konnte nicht installiert werden ({exc}). "
            "Nutze den benutzerbezogenen Windows-Startup-Ordner als Fallback."
        )
        return _install_startup_folder_entry(task_name, startup_script)


def _write_watchdog_startup_script(
    project_dir: Path,
    debug: bool = False,
    gui: bool = True,
) -> Path:
    """Schreibt das eigentliche Startskript für den Watchdog.

    Args:
        project_dir (Path): Projektverzeichnis, in dem der Watchdog gestartet wird.
        debug (bool): Wenn True, startet der Watchdog mit Debug-Logging.
        gui (bool): Wenn True, startet der Watchdog mit NiceGUI-Oberfläche.

    Returns:
        Path: Pfad zum erzeugten Startskript.
    """
    cfg = crawler_config_from_project(project_dir)
    startup_script = cfg.data_dir / "cache" / "start_mcp_university_watchdog.cmd"
    cfg.log_path.mkdir(parents=True, exist_ok=True)
    startup_script.parent.mkdir(parents=True, exist_ok=True)

    debug_flag = " --debug" if debug else ""
    gui_flag = " --gui" if gui else ""
    startup_script.write_text(
        "@echo off\n"
        "chcp 65001 > nul\n"
        "set PYTHONUTF8=1\n"
        "title MCP University Watchdog\n"
        f"cd /d \"{project_dir}\"\n"
        "echo MCP-University-Watchdog wird gestartet ...\n"
        "echo Laufende Meldungen stehen auch in data\\logs\\mcp-university.log.\n"
        f"\"{sys.executable}\" -u -m mcp_university.cli.main watch{debug_flag}{gui_flag}\n"
        "set WATCHDOG_EXIT_CODE=%ERRORLEVEL%\n"
        "echo.\n"
        "echo Watchdog beendet. Fehlercode: %WATCHDOG_EXIT_CODE%\n"
        "pause\n"
        "exit /b %WATCHDOG_EXIT_CODE%\n",
        encoding="utf-8",
    )
    return startup_script


def _install_startup_folder_entry(task_name: str, startup_script: Path) -> Path:
    """Installiert einen Autostart-Eintrag im Benutzer-Startup-Ordner.

    Args:
        task_name (str): Anzeigename des Autostart-Eintrags.
        startup_script (Path): Startskript, das beim Login ausgeführt werden soll.

    Returns:
        Path: Pfad zur erzeugten CMD-Datei im Startup-Ordner.
    """
    appdata_path = os.environ.get("APPDATA")
    if not appdata_path:
        raise RuntimeError("APPDATA ist nicht gesetzt; Benutzer-Startup-Ordner kann nicht ermittelt werden.")

    safe_task_name = "".join(char if char not in r'<>:"/\\|?*' else "_" for char in task_name).strip()
    startup_folder = Path(appdata_path) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    startup_folder.mkdir(parents=True, exist_ok=True)
    startup_entry = startup_folder / f"{safe_task_name}.cmd"
    startup_entry.write_text(
        "@echo off\n"
        f"call \"{startup_script}\"\n",
        encoding="utf-8",
    )
    logger.info(f"Windows-Startup-Ordner-Eintrag installiert: {startup_entry}")
    return startup_entry


def crawler_config_from_project(project_dir: Path) -> Any:
    """Lädt die Projektkonfiguration für Autostart-Hilfsfunktionen.

    Args:
        project_dir (Path): Projektverzeichnis.

    Returns:
        Any: Geladene Konfiguration.
    """
    from ..config import Config

    return Config(project_dir / "config")
