"""Modernes NiceGUI-basiertes Interface für E-Mail-Klassen, Suche & Wochen-Termine.

Bietet schnelle Tabellen (Quasar/AG-Grid), echte Split-Pane-Ansichten,
sofortige Anzeige vorhandener Steckbriefe mit nicht-blockierenden
Hintergrund-Tasks zur Aktualisierung sowie optionalen nativen Windows-Desktop-Modus.
"""

import os
import html
import json
import platform
import subprocess
import sys
import logging
import threading
import argparse
import re
import urllib.parse
import yaml
import asyncio
from pathlib import Path
from typing import Dict, Any, Optional, List, Tuple
from datetime import datetime, timedelta
from logging.handlers import RotatingFileHandler

from fastapi.responses import HTMLResponse
from nicegui import app as nicegui_app, ui, run

from mcp_university.config import get_config
from mcp_university.utils.email_archive_markdown_search import EmailArchiveOllamaResearch
from mcp_university.utils.email_search import EmailSearchEngine
from mcp_university.utils.semantic_email_search import SemanticEmailSearchEngine
from mcp_university.gui.appointment_participant_suggestions import (
    AppointmentSuggestionStore,
    add_outlook_appointment_participant,
    find_participant_suggestions,
)
from academic_parser.mail_parser import MailParser
from mcp_university.summarizer.profiler import PersonProfiler

# Robuste Importe für Sortier- und Ordnerlogik
try:
    from email_classifier.scripts.sort_emails import extract_lastname, find_student_folder
except ImportError:
    def extract_lastname(text: str) -> str:
        """Fallback zur Extraktion des Nachnamens aus Namen oder E-Mail-Adresse.

        Args:
            text (str): Namens- oder Adress-String.

        Returns:
            str: Extrahierter Nachname oder 'Unknown'.
        """
        if not text:
            return "Unknown"
        match = re.search(r"[\w\.-]+@[\w\.-]+", text)
        if match:
            local = match.group(0).split("@")[0]
            if "." in local:
                return local.split(".")[-1].capitalize()
        words = text.split()
        return words[-1].capitalize() if words else "Unknown"

    def find_student_folder(base_directory: Path, lastname: str) -> Optional[Path]:
        """Fallback zum Auffinden des Studentenordners.

        Args:
            base_directory (Path): Basisordner der Klasse.
            lastname (str): Nachname des Studenten.

        Returns:
            Optional[Path]: Pfad zum Ordner oder None.
        """
        if not base_directory or not base_directory.exists() or not lastname or lastname == "Unknown":
            return None
        lastname_lower = lastname.lower()
        for folder in base_directory.rglob("*"):
            if folder.is_dir() and lastname_lower in folder.name.lower():
                return folder
        return None

# Logging konfigurieren
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("email_class_gui_nicegui")
GUI_LOG_FILENAME = "email-class-gui.log"
RECENT_CLASS_EMAIL_LIMIT = 50

THESIS_ROOT_FOLDER_NAME = "BachelorMasterThesen"
SUPPORTED_DOCUMENT_SUFFIXES = {".pdf", ".docx"}
GRADING_MARKS = ["1.0", "1.3", "1.7", "2.0", "2.3", "2.7", "3.0", "3.3", "3.7", "4.0", "5.0"]
GRADING_TASKS = ["colloquium", "project", "review"]
GRADING_TEMPLATE_BY_TASK = {
    "colloquium": "config_colloquium_campus.json",
    "project": "config_project_template.json",
    "review": "config_review_template.json",
}
THESIS_TEMPLATE_BY_CLASS = {
    "BachelorThesis": "config_colloquium_campus.json",
    "BA_Kolloquium": "config_colloquium_campus.json",
    "MasterThesis": "config_colloquium_campus.json",
    "Promotionen": "config_colloquium_campus.json",
    "WASP": "config_wasp1_template.json",
    "GuidedProject": "config_project_template.json",
    "InformatikProjekt": "config_project_template.json",
    "PraxisProjekt": "config_project_template.json",
    "Praxissemester": "config_project_template.json",
}


def configure_gui_logging(log_directory: Optional[Path] = None) -> Path:
    """Konfiguriert Konsolen- und rotierendes Datei-Logging für die gesamte GUI.

    Args:
        log_directory (Optional[Path]): Optionales Zielverzeichnis für Tests oder Sonderstarts.

    Returns:
        Path: Pfad der aktiven GUI-Logdatei.
    """
    target_directory = log_directory or get_config().log_path
    target_directory.mkdir(parents=True, exist_ok=True)
    log_path = target_directory / GUI_LOG_FILENAME
    root_logger = logging.getLogger()
    resolved_log_path = log_path.resolve()
    has_file_handler = any(
        isinstance(handler, RotatingFileHandler)
        and Path(handler.baseFilename).resolve() == resolved_log_path
        for handler in root_logger.handlers
    )
    if not has_file_handler:
        file_handler = RotatingFileHandler(
            log_path,
            maxBytes=5 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(logging.Formatter(
            "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
        ))
        root_logger.addHandler(file_handler)
    root_logger.setLevel(logging.DEBUG)
    logger.info("GUI-Datei-Logging aktiv: %s", log_path)
    return log_path


def install_gui_exception_logging() -> None:
    """Installiert globale Protokollierung unbehandelter GUI- und Thread-Fehler."""
    original_sys_excepthook = sys.excepthook
    original_threading_excepthook = threading.excepthook

    def log_uncaught_exception(
        exception_type: type[BaseException],
        exception: BaseException,
        traceback: Any,
    ) -> None:
        """Protokolliert eine unbehandelte Ausnahme des Hauptthreads.

        Args:
            exception_type (type[BaseException]): Typ der Ausnahme.
            exception (BaseException): Ausnahmeninstanz.
            traceback (Any): Zugehöriges Traceback.

        Returns:
            None: Die Ausnahme wird protokolliert und weitergereicht.
        """
        logger.critical(
            "Unbehandelte GUI-Ausnahme",
            exc_info=(exception_type, exception, traceback),
        )
        original_sys_excepthook(exception_type, exception, traceback)

    def log_thread_exception(args: threading.ExceptHookArgs) -> None:
        """Protokolliert eine unbehandelte Ausnahme eines Hintergrundthreads.

        Args:
            args (threading.ExceptHookArgs): Ausnahmeinformationen des Threads.

        Returns:
            None: Die Ausnahme wird protokolliert und weitergereicht.
        """
        logger.critical(
            "Unbehandelte Ausnahme im Thread %s",
            args.thread.name if args.thread else "unbekannt",
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )
        original_threading_excepthook(args)

    def log_nicegui_exception(exception: Exception) -> None:
        """Protokolliert eine von NiceGUI abgefangene Callback-Ausnahme.

        Args:
            exception (Exception): Von NiceGUI gemeldete Ausnahme.

        Returns:
            None: Die Ausnahme wird mit Traceback protokolliert.
        """
        logger.error(
            "Unbehandelte NiceGUI-Callback-Ausnahme: %s",
            exception,
            exc_info=(type(exception), exception, exception.__traceback__),
        )

    sys.excepthook = log_uncaught_exception
    threading.excepthook = log_thread_exception
    nicegui_app.on_exception(log_nicegui_exception)


class GUITools:
    """Lazy-loading Container für Backend-Services."""
    _engine: Optional[EmailSearchEngine] = None
    _semantic_engine: Optional[SemanticEmailSearchEngine] = None
    _parser: Optional[MailParser] = None
    _profiler: Optional[PersonProfiler] = None
    _summarizer: Optional[Any] = None
    _classifier: Optional[Any] = None

    @classmethod
    def engine(cls) -> EmailSearchEngine:
        """Gibt eine Instanz der SearchEngine zurück.

        Returns:
            EmailSearchEngine: Die Such-Engine.
        """
        if cls._engine is None:
            logger.info("Initialisiere EmailSearchEngine...")
            cls._engine = EmailSearchEngine()
        return cls._engine

    @classmethod
    def semantic_engine(cls) -> SemanticEmailSearchEngine:
        """Gibt eine Instanz der semantischen Such-Engine zurück (Lazy Loading).

        Returns:
            SemanticEmailSearchEngine: Die semantische Such-Engine.
        """
        if cls._semantic_engine is None:
            logger.info("Initialisiere SemanticEmailSearchEngine …")
            cls._semantic_engine = SemanticEmailSearchEngine()
        return cls._semantic_engine

    @classmethod
    def parser(cls) -> MailParser:
        """Gibt eine Instanz des MailParsers zurück.

        Returns:
            MailParser: Der Mail-Parser.
        """
        if cls._parser is None:
            cls._parser = MailParser()
        return cls._parser

    @classmethod
    def profiler(cls) -> PersonProfiler:
        """Gibt eine Instanz des PersonProfilers zurück.

        Returns:
            PersonProfiler: Der Person-Profiler.
        """
        if cls._profiler is None:
            cls._profiler = PersonProfiler()
        return cls._profiler

    @classmethod
    def summarizer(cls) -> Optional[Any]:
        """Gibt eine Instanz des Summarizers zurück.

        Returns:
            Optional[Any]: Der Summarizer oder None bei Fehler.
        """
        if cls._summarizer is None:
            try:
                from mcp_university.summarizer.engine import Summarizer
                cls._summarizer = Summarizer()
            except Exception as exc:
                logger.warning(f"Summarizer konnte nicht geladen werden: {exc}")
        return cls._summarizer

    @classmethod
    def classifier(cls) -> Optional[Any]:
        """Gibt eine Instanz des EmailClassifiers zurück.

        Returns:
            Optional[Any]: Der Klassifikator oder None.
        """
        if cls._classifier is None:
            try:
                from email_classifier.engine import EmailClassifier, resolve_model_path
                config = get_config()
                model_path = None
                for method in ["transformer", "xgboost", "randomforest"]:
                    for mode in ["tfidf", "combined", "embedding"]:
                        try_path = resolve_model_path(config.data_dir / "email_classifier.pkl", method, mode)
                        if try_path.exists():
                            model_path = try_path
                            break
                    if model_path:
                        break
                if model_path and model_path.exists():
                    clf = EmailClassifier(method="transformer", mode="tfidf")
                    clf.load(model_path)
                    cls._classifier = clf
            except Exception as exc:
                logger.debug(f"Klassifikator-Laden übersprungen: {exc}")
        return cls._classifier


def get_selectable_email_classes() -> List[str]:
    """Liefert ausschließlich aktuell verwendbare Klassifikator-Klassen.

    Ein geladenes Modell ist die maßgebliche Quelle, damit aus Suchindex oder
    Archivkonfiguration stammende historische Klassen nicht im Dropdown
    erscheinen. Ist kein Modell verfügbar, werden die aktuell konfigurierten
    Klassenpfade als Fallback verwendet.

    Returns:
        List[str]: Alphabetisch sortierte aktuelle Klassenlabels.
    """
    classifier = GUITools.classifier()
    label_encoder = getattr(classifier, "label_encoder", None)
    model_classes = getattr(label_encoder, "classes_", None)
    if model_classes is not None and len(model_classes) > 0:
        return sorted({str(class_name) for class_name in model_classes})

    configured_classes = GUITools.engine()._get_cached_class_paths()
    return sorted(configured_classes)


def safe_notify(message: str, type: str = 'info', position: str = 'bottom-right') -> None:
    """Zeigt eine Benachrichtigung an, falls ein aktiver NiceGUI-Client-Kontext vorhanden ist.

    Args:
        message (str): Die anzuzeigende Nachricht.
        type (str): Der Benachrichtigungstyp ('info', 'warning', 'positive', 'negative').
        position (str): Die Position auf dem Bildschirm.
    """
    log_method = {
        "negative": logger.error,
        "warning": logger.warning,
    }.get(type, logger.info)
    log_method("GUI-Meldung [%s]: %s", type, message)
    try:
        ui.notify(message, type=type, position=position)
    except Exception:
        logger.debug("ui.notify fehlgeschlagen (kein UI-Kontext?).", exc_info=True)


def request_shutdown() -> None:
    """Beendet den NiceGUI-Server kontrolliert aus der Benutzeroberfläche heraus."""
    logger.info("Beenden der NiceGUI-Oberfläche wurde angefordert.")
    safe_notify("Die Anwendung wird beendet …", type='info')
    nicegui_app.shutdown()


def open_in_outlook(filepath: str) -> str:
    """Öffnet die angegebene E-Mail in Outlook bzw. der Standardanwendung.

    Args:
        filepath (str): Absoluter Pfad zur E-Mail-Datei.

    Returns:
        str: Statusmeldung über das Ergebnis.
    """
    if not filepath or not Path(filepath).exists():
        msg = f"Datei nicht gefunden: {filepath}"
        logger.warning(msg)
        return msg

    target_path = str(Path(filepath).absolute())
    logger.info(f"Öffne Datei in Outlook: {target_path}")
    try:
        if platform.system() == "Windows":
            os.startfile(target_path)
        elif platform.system() == "Darwin":
            subprocess.run(["open", target_path], check=False)
        else:
            subprocess.run(["xdg-open", target_path], check=False)
        return f"In Outlook geöffnet: {Path(target_path).name}"
    except Exception as exc:
        err = f"Fehler beim Öffnen: {exc}"
        logger.error(err)
        return err


def open_in_explorer(filepath: str) -> str:
    """Öffnet den Ordner der Datei bzw. das Verzeichnis im Explorer.

    Args:
        filepath (str): Absoluter Pfad zur Datei oder zum Ordner.

    Returns:
        str: Statusmeldung über das Ergebnis.
    """
    if not filepath or not Path(filepath).exists():
        msg = f"Pfad nicht gefunden: {filepath}"
        logger.warning(msg)
        return msg

    target = Path(filepath).absolute()
    folder = str(target if target.is_dir() else target.parent)
    logger.info(f"Öffne Ordner im Explorer: {folder}")
    try:
        if platform.system() == "Windows":
            subprocess.run(["explorer", folder], check=False)
        elif platform.system() == "Darwin":
            subprocess.run(["open", folder], check=False)
        else:
            subprocess.run(["xdg-open", folder], check=False)
        return f"Ordner geöffnet: {folder}"
    except Exception as exc:
        err = f"Fehler beim Öffnen des Ordners: {exc}"
        logger.error(err)
        return err


def open_file(filepath: str) -> str:
    """Öffnet eine Datei mit der Standardanwendung des Betriebssystems.

    Args:
        filepath (str): Der Pfad zur Datei.

    Returns:
        str: Eine Statusmeldung über das Ergebnis.
    """
    if not filepath or not Path(filepath).exists():
        msg = f"Datei nicht gefunden: {filepath}"
        logger.warning(msg)
        return msg

    target_path = str(Path(filepath).absolute())
    logger.info(f"Öffne Datei: {target_path}")
    try:
        if platform.system() == "Windows":
            os.startfile(target_path)
        elif platform.system() == "Darwin":
            subprocess.run(["open", target_path], check=False)
        else:
            subprocess.run(["xdg-open", target_path], check=False)
        return f"Geöffnet: {Path(target_path).name}"
    except Exception as exc:
        err = f"Fehler beim Öffnen: {exc}"
        logger.error(err)
        return err


OPEN_FOLDER_LINK_RE = re.compile(r'\[([^\n]+?)\]\((/open-folder\?[^)\s]+)\)')


def _escape_markdown_link_label(label: str) -> str:
    """Maskiert Markdown-Sonderzeichen im Link-Text, damit Pfade unverfälscht bleiben.

    Args:
        label (str): Ursprünglicher Link-Text (z. B. ein Windows-Ordnerpfad).

    Returns:
        str: Für Markdown2 sicher maskierter Link-Text.
    """
    if label.startswith("`") and label.endswith("`") and len(label) >= 2:
        return label
    for special_char in ("\\", "_", "*", "`", "[", "]"):
        label = label.replace(special_char, f"\\{special_char}")
    return label


def format_steckbrief_markdown(content: str) -> str:
    """Bereitet Steckbrief-Markdown für NiceGUI (markdown2) auf.

    Maskiert Sonderzeichen wie ``\\`` und ``_`` in ``/open-folder``-Quellenlinks,
    damit Ordnerpfade (z. B. ``D:\\TH_Koeln\\2023_24_WS``) vollständig mit allen
    Unterstrichen und Backslashes dargestellt werden.

    Args:
        content (str): Roher Markdown-Inhalt des Steckbriefs.

    Returns:
        str: Für die NiceGUI-Darstellung aufbereiteter Markdown-Text.
    """
    if not content or "/open-folder?" not in content:
        return content
    return OPEN_FOLDER_LINK_RE.sub(
        lambda match: f"[{_escape_markdown_link_label(match.group(1))}]({match.group(2)})",
        content,
    )


def resolve_folder_path(raw_path: str) -> Optional[Path]:
    """Löst einen URL-übergebenen Ordnerpfad robust in ein existierendes ``Path``-Objekt auf.

    Args:
        raw_path (str): Übergebener Pfad (bereits dekodiert oder noch URL-kodiert).

    Returns:
        Optional[Path]: Aufgelöster Pfad falls existent, sonst ``None``.
    """
    if not raw_path or not raw_path.strip():
        return None

    cleaned = raw_path.strip()
    candidates = [cleaned]
    unquoted = urllib.parse.unquote(cleaned)
    if unquoted != cleaned:
        candidates.append(unquoted)

    for candidate in candidates:
        path_obj = Path(candidate)
        if path_obj.exists():
            return path_obj
    return None


@nicegui_app.get("/open-folder")
def open_folder_endpoint(path: str = "") -> HTMLResponse:
    """FastAPI-Endpunkt zum Öffnen eines Quellenordners im nativen Datei-Explorer.

    Args:
        path (str): Absoluter (ggf. URL-kodierter) Pfad zum Zielordner.

    Returns:
        HTMLResponse: HTML-Antwort mit Erfolgs- oder Fehlermeldung.
    """
    resolved_path = resolve_folder_path(path)
    display_path = html.escape(urllib.parse.unquote(path) if path else "")

    if not resolved_path:
        logger.warning(f"Ordner für /open-folder nicht gefunden: {path}")
        html_content = f"""
        <html>
        <head><title>Ordner nicht gefunden</title></head>
        <body style="font-family: Arial, sans-serif; text-align: center; padding: 40px;">
            <h3 style="color: #b91c1c;">Ordner nicht gefunden!</h3>
            <p>Der Pfad existiert nicht oder ist ung&uuml;ltig:</p>
            <p><code>{display_path}</code></p>
            <button onclick="window.close()">Fenster schlie&szlig;en</button>
            <a href="/" style="margin-left: 12px;">Zur&uuml;ck zur App</a>
        </body>
        </html>
        """
        return HTMLResponse(content=html_content, status_code=404)

    result = open_in_explorer(str(resolved_path))
    escaped_resolved = html.escape(str(resolved_path))
    if result.startswith("Fehler"):
        html_content = f"""
        <html>
        <head><title>Fehler beim &Ouml;ffnen</title></head>
        <body style="font-family: Arial, sans-serif; text-align: center; padding: 40px;">
            <h3 style="color: #b91c1c;">Fehler beim &Ouml;ffnen des Ordners</h3>
            <p><code>{escaped_resolved}</code></p>
            <p>{html.escape(result)}</p>
            <button onclick="window.close()">Fenster schlie&szlig;en</button>
            <a href="/" style="margin-left: 12px;">Zur&uuml;ck zur App</a>
        </body>
        </html>
        """
        return HTMLResponse(content=html_content, status_code=500)

    html_content = f"""
    <html>
    <head><title>Ordner ge&ouml;ffnet</title></head>
    <body style="font-family: Arial, sans-serif; text-align: center; padding: 40px;">
        <h3 style="color: #15803d;">Ordner im Explorer ge&ouml;ffnet</h3>
        <p><code>{escaped_resolved}</code></p>
        <button onclick="window.close()">Fenster schlie&szlig;en</button>
        <a href="/" style="margin-left: 12px;">Zur&uuml;ck zur App</a>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content, status_code=200)


def extract_email(text: str) -> Optional[str]:
    """Extrahiert die erste E-Mail-Adresse aus einem String.

    Args:
        text (str): Zu durchsuchender Text.

    Returns:
        Optional[str]: Extrahierte E-Mail-Adresse in Kleinbuchstaben oder None.
    """
    if not text:
        return None
    match = re.search(r"[\w\.-]+@[\w\.-]+", text)
    return match.group(0).lower() if match else None


def get_class_paths() -> Dict[str, str]:
    """Gibt die konfigurierten Pfade für die E-Mail-Klassen zurück.

    Returns:
        Dict[str, str]: Dictionary mit Klassen-Pfaden.
    """
    try:
        config = get_config()
        cp_path = config.config_dir / "classifier_paths.yaml"
        if not cp_path.exists():
            cp_path = config.config_dir / "classifier_paths.yaml.example"

        if cp_path.exists():
            with open(cp_path, "r", encoding="utf-8", errors="replace") as f:
                cp_data = yaml.safe_load(f)
            return cp_data.get("class_paths", {})
    except Exception as exc:
        logger.warning(f"Fehler beim Laden von classifier_paths.yaml: {exc}")
    return {}


def get_thesis_class_paths(class_paths: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Filtert Klassen, deren Zielpfad unter ``BachelorMasterThesen`` liegt.

    Args:
        class_paths (Optional[Dict[str, str]]): Optional bereits geladene Klassenpfade.

    Returns:
        Dict[str, str]: Alphabetisch sortierte Zuordnung der relevanten Klassenpfade.
    """
    configured_paths = class_paths if class_paths is not None else get_class_paths()
    result: Dict[str, str] = {}
    for class_name, raw_path in configured_paths.items():
        path = Path(raw_path)
        if THESIS_ROOT_FOLDER_NAME.lower() in {part.lower() for part in path.parts}:
            result[class_name] = str(path)
    return dict(sorted(result.items(), key=lambda item: item[0].lower()))


def find_ungraded_work_folders(class_folder: Path) -> List[Path]:
    """Findet Studierendenordner auf Ebene zwei mit noch unbewerteten Dokumenten.

    Erwartet direkt unter dem Klassenordner Semesterordner und direkt darunter
    Studierendenordner. Nur Dateien unmittelbar im Studierendenordner werden
    berücksichtigt; tiefere Verzeichnisse werden weder geprüft noch angezeigt.

    Args:
        class_folder (Path): Wurzelordner einer E-Mail-Klasse.

    Returns:
        List[Path]: Sortierte Ordner mit PDF/DOCX und ohne ``bewertung_*.tex``.
    """
    if not class_folder.exists() or not class_folder.is_dir():
        return []
    candidates: List[Path] = []
    try:
        semester_folders = [path for path in class_folder.iterdir() if path.is_dir()]
    except OSError as exc:
        logger.warning("Klassenordner konnte nicht gelesen werden: %s (%s)", class_folder, exc)
        return []
    for semester_folder in semester_folders:
        try:
            student_folders = [path for path in semester_folder.iterdir() if path.is_dir()]
        except OSError as exc:
            logger.warning("Semesterordner konnte nicht gelesen werden: %s (%s)", semester_folder, exc)
            continue
        for student_folder in student_folders:
            try:
                files = [path for path in student_folder.iterdir() if path.is_file()]
            except OSError as exc:
                logger.warning("Studierendenordner konnte nicht geprüft werden: %s (%s)", student_folder, exc)
                continue
            has_document = any(
                path.suffix.lower() in SUPPORTED_DOCUMENT_SUFFIXES for path in files
            )
            has_grading = any(
                path.suffix.lower() == ".tex" and path.name.lower().startswith("bewertung_")
                for path in files
            )
            if has_document and not has_grading:
                candidates.append(student_folder)
    return sorted(candidates, key=lambda path: str(path).lower())


def get_work_documents(folder: Path) -> List[Path]:
    """Liefert direkt im Ordner liegende PDF- und DOCX-Dateien.

    Args:
        folder (Path): Zu prüfender Arbeitsordner.

    Returns:
        List[Path]: PDFs zuerst, danach DOCX-Dateien, jeweils alphabetisch.
    """
    if not folder.exists():
        return []
    documents = [
        path for path in folder.iterdir()
        if path.is_file() and path.suffix.lower() in SUPPORTED_DOCUMENT_SUFFIXES
    ]
    return sorted(documents, key=lambda path: (path.suffix.lower() != ".pdf", path.name.lower()))


def find_grading_config(folder: Path) -> Optional[Path]:
    """Findet die erste Generator-Konfiguration in einem Arbeitsordner.

    Args:
        folder (Path): Arbeitsordner.

    Returns:
        Optional[Path]: Erste ``config_*.json``/``config*.json`` oder ``None``.
    """
    config_files = sorted(folder.glob("config_*.json")) or sorted(folder.glob("config*.json"))
    return config_files[0] if config_files else None


def find_grading_template(template_name: str) -> Path:
    """Löst ein Template aus ``config_templates`` der Generator-Abhängigkeit auf.

    Args:
        template_name (str): Dateiname des gesuchten JSON-Templates.

    Returns:
        Path: Pfad zum Original-Template der installierten Abhängigkeit.

    Raises:
        FileNotFoundError: Wenn weder Installation noch Entwicklungscheckout das Template enthält.
    """
    candidates: List[Path] = []
    try:
        import academic_doc_generator

        package_path = Path(academic_doc_generator.__file__).resolve().parent
        candidates.extend([
            package_path / "config_templates" / template_name,
            package_path.parent / "config_templates" / template_name,
            package_path.parent.parent / "config_templates" / template_name,
        ])
    except (ImportError, ModuleNotFoundError, TypeError):
        logger.debug("academic_doc_generator ist noch nicht importierbar.", exc_info=True)

    try:
        from importlib.metadata import PackageNotFoundError, distribution

        distribution_root = Path(
            distribution("colloquium-protocol-creator").locate_file("")
        ).resolve()
        candidates.extend([
            distribution_root / "config_templates" / template_name,
            distribution_root.parent / "config_templates" / template_name,
        ])
    except (ImportError, ModuleNotFoundError, PackageNotFoundError, TypeError):
        logger.debug("Paketmetadaten des Generators sind nicht verfügbar.", exc_info=True)

    candidates.append(
        Path(__file__).resolve().parents[2]
        / "BachelorMasterThesen"
        / "ThesisGradingCreator"
        / "config_templates"
        / template_name
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        f"Original-Template des colloquium-protocol-creator nicht gefunden: {template_name}"
    )


def create_grading_config(
    folder: Path,
    email_class: str,
    template_directory: Optional[Path] = None,
) -> Path:
    """Erstellt aus dem klassenabhängigen Paket-Template eine Konfiguration.

    Args:
        folder (Path): Zielordner der Arbeit.
        email_class (str): Ausgewählte E-Mail-Klasse.
        template_directory (Optional[Path]): Optionaler expliziter ``config_templates``-Ordner.

    Returns:
        Path: Pfad zur erstellten JSON-Datei.

    Raises:
        FileNotFoundError: Wenn das benötigte Paket-Template nicht verfügbar ist.
    """
    template_name = THESIS_TEMPLATE_BY_CLASS.get(email_class, "config_project_template.json")
    template_path = (
        template_directory / template_name
        if template_directory is not None
        else find_grading_template(template_name)
    )
    if not template_path.is_file():
        raise FileNotFoundError(f"Konfigurations-Template nicht gefunden: {template_path}")
    config_data = json.loads(template_path.read_text(encoding="utf-8"))

    documents = get_work_documents(folder)
    if documents:
        config_data.setdefault("pdf", {})["filename"] = documents[0].name
    target_path = folder / f"config_{email_class.lower()}.json"
    target_path.write_text(
        json.dumps(config_data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    logger.info("Bewertungskonfiguration aus %s erstellt: %s", template_name, target_path)
    return target_path


def get_grading_template_name(task: str, email_class: str = "") -> str:
    """Bestimmt das Generator-Template für Task und E-Mail-Klasse.

    Args:
        task (str): Ausgewählter Generator-Task.
        email_class (str): Aktuelle E-Mail-Klasse für projektspezifische Templates.

    Returns:
        str: Dateiname des passenden Konfigurations-Templates.

    Raises:
        ValueError: Wenn der Task nicht unterstützt wird.
    """
    if task not in GRADING_TEMPLATE_BY_TASK:
        raise ValueError(f"Nicht unterstützter Task: {task}")
    if task == "project" and email_class == "WASP":
        return "config_wasp1_template.json"
    return GRADING_TEMPLATE_BY_TASK[task]


def merge_existing_template_values(
    template_data: Dict[str, Any],
    existing_data: Dict[str, Any],
) -> Dict[str, Any]:
    """Übernimmt vorhandene Werte für Felder, die im neuen Template existieren.

    Die Struktur des Templates bleibt maßgeblich. Dadurch verschwinden Felder
    anderer Tasks, während gemeinsame Angaben wie PDF-Datei, LLM-Einstellungen
    und Ausgabeoptionen erhalten bleiben.

    Args:
        template_data (Dict[str, Any]): Konfiguration des neu gewählten Tasks.
        existing_data (Dict[str, Any]): Bisherige Konfiguration.

    Returns:
        Dict[str, Any]: Neue task-spezifische Konfiguration mit übernommenen Werten.
    """
    merged_data: Dict[str, Any] = {}
    for key, template_value in template_data.items():
        existing_value = existing_data.get(key)
        if isinstance(template_value, dict):
            existing_section = existing_value if isinstance(existing_value, dict) else {}
            merged_data[key] = merge_existing_template_values(template_value, existing_section)
        elif key in existing_data and key not in {"task", "description"}:
            merged_data[key] = existing_value
        else:
            merged_data[key] = template_value
    return merged_data


def switch_grading_config_task(
    config_path: Path,
    task: str,
    email_class: str = "",
    template_directory: Optional[Path] = None,
) -> Dict[str, Any]:
    """Wechselt eine Konfiguration atomar auf das Schema eines anderen Tasks.

    Args:
        config_path (Path): Zu aktualisierende JSON-Konfiguration.
        task (str): Neu ausgewählter Task.
        email_class (str): E-Mail-Klasse für ein mögliches Spezial-Template.
        template_directory (Optional[Path]): Optionaler Template-Ordner für Tests.

    Returns:
        Dict[str, Any]: Gespeicherte task-spezifische Konfiguration.
    """
    template_name = get_grading_template_name(task, email_class)
    template_path = (
        template_directory / template_name
        if template_directory is not None
        else find_grading_template(template_name)
    )
    existing_data = json.loads(config_path.read_text(encoding="utf-8"))
    template_data = json.loads(template_path.read_text(encoding="utf-8"))
    merged_data = merge_existing_template_values(template_data, existing_data)
    merged_data["task"] = task
    temporary_path = config_path.with_suffix(".json.tmp")
    temporary_path.write_text(
        json.dumps(merged_data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary_path.replace(config_path)
    logger.info("Bewertungskonfiguration auf Task %s umgestellt: %s", task, config_path)
    return merged_data


def flatten_config_fields(data: Dict[str, Any], prefix: str = "") -> List[Tuple[str, Any]]:
    """Reduziert eine verschachtelte JSON-Konfiguration auf editierbare Blattfelder.

    Args:
        data (Dict[str, Any]): Verschachtelte Konfiguration.
        prefix (str): Interner Präfix für rekursive Aufrufe.

    Returns:
        List[Tuple[str, Any]]: Paare aus Punktpfad und Blattwert.
    """
    fields: List[Tuple[str, Any]] = []
    for key, value in data.items():
        field_path = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            fields.extend(flatten_config_fields(value, field_path))
        else:
            fields.append((field_path, value))
    return fields


def update_config_field(config_path: Path, field_path: str, value: Any) -> None:
    """Aktualisiert ein Blattfeld und speichert die JSON-Datei atomar.

    Args:
        config_path (Path): Zu ändernde Konfigurationsdatei.
        field_path (str): Punktgetrennter Pfad zum Blattfeld.
        value (Any): Neuer Feldwert.
    """
    config_data = json.loads(config_path.read_text(encoding="utf-8"))
    keys = field_path.split(".")
    target = config_data
    for key in keys[:-1]:
        target = target[key]
    old_value = target.get(keys[-1])
    if isinstance(old_value, bool):
        normalized = str(value).strip().lower()
        value = normalized in {"true", "1", "yes", "ja", "on"}
    elif old_value is None and (value is None or str(value).strip() == ""):
        value = None
    target[keys[-1]] = value
    temporary_path = config_path.with_suffix(".json.tmp")
    temporary_path.write_text(
        json.dumps(config_data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary_path.replace(config_path)


def is_valid_grading_config_value(field_path: str, value: Any) -> bool:
    """Prüft formatgebundene Werte der Bewertungskonfiguration.

    Args:
        field_path (str): Punktgetrennter Pfad des Konfigurationsfelds.
        value (Any): Zu prüfender Wert.

    Returns:
        bool: ``True``, wenn der Wert das vorgegebene Format erfüllt.
    """
    text_value = str(value or "").strip()
    if field_path == "colloquium.time":
        try:
            datetime.strptime(text_value, "%H:%M")
        except ValueError:
            return False
        return bool(re.fullmatch(r"\d{2}:\d{2}", text_value))
    if field_path == "colloquium.date":
        try:
            datetime.strptime(text_value, "%d.%m.%Y")
        except ValueError:
            return False
        return bool(re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", text_value))
    return True


def get_grading_subprocess_environment() -> Dict[str, str]:
    """Erzeugt eine UTF-8-Prozessumgebung für den Dokumentgenerator.

    Der Generator schreibt Unicode-Statuszeichen wie ``✓`` und ``❌``. Ohne
    explizite UTF-8-Konfiguration verwendet ein Windows-Unterprozess häufig
    CP1252 und bricht bereits bei diesen Statusausgaben ab.

    Returns:
        Dict[str, str]: Kopie der aktuellen Umgebung mit erzwungener UTF-8-Ein-/Ausgabe.
    """
    environment = os.environ.copy()
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["PYTHONUTF8"] = "1"
    return environment


def _has_participant_email_files(folder_path: Path, email: Optional[str], lastname: Optional[str]) -> bool:
    """Prüft, ob ein Ordner E-Mails zum angegebenen Teilnehmer enthält.

    Args:
        folder_path (Path): Zu prüfender Personen- oder Klassenordner.
        email (Optional[str]): E-Mail-Adresse des Teilnehmers.
        lastname (Optional[str]): Nachname des Teilnehmers.

    Returns:
        bool: True, wenn passende E-Mail-Dateien im Ordner gefunden wurden.
    """
    if not folder_path or not folder_path.exists():
        return False

    email_lower = (email or "").lower()
    lastname_lower = (lastname or "").lower()
    for mail_file in list(folder_path.rglob("*.msg")) + list(folder_path.rglob("*.eml")):
        if email_lower and email_lower in mail_file.name.lower():
            return True
        if lastname_lower and lastname_lower in mail_file.name.lower():
            return True
        try:
            details = GUITools.parser().get_email_details(mail_file)
            values_to_check = [
                str(details.get("from_email", "")),
                str(details.get("from_name", "")),
            ]
            for recipient_key in ("to", "cc", "bcc"):
                for recipient in details.get(recipient_key, []) or []:
                    if isinstance(recipient, dict):
                        values_to_check.extend([
                            str(recipient.get("email", "")),
                            str(recipient.get("name", "")),
                        ])
                    else:
                        values_to_check.append(str(recipient))
            combined_values = "\n".join(values_to_check).lower()
            if email_lower and email_lower in combined_values:
                return True
            if lastname_lower and lastname_lower in combined_values:
                return True
        except Exception as exc:
            logger.debug(f"Teilnehmerprüfung für {mail_file} übersprungen: {exc}")
    return False


def infer_class_from_title_with_ollama(title: str, class_paths: Dict[str, str]) -> Optional[str]:
    """Lässt das lokale Ollama-Modell eine E-Mail-Klasse aus dem Termintitel wählen.

    Args:
        title (str): Terminbetreff oder Titel.
        class_paths (Dict[str, str]): Erlaubte Klassen aus der Konfiguration.

    Returns:
        Optional[str]: Erkannte Klasse oder None, wenn keine valide Klasse erkannt wurde.
    """
    if not title or not class_paths:
        return None

    summarizer = GUITools.summarizer()
    if not summarizer:
        return None

    class_names = list(class_paths.keys())
    system_prompt = (
        "Du klassifizierst universitäre Outlook-Termine in vorhandene E-Mail-Klassen. "
        "Antworte ausschließlich mit exakt einem Klassennamen aus der vorgegebenen Liste."
    )
    user_prompt = (
        "Termin-Titel:\n"
        f"{title}\n\n"
        "Erlaubte E-Mail-Klassen:\n"
        + "\n".join(f"- {class_name}" for class_name in class_names)
        + "\n\nWelche Klasse passt am besten? Antworte nur mit dem Klassennamen."
    )
    try:
        response = summarizer._chat_request(system_prompt, user_prompt)
    except Exception as exc:
        logger.debug(f"Ollama-Klassifizierung des Termintitels fehlgeschlagen: {exc}")
        return None

    if not response:
        return None
    normalized_response = response.strip().strip("`'\" ")
    for class_name in class_names:
        if normalized_response == class_name:
            return class_name
    for class_name in class_names:
        if class_name.lower() in normalized_response.lower():
            return class_name
    return None


def get_class_from_title(
    title: str,
    class_paths: Dict[str, str],
    email: Optional[str] = None,
    lastname: Optional[str] = None
) -> str:
    """Bestimmt die E-Mail-Klasse basierend auf Terminbetreff und lokalen Modellen.

    Args:
        title (str): Der Betreff des Termins.
        class_paths (Dict[str, str]): Die konfigurierten Pfade.
        email (Optional[str]): Die E-Mail-Adresse des Teilnehmers.
        lastname (Optional[str]): Der Nachname des Teilnehmers.

    Returns:
        str: Die bestimmte E-Mail-Klasse oder 'Other'.
    """
    if not title:
        return "Other"

    for class_name in class_paths.keys():
        if class_name.lower() in title.lower():
            return class_name

    clf = GUITools.classifier()
    if clf:
        try:
            res = clf.predict_text(title)
            pred_cls = res.get("prediction")
            if pred_cls and pred_cls in class_paths:
                pred_base_path = Path(class_paths[pred_cls])
                pred_student_dir = find_student_folder(pred_base_path, lastname) if lastname else None
                if pred_student_dir and _has_participant_email_files(pred_student_dir, email, lastname):
                    return pred_cls
                if not email and not lastname:
                    return pred_cls
                logger.debug(
                    "Klassifikator-Vorschlag '%s' ohne Teilnehmerbezug; nutze weitere Fallbacks.",
                    pred_cls,
                )
        except Exception as exc:
            logger.debug(f"Klassifizierung des Betreffs übersprungen: {exc}")

    ollama_class = infer_class_from_title_with_ollama(title, class_paths)
    if ollama_class:
        return ollama_class

    return "Other"


def resolve_appointment_class_and_student_folder(
    predicted_class: str,
    class_paths: Dict[str, str],
    lastname: Optional[str],
) -> Tuple[str, Optional[Path], Optional[Path]]:
    """Gleicht Terminklasse und Studentenordner konsistent miteinander ab.

    Zuerst wird im Pfad der vorhergesagten Klasse gesucht. Falls dort kein
    passender Studentenordner existiert, werden die übrigen Klassenpfade
    durchsucht. Ein dort gefundener Ordner bestimmt zugleich die tatsächlich
    anzuzeigende und für die E-Mail-Suche zu verwendende Klasse.

    Args:
        predicted_class (str): Aus dem Terminbetreff vorhergesagte E-Mail-Klasse.
        class_paths (Dict[str, str]): Konfigurierte Zuordnung von Klassen zu Archivpfaden.
        lastname (Optional[str]): Nachname des ausgewählten Termin-Teilnehmers.

    Returns:
        Tuple[str, Optional[Path], Optional[Path]]: Abgeglichene Klasse,
            Klassenordner und gefundener Studentenordner.
    """
    predicted_class_dir = (
        Path(class_paths[predicted_class]) if predicted_class in class_paths else None
    )
    if not lastname or lastname == "Unknown":
        return predicted_class, predicted_class_dir, None

    if predicted_class_dir and predicted_class_dir.exists():
        student_dir = find_student_folder(predicted_class_dir, lastname)
        if student_dir:
            return predicted_class, predicted_class_dir, student_dir

    for class_name, class_path in class_paths.items():
        if class_name == predicted_class:
            continue
        class_dir = Path(class_path)
        if not class_dir.exists():
            continue
        student_dir = find_student_folder(class_dir, lastname)
        if student_dir:
            logger.info(
                "Terminklasse anhand des Studentenordners korrigiert: %s -> %s (%s)",
                predicted_class,
                class_name,
                student_dir,
            )
            return class_name, class_dir, student_dir

    return predicted_class, predicted_class_dir, None


def parse_appointment_participants(participant_text: str) -> List[Dict[str, str]]:
    """Extrahiert alle Termin-Teilnehmer aus einer Teilnehmer-Zeile.

    Args:
        participant_text (str): Roher Teilnehmertext aus appointments.md.

    Returns:
        List[Dict[str, str]]: Teilnehmer mit key, label, email, raw und lastname.
    """
    if not participant_text or not participant_text.strip():
        return []

    segments = [segment.strip() for segment in re.split(r";|\n", participant_text) if segment.strip()]
    if not segments:
        segments = [participant_text.strip()]

    participants: List[Dict[str, str]] = []
    seen_keys = set()
    for index, segment in enumerate(segments):
        emails = re.findall(r"[\w\.-]+@[\w\.-]+", segment)
        if not emails:
            key = f"participant-{index}"
            if key not in seen_keys:
                participants.append({
                    "key": key,
                    "label": segment,
                    "email": "",
                    "raw": segment,
                    "lastname": extract_lastname(segment),
                })
                seen_keys.add(key)
            continue

        for email_address in emails:
            normalized_email = email_address.lower()
            if normalized_email in seen_keys:
                continue
            display_name = segment.replace(f"<{email_address}>", "").replace(email_address, "").strip(" ,<>")
            label = f"{display_name} <{normalized_email}>" if display_name else normalized_email
            participants.append({
                "key": normalized_email,
                "label": label,
                "email": normalized_email,
                "raw": segment,
                "lastname": extract_lastname(segment),
            })
            seen_keys.add(normalized_email)

    return participants


def make_open_folder_link(folder_path: Path, label: Optional[str] = None) -> str:
    """Erzeugt einen Markdown-Link zum Öffnen eines Ordners im Explorer.

    Args:
        folder_path (Path): Zielordner.
        label (Optional[str]): Optionaler Linktext.

    Returns:
        str: Markdown-Link auf den lokalen /open-folder-Endpunkt.
    """
    display_label = label or str(folder_path)
    quoted_path = urllib.parse.quote(str(folder_path.absolute()), safe="")
    return f"[{_escape_markdown_link_label(display_label)}](/open-folder?path={quoted_path})"


def read_markdown_section(markdown_path: Path, section_name: str = "Zusammenfassung") -> str:
    """Liest einen Abschnitt ohne Überschrift aus einer Markdown-Datei.

    Args:
        markdown_path (Path): Markdown-Datei mit Ordnerzusammenfassung.
        section_name (str): Gesuchte Überschrift.

    Returns:
        str: Abschnittsinhalt ohne Überschrift oder leerer String.
    """
    if not markdown_path.exists() or markdown_path.stat().st_size == 0:
        return ""

    content = markdown_path.read_text(encoding="utf-8", errors="replace")
    lines = content.splitlines()
    section_lines: List[str] = []
    in_section = False
    heading_pattern = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*$")
    for line in lines:
        heading_match = heading_pattern.match(line)
        if heading_match:
            heading = heading_match.group(1).strip().strip("#").strip().lower()
            if in_section:
                break
            if heading == section_name.lower():
                in_section = True
            continue
        if in_section:
            section_lines.append(line)

    return "\n".join(section_lines).strip()


def find_folder_summary_file(folder_path: Path) -> Optional[Path]:
    """Findet die passende Summary-Datei für einen Ordner.

    Args:
        folder_path (Path): Ordner, dessen Zusammenfassung gesucht wird.

    Returns:
        Optional[Path]: Pfad zur gefundenen Summary-Datei oder None.
    """
    candidates = [
        folder_path / "_summary.md",
        folder_path / ".summary.md",
        folder_path / f".{folder_path.name}_summary.md",
        folder_path.parent / f".{folder_path.name}_summary.md",
    ]
    for candidate in candidates:
        if candidate.exists() and candidate.is_file():
            return candidate
    return None


def build_class_folder_structure_markdown(class_dir: Optional[Path], max_items: int = 80) -> str:
    """Erstellt eine klickbare Übersicht der obersten Klassenordner samt Kurzsummary.

    Args:
        class_dir (Optional[Path]): Basisordner der erkannten E-Mail-Klasse.
        max_items (int): Maximale Anzahl anzuzeigender Unterordner.

    Returns:
        str: Markdown-Text für die NiceGUI-Anzeige.
    """
    if not class_dir or not class_dir.exists():
        return "Kein vorhandener Klassenordner bestimmt."

    child_dirs = sorted([child for child in class_dir.iterdir() if child.is_dir()], key=lambda path: path.name.lower())
    if not child_dirs:
        return f"**Klassenordner:** {make_open_folder_link(class_dir)}\n\n*(Keine Unterordner gefunden.)*"

    markdown_lines = [f"**Klassenordner:** {make_open_folder_link(class_dir)}", ""]
    for child_dir in child_dirs[:max_items]:
        markdown_lines.append(f"- 📁 {make_open_folder_link(child_dir, child_dir.name)}")
        summary_file = find_folder_summary_file(child_dir)
        summary_text = ""
        if summary_file:
            summary_text = read_markdown_section(summary_file, "Zusammenfassung")
            if not summary_text:
                summary_text = read_markdown_section(summary_file, "Gesamtübersicht")
        if summary_text:
            compact_summary = re.sub(r"\s+", " ", summary_text).strip()
            markdown_lines.append(f"  \n  <span class='text-slate-600'>{html.escape(compact_summary[:600])}</span>")
    if len(child_dirs) > max_items:
        markdown_lines.append(f"\n*Weitere {len(child_dirs) - max_items} Ordner nicht angezeigt.*")
    return "\n".join(markdown_lines)


def parse_appointments(file_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Parst die Termine aus der appointments.md Datei.

    Filtert die Termine primär für die laufende Woche (ab heute 00:00 Uhr für 7 Tage).
    Gibt alle Termine sortiert zurück, falls für diese Woche keine explizit gefunden werden.

    Args:
        file_path (Optional[Path]): Optionaler Pfad zur appointments.md.

    Returns:
        List[Dict[str, Any]]: Liste der Termine mit 'start', 'subject', 'participant'.
    """
    if file_path is None:
        try:
            config = get_config()
            file_path = config.data_dir / "appointments.md"
        except Exception as exc:
            logger.warning(f"Konnte Konfigurationspfad nicht laden: {exc}")
            file_path = Path("data/appointments.md")

    if not file_path.exists():
        logger.warning(f"Termin-Datei existiert nicht: {file_path}")
        return []

    content = ""
    for enc in ["utf-8", "latin-1", "cp1252"]:
        try:
            with open(file_path, "r", encoding=enc) as f:
                content = f.read()
            break
        except UnicodeDecodeError:
            continue

    if not content:
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()

    lines = content.splitlines()
    data = []
    headers = []

    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("Zeitraum:") or line.startswith("Generiert am:"):
            continue

        if "|" in line:
            if "---" in line:
                continue
            parts = [p.strip() for p in line.split("|")]
            if parts and not parts[0]:
                parts.pop(0)
            if parts and not parts[-1]:
                parts.pop()
        else:
            parts = [p.strip() for p in line.split("\t") if p.strip()]
            if len(parts) < 2:
                parts = [p.strip() for p in re.split(r'\s{2,}', line) if p.strip()]

        if not parts:
            continue

        if not headers and any(h in parts for h in ["Datum", "Start", "Thema", "Betreff"]):
            headers = parts
            continue

        if headers:
            data.append(parts)

    if not headers or not data:
        return []

    result_rows = []
    for row_parts in data:
        row_dict = dict(zip(headers[:len(row_parts)], row_parts))
        start = ""
        if "Start" in row_dict:
            start = row_dict["Start"]
        elif "Datum" in row_dict:
            start = row_dict["Datum"]
            if "Uhrzeit" in row_dict:
                start += f" {row_dict['Uhrzeit']}"

        betreff = ""
        if "Betreff" in row_dict:
            betreff = row_dict["Betreff"]
        elif "Thema" in row_dict:
            betreff = row_dict["Thema"]

        teilnehmer = row_dict.get("Teilnehmer", "")

        result_rows.append({
            "start": start,
            "subject": betreff,
            "participant": teilnehmer,
            "entry_id": row_dict.get("EntryID", ""),
            "store_id": row_dict.get("StoreID", ""),
        })

    # Sortierung und Wochen-Filterung
    parsed_entries = []
    for r in result_rows:
        dt = None
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d", "%d.%m.%Y %H:%M", "%d.%m.%Y"):
            try:
                dt = datetime.strptime(r["start"].strip(), fmt)
                break
            except ValueError:
                pass
        parsed_entries.append((dt, r))

    now = datetime.now()
    start_of_week = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end_of_week = start_of_week + timedelta(days=7)

    matching_this_week = [p for p in parsed_entries if p[0] and start_of_week <= p[0] < end_of_week]
    if matching_this_week:
        sorted_week = sorted(matching_this_week, key=lambda x: x[0])
        return [r for _, r in sorted_week]

    sorted_all = sorted(parsed_entries, key=lambda x: (x[0] is None, x[0] or datetime.min))
    return [r for _, r in sorted_all]


def _coerce_event_payload(payload: Any, default: str = "") -> str:
    """Extrahiert einen String-Wert aus verschachtelten NiceGUI-Event-Payloads.

    Args:
        payload (Any): Rohwert, Liste oder Dictionary aus einem NiceGUI-Event.
        default (str): Rückgabewert, wenn kein nutzbarer Text gefunden wird.

    Returns:
        str: Extrahierter Textwert oder der angegebene Standardwert.
    """
    if payload is None:
        return default
    if isinstance(payload, str):
        return payload
    if isinstance(payload, (int, float, bool)):
        return str(payload)
    if isinstance(payload, dict):
        for key in ("value", "modelValue", "model-value", "inputValue", "label"):
            if key in payload:
                return _coerce_event_payload(payload.get(key), default)
        for key in ("args", "detail", "target"):
            if key in payload:
                nested_value = _coerce_event_payload(payload.get(key), default)
                if nested_value != default:
                    return nested_value
        return default
    if isinstance(payload, (list, tuple)):
        for item in payload:
            item_value = _coerce_event_payload(item, default)
            if item_value != default:
                return item_value
        return default

    payload_value = getattr(payload, "value", None)
    if payload_value is not None:
        return _coerce_event_payload(payload_value, default)

    payload_args = getattr(payload, "args", None)
    if payload_args is not None:
        payload_args_value = _coerce_event_payload(payload_args, default)
        if payload_args_value != default:
            return payload_args_value

    return default


def _extract_event_text(event: Any, default: str = "") -> str:
    """Liest den Textwert aus NiceGUI-Events oder direkten String-Parametern.

    NiceGUI liefert bei ``update:model-value`` je nach Version und Komponente
    entweder direkt den Wert, ein Objekt mit ``value``, ein
    ``GenericEventArguments``-Objekt mit ``args`` oder den Wert am ``sender``.
    Diese Hilfsfunktion hält die Callback-Logik unabhängig von diesen Varianten.

    Args:
        event (Any): Eventobjekt oder direkter Textwert.
        default (str): Rückgabewert, wenn kein Textwert gefunden wird.

    Returns:
        str: Extrahierter Textwert oder der angegebene Standardwert.
    """
    if event is None:
        return default
    if isinstance(event, str):
        return event

    value = getattr(event, "value", None)
    if value is not None:
        return _coerce_event_payload(value, default)

    args = getattr(event, "args", None)
    if args is not None:
        args_value = _coerce_event_payload(args, default)
        if args_value != default:
            return args_value

    sender = getattr(event, "sender", None)
    sender_value = getattr(sender, "value", None)
    if sender_value is not None:
        return _coerce_event_payload(sender_value, default)

    return _coerce_event_payload(event, default)


def _extract_select_option(event: Any, options: List[Any], default: Any = None) -> Any:
    """Extrahiert bevorzugt einen gültigen Optionswert aus einem Select-Event.

    Quasar kann bei ``update:model-value`` zusätzliche technische Argumente wie
    einen Index mitsenden. Deshalb wird zuerst der aktuelle Wert des Select-
    Elements und erst danach das Event-Payload ausgewertet.

    Args:
        event (Any): NiceGUI-Event des Select-Elements.
        options (List[Any]): Zulässige Select-Werte.
        default (Any): Rückgabewert, wenn keine Option gefunden wird.

    Returns:
        Any: Gefundener Optionswert im ursprünglichen Datentyp oder der Standardwert.
    """
    candidates = [
        getattr(getattr(event, "sender", None), "value", None),
        getattr(event, "value", None),
        getattr(event, "args", None),
        event,
    ]
    for candidate in candidates:
        if isinstance(candidate, dict):
            nested_candidates = list(candidate.values())
        elif isinstance(candidate, (list, tuple)):
            nested_candidates = list(candidate)
        else:
            nested_candidates = [candidate]
        for nested_candidate in nested_candidates:
            candidate_value = _coerce_event_payload(nested_candidate, default)
            for option in options:
                if isinstance(option, bool):
                    if isinstance(nested_candidate, bool) and nested_candidate is option:
                        return option
                    if isinstance(candidate_value, str) and candidate_value.lower() == str(option).lower():
                        return option
                elif type(candidate_value) is type(option) and candidate_value == option:
                    return option
                elif isinstance(option, str) and str(candidate_value) == option:
                    return option
    logger.warning("Kein gültiger Select-Wert gefunden: payload=%r, Optionen=%s", event, options)
    return default


def _merge_search_results(
    keyword_results: List[Dict[str, Any]],
    semantic_results: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Führt Keyword- und semantische Suchergebnisse zusammen (dedupliziert nach Pfad).

    Keyword-Ergebnisse haben Vorrang; semantische Treffer werden nur ergänzt,
    wenn sie noch nicht in der Keyword-Liste enthalten sind. Das Ergebnis wird
    absteigend nach Datum sortiert zurückgegeben.

    Args:
        keyword_results (List[Dict[str, Any]]): Ergebnisse der Keyword-Suche.
        semantic_results (List[Dict[str, Any]]): Ergebnisse der semantischen Suche.

    Returns:
        List[Dict[str, Any]]: Zusammengeführte, deduplizierte Ergebnisliste.
    """
    seen_paths: set = set()
    merged: List[Dict[str, Any]] = []

    for item in keyword_results:
        path = item.get('path', '')
        if path and path not in seen_paths:
            seen_paths.add(path)
            merged.append({**item, 'semantic_score': None})

    for item in semantic_results:
        path = item.get('path', '')
        if path and path not in seen_paths:
            seen_paths.add(path)
            # Semantische Treffer mit Score-Badge im Betreff kennzeichnen
            score = item.get('score', 0.0)
            score_str = f"{score:.2f}" if isinstance(score, float) else str(score)
            merged.append({
                **item,
                'semantic_score': score,
                'subject': f"[🧠 {score_str}] {item.get('subject', '')}",
            })

    merged.sort(key=lambda x: x.get('date', ''), reverse=True)
    logger.debug(
        "Suchergebnisse zusammengeführt: %d Keyword + %d Semantisch = %d gesamt",
        len(keyword_results),
        len(semantic_results),
        len(merged),
    )
    return merged


class EmailClassApp:
    """Haupt-Applikationsklasse für das erweiterte NiceGUI E-Mail- & Termin-Interface."""

    def __init__(self) -> None:
        """Initialisiert die Anwendungszustände und Datenstrukturen."""
        self.selected_class: str = ""
        self.selected_address: str = ""
        self.selected_email_path: str = ""

        # UI-Komponenten Referenzen
        self.class_select: Optional[ui.select] = None
        self.status_label: Optional[ui.label] = None

        # Tab 1 Komponenten (Letzte Mails)
        self.recent_inbox_table: Optional[ui.table] = None
        self.recent_sent_table: Optional[ui.table] = None
        self.tab1_viewer_title: Optional[ui.label] = None
        self.tab1_viewer_meta: Optional[ui.markdown] = None
        self.tab1_viewer_body: Optional[ui.markdown] = None
        self.tab1_btn_outlook: Optional[ui.button] = None
        self.tab1_btn_explorer: Optional[ui.button] = None

        # Tab 2 Komponenten (Nach Adresse & Steckbrief)
        self.addresses_table: Optional[ui.table] = None
        self.tab_person_inbox: Optional[ui.tab] = None
        self.tab_person_sent: Optional[ui.tab] = None
        self.person_inbox_table: Optional[ui.table] = None
        self.person_sent_table: Optional[ui.table] = None
        self.steckbrief_container: Optional[ui.card] = None
        self.steckbrief_markdown: Optional[ui.markdown] = None
        self.steckbrief_btn: Optional[ui.button] = None
        self.steckbrief_spinner: Optional[ui.spinner] = None
        self.tab2_viewer_meta: Optional[ui.markdown] = None
        self.tab2_viewer_body: Optional[ui.markdown] = None
        self.tab2_btn_outlook: Optional[ui.button] = None
        self.tab2_btn_explorer: Optional[ui.button] = None

        # Tab 3 Komponenten (E-Mail Schnellsuche)
        self.search_input: Optional[ui.input] = None
        self.search_suggestions_select: Optional[ui.select] = None
        self.search_inbox_table: Optional[ui.table] = None
        self.search_sent_table: Optional[ui.table] = None
        self.tab3_inbox_label: Optional[ui.label] = None
        self.tab3_sent_label: Optional[ui.label] = None
        self.tab3_viewer_title: Optional[ui.label] = None
        self.tab3_viewer_meta: Optional[ui.markdown] = None
        self.tab3_viewer_body: Optional[ui.markdown] = None
        self.tab3_class_label: Optional[ui.label] = None
        self.tab3_btn_outlook: Optional[ui.button] = None
        self.tab3_btn_explorer: Optional[ui.button] = None

        # Tab 3 Semantische Suche
        self.semantic_search_enabled: bool = False
        self.semantic_search_checkbox: Optional[ui.checkbox] = None

        # Tab 4 Komponenten (Themensuche nur im ausgewählten E-Mail-Archiv)
        self.archive_search_input: Optional[ui.input] = None
        self.archive_search_root_label: Optional[ui.label] = None
        self.archive_search_results_label: Optional[ui.label] = None
        self.archive_search_table: Optional[ui.table] = None
        self.archive_viewer_title: Optional[ui.label] = None
        self.archive_viewer_meta: Optional[ui.markdown] = None
        self.archive_viewer_content: Optional[ui.markdown] = None
        self.archive_open_folder_btn: Optional[ui.button] = None
        self.selected_archive_root: str = ""

        # Tab 5 Komponenten (Wochen-Termine & Steckbrief)
        self.appointments_table: Optional[ui.table] = None
        self.refresh_appointments_btn: Optional[ui.button] = None
        self.selected_appointment: Optional[Dict[str, Any]] = None
        self.app_participants: List[Dict[str, str]] = []
        self.app_participant_email: str = ""
        self.app_participant_select: Optional[ui.select] = None
        self.app_class_name: str = ""
        self.app_class_dir: Optional[Path] = None
        self.app_student_dir: Optional[Path] = None
        self.app_class_folder_btn: Optional[ui.button] = None
        self.app_class_folder_label: Optional[ui.label] = None
        self.app_class_structure_markdown: Optional[ui.markdown] = None
        self.app_steckbrief_markdown: Optional[ui.markdown] = None
        self.app_steckbrief_spinner: Optional[ui.spinner] = None
        self.app_steckbrief_status: Optional[ui.label] = None
        self.app_steckbrief_refresh_btn: Optional[ui.button] = None
        self.app_summary_markdown: Optional[ui.markdown] = None
        self.app_summary_refresh_btn: Optional[ui.button] = None
        self.app_summary_open_btn: Optional[ui.button] = None
        self.app_student_folder_label: Optional[ui.label] = None
        self.app_btn_explorer: Optional[ui.button] = None
        self.app_mail_inbox_tab: Optional[ui.tab] = None
        self.app_mail_sent_tab: Optional[ui.tab] = None
        self.app_inbox_table: Optional[ui.table] = None
        self.app_sent_table: Optional[ui.table] = None
        self.app_file_status: Optional[ui.label] = None
        self.app_suggestion_container: Optional[ui.column] = None
        self.app_suggestion_status: Optional[ui.label] = None
        self.app_suggestions: List[Dict[str, Any]] = []
        self.app_suggestion_store = AppointmentSuggestionStore(
            get_config().data_dir / "cache" / "appointment_participant_suggestions.json"
        )

        # Tab 6 Komponenten (Projekt- und Abschlussarbeiten bewerten)
        self.grading_class_select: Optional[ui.select] = None
        self.grading_folders_table: Optional[ui.table] = None
        self.grading_files_table: Optional[ui.table] = None
        self.grading_config_container: Optional[ui.column] = None
        self.grading_status_label: Optional[ui.label] = None
        self.grading_open_folder_button: Optional[ui.button] = None
        self.grading_create_button: Optional[ui.button] = None
        self.selected_grading_class: str = ""
        self.selected_grading_folder: Optional[Path] = None
        self.selected_grading_config: Optional[Path] = None

    def build_ui(self) -> None:
        """Erstellt die vollständige Benutzeroberfläche in NiceGUI."""
        logger.info("Baue NiceGUI-Oberfläche mit allen E-Mail-, Kalender- und Bewertungstabs auf.")
        ui.colors(primary='#1976D2', secondary='#26A69A', accent='#9C27B0')
        ui.add_head_html("""
        <script>
        document.addEventListener('click', function(event) {
            const link = event.target.closest('a[href^="/open-folder"]');
            if (!link) return;
            event.preventDefault();
            const href = link.getAttribute('href');
            fetch(href).then(function(response) {
                if (!response.ok) {
                    window.open(href, '_blank');
                }
            }).catch(function() {
                window.open(href, '_blank');
            });
        });
        </script>
        """)

        with ui.header().classes('items-center justify-between bg-slate-800 text-white shadow-md px-6 py-2'):
            with ui.row().classes('items-center gap-3'):
                ui.icon('mail', size='2rem').classes('text-blue-400')
                with ui.column().classes('gap-0'):
                    ui.label('Academic Memory — E-Mail & Termin-Zentrale').classes('text-lg font-bold')
                    ui.label('Klassen, Schnellsuche, Termine & automatische Steckbriefe').classes('text-xs text-slate-300')

            with ui.row().classes('items-center gap-4'):
                email_classes = get_selectable_email_classes()
                self.class_select = ui.select(
                    options=email_classes,
                    label='E-Mail-Klasse wählen',
                    with_input=True,
                    on_change=self.on_class_selected
                ).classes('w-72 bg-white rounded').props('dense outlined clearable')

                ui.dark_mode().bind_value(ui.switch('Dark', value=False).classes('text-white text-xs'))
                ui.button(
                    'Beenden',
                    icon='power_settings_new',
                    on_click=request_shutdown
                ).props('flat color=red-2').classes('text-white')

        # Navigation der bisherigen GUI; die Termin-/Steckbriefansicht wird
        # ausschließlich aus der zentralen Arbeitszentrale heraus geöffnet.
        with ui.tabs().classes('w-full border-b bg-slate-50') as tabs:
            tab_recent = ui.tab('🕒 Letzte Mails der Klasse', icon='schedule')
            tab_address = ui.tab('👥 Nach E-Mail-Adresse & Steckbrief', icon='people')
            tab_search = ui.tab('🔍 E-Mail Schnellsuche', icon='search')
            tab_archive_search = ui.tab('🗂️ Archiv-Themensuche (nur EMailArchiv)', icon='topic')

        with ui.tab_panels(tabs, value=tab_recent).classes('w-full h-full p-4'):
            # TAB 1: Letzte Mails
            with ui.tab_panel(tab_recent):
                self._build_tab_recent()

            # TAB 2: Nach Adresse & Steckbrief
            with ui.tab_panel(tab_address):
                self._build_tab_address()

            # TAB 3: Schnellsuche
            with ui.tab_panel(tab_search):
                self._build_tab_search()

            # TAB 4: Themensuche ausschließlich im ausgewählten Archivordner
            with ui.tab_panel(tab_archive_search):
                self._build_tab_archive_search()

        # Footer mit Statuszeile
        with ui.footer().classes('bg-slate-100 text-slate-700 text-xs px-4 py-1.5 border-t justify-between items-center'):
            self.status_label = ui.label('Bereit. Wähle oben eine Klasse oder navigiere durch die Tabs.')
            ui.label('MCP University • Offline-First').classes('text-slate-400 font-mono')

    def _build_tab_recent(self) -> None:
        """Baut den Inhalt von Tab 1 (Letzte Mails der Klasse) mit Splitter auf."""
        with ui.splitter(value=50).classes('w-full h-[calc(100vh-170px)]') as splitter:
            with splitter.before:
                with ui.column().classes('w-full p-2 gap-4 h-full overflow-y-auto'):
                    ui.label(
                        f'📥 Posteingang (Inbox) — Letzte {RECENT_CLASS_EMAIL_LIMIT}'
                    ).classes('font-bold text-sm text-slate-700')
                    self.recent_inbox_table = ui.table(
                        columns=[
                            {'name': 'date', 'label': 'Datum', 'field': 'date', 'sortable': True, 'align': 'left'},
                            {'name': 'from', 'label': 'Von', 'field': 'from', 'sortable': True, 'align': 'left'},
                            {'name': 'subject', 'label': 'Betreff', 'field': 'subject', 'sortable': True, 'align': 'left'},
                            {'name': 'assignment', 'label': 'Zuordnung', 'field': 'assignment', 'sortable': True, 'align': 'left'},
                        ],
                        rows=[],
                        row_key='path',
                        pagination={'rowsPerPage': 10}
                    ).classes('w-full cursor-pointer')
                    self.recent_inbox_table.on('rowClick', lambda e: self.display_email_details(e.args[1], tab=1))

                    ui.label(
                        f'📤 Gesendete Elemente (SentItems) — Letzte {RECENT_CLASS_EMAIL_LIMIT}'
                    ).classes('font-bold text-sm text-slate-700')
                    self.recent_sent_table = ui.table(
                        columns=[
                            {'name': 'date', 'label': 'Datum', 'field': 'date', 'sortable': True, 'align': 'left'},
                            {'name': 'from', 'label': 'An/Von', 'field': 'from', 'sortable': True, 'align': 'left'},
                            {'name': 'subject', 'label': 'Betreff', 'field': 'subject', 'sortable': True, 'align': 'left'},
                            {'name': 'assignment', 'label': 'Zuordnung', 'field': 'assignment', 'sortable': True, 'align': 'left'},
                        ],
                        rows=[],
                        row_key='path',
                        pagination={'rowsPerPage': 10}
                    ).classes('w-full cursor-pointer')
                    self.recent_sent_table.on('rowClick', lambda e: self.display_email_details(e.args[1], tab=1))

            with splitter.after:
                with ui.column().classes('w-full p-4 h-full overflow-y-auto border-l'):
                    with ui.row().classes('w-full items-center justify-between pb-2 border-b'):
                        self.tab1_viewer_title = ui.label('E-Mail-Vorschau').classes('text-base font-bold text-slate-800')
                        with ui.row().classes('gap-2'):
                            self.tab1_btn_outlook = ui.button(
                                'In Outlook öffnen',
                                icon='open_in_new',
                                on_click=lambda: self.trigger_open_outlook(1)
                            ).props('dense outline color=primary').classes('text-xs')
                            self.tab1_btn_outlook.set_visibility(False)

                            self.tab1_btn_explorer = ui.button(
                                'Im Explorer anzeigen',
                                icon='folder_open',
                                on_click=lambda: self.trigger_open_explorer(1)
                            ).props('dense outline color=secondary').classes('text-xs')
                            self.tab1_btn_explorer.set_visibility(False)

                    self.tab1_viewer_meta = ui.markdown('Wähle links eine E-Mail aus, um Details anzuzeigen.').classes('text-xs text-slate-600')
                    with ui.card().classes('w-full flex-grow p-3 bg-white border border-slate-200 overflow-y-auto'):
                        self.tab1_viewer_body = ui.markdown('').classes('text-sm font-sans')

    def _build_tab_address(self) -> None:
        """Baut den Inhalt von Tab 2 (Nach Adresse & Steckbrief) auf."""
        with ui.splitter(value=45).classes('w-full h-[calc(100vh-170px)]') as splitter:
            with splitter.before:
                with ui.column().classes('w-full p-2 gap-4 h-full overflow-y-auto'):
                    ui.label('👥 Kommunikationspartner dieser Klasse').classes('font-bold text-sm text-slate-700')
                    self.addresses_table = ui.table(
                        columns=[
                            {'name': 'name', 'label': 'Name', 'field': 'name', 'sortable': True, 'align': 'left'},
                            {'name': 'email', 'label': 'E-Mail-Adresse', 'field': 'email', 'sortable': True, 'align': 'left'},
                            {'name': 'count', 'label': 'Mails', 'field': 'count', 'sortable': True, 'align': 'right'},
                        ],
                        rows=[],
                        row_key='email',
                        pagination={'rowsPerPage': 7}
                    ).classes('w-full cursor-pointer')
                    self.addresses_table.on('rowClick', lambda e: self.on_address_selected(e.args[1]))

                    ui.label('✉️ E-Mails der ausgewählten Person').classes('font-bold text-sm text-slate-700')
                    with ui.tabs().classes('w-full') as mail_tabs:
                        self.tab_person_inbox = ui.tab('person_inbox', label='📥 Posteingang', icon='inbox')
                        self.tab_person_sent = ui.tab('person_sent', label='📤 Gesendet', icon='send')

                    with ui.tab_panels(mail_tabs, value=self.tab_person_inbox).classes('w-full p-0'):
                        with ui.tab_panel(self.tab_person_inbox):
                            self.person_inbox_table = ui.table(
                                columns=[
                                    {'name': 'date', 'label': 'Datum', 'field': 'date', 'sortable': True, 'align': 'left'},
                                    {'name': 'subject', 'label': 'Betreff', 'field': 'subject', 'sortable': True, 'align': 'left'},
                                    {'name': 'assignment', 'label': 'Zuordnung', 'field': 'assignment', 'sortable': True, 'align': 'left'},
                                ],
                                rows=[],
                                row_key='path',
                                pagination={'rowsPerPage': 5}
                            ).classes('w-full cursor-pointer')
                            self.person_inbox_table.on('rowClick', lambda e: self.display_email_details(e.args[1], tab=2))

                        with ui.tab_panel(self.tab_person_sent):
                            self.person_sent_table = ui.table(
                                columns=[
                                    {'name': 'date', 'label': 'Datum', 'field': 'date', 'sortable': True, 'align': 'left'},
                                    {'name': 'subject', 'label': 'Betreff', 'field': 'subject', 'sortable': True, 'align': 'left'},
                                    {'name': 'assignment', 'label': 'Zuordnung', 'field': 'assignment', 'sortable': True, 'align': 'left'},
                                ],
                                rows=[],
                                row_key='path',
                                pagination={'rowsPerPage': 5}
                            ).classes('w-full cursor-pointer')
                            self.person_sent_table.on('rowClick', lambda e: self.display_email_details(e.args[1], tab=2))

            with splitter.after:
                with ui.column().classes('w-full p-4 h-full overflow-y-auto border-l gap-4'):
                    # Steckbrief-Bereich
                    with ui.card().classes('w-full p-4 bg-slate-50 border border-slate-200 shadow-sm'):
                        with ui.row().classes('w-full items-center justify-between pb-1'):
                            ui.label('👤 Steckbrief').classes('text-base font-bold text-slate-800')
                            self.steckbrief_spinner = ui.spinner(size='sm').classes('hidden')
                            self.steckbrief_btn = ui.button(
                                'Steckbrief generieren',
                                icon='psychology',
                                on_click=self.generate_steckbrief
                            ).props('dense color=primary').classes('text-xs hidden')

                        self.steckbrief_markdown = ui.markdown(
                            'Wähle links eine Person aus der Adressliste aus.',
                            extras=['fenced-code-blocks', 'tables', 'code-friendly'],
                        ).classes('text-sm text-slate-700')

                    # E-Mail-Vorschau der Person
                    with ui.column().classes('w-full flex-grow'):
                        with ui.row().classes('w-full items-center justify-between pb-1 border-b'):
                            ui.label('📄 E-Mail-Vorschau').classes('font-bold text-sm text-slate-800')
                            with ui.row().classes('gap-2'):
                                self.tab2_btn_outlook = ui.button(
                                    'In Outlook',
                                    icon='open_in_new',
                                    on_click=lambda: self.trigger_open_outlook(2)
                                ).props('dense outline color=primary').classes('text-xs')
                                self.tab2_btn_outlook.set_visibility(False)

                                self.tab2_btn_explorer = ui.button(
                                    'Explorer',
                                    icon='folder_open',
                                    on_click=lambda: self.trigger_open_explorer(2)
                                ).props('dense outline color=secondary').classes('text-xs')
                                self.tab2_btn_explorer.set_visibility(False)

                        self.tab2_viewer_meta = ui.markdown('').classes('text-xs text-slate-600')
                        with ui.card().classes('w-full p-3 bg-white border border-slate-200 flex-grow overflow-y-auto'):
                            self.tab2_viewer_body = ui.markdown('').classes('text-sm font-sans')

    def _build_tab_search(self) -> None:
        """Baut den Inhalt von Tab 3 (E-Mail Schnellsuche) mit Splitter auf."""
        with ui.splitter(value=50).classes('w-full h-[calc(100vh-170px)]') as splitter:
            with splitter.before:
                with ui.column().classes('w-full p-2 gap-3 h-full overflow-y-auto'):
                    ui.label('🔍 E-Mail Volltext- & Schnellsuche').classes('font-bold text-sm text-slate-700')

                    with ui.row().classes('w-full items-center gap-2'):
                        self.search_input = ui.input(
                            label='Suche (Name, E-Mail, Betreff...)',
                            placeholder='z. B. Mustermann, Bachelor, Prüfungsordnung...'
                        ).props('dense outlined clearable').classes('flex-grow')
                        self.search_input.on('keydown.enter', self.perform_search)
                        self.search_input.on('update:model-value', self.on_search_input_change)

                        ui.button(
                            'Suchen',
                            icon='search',
                            on_click=self.perform_search
                        ).props('dense color=primary').classes('text-xs px-4')

                    with ui.row().classes('w-full items-center gap-2'):
                        self.semantic_search_checkbox = ui.checkbox(
                            '🧠 Semantische Suche (embeddinggemma-2:270m via Ollama)',
                            value=False,
                            on_change=lambda e: setattr(self, 'semantic_search_enabled', e.value)
                        ).classes('text-sm text-slate-600')
                        with ui.element('span'):
                            ui.tooltip(
                                'Führt zusätzlich eine semantische Vektorsuche aus. '
                                'Keyword-Ergebnisse erscheinen sofort, semantische Ergebnisse '
                                'werden parallel ergänzt. Benötigt einen vorberechneten Index '
                                '(build_semantic_email_index.py).'
                            )

                    self.search_suggestions_select = ui.select(
                        options=[],
                        label='💡 Suchvorschläge / Autovervollständigung (Klick zur Übernahme)',
                        with_input=True,
                        on_change=self.on_suggestion_selected
                    ).props('dense outlined clearable').classes('w-full text-xs')

                    self.tab3_inbox_label = ui.label('📥 Posteingang (Inbox)').classes('font-bold text-sm text-slate-700 mt-2')
                    self.search_inbox_table = ui.table(
                        columns=[
                            {'name': 'date', 'label': 'Datum', 'field': 'date', 'sortable': True, 'align': 'left'},
                            {'name': 'from', 'label': 'Von', 'field': 'from', 'sortable': True, 'align': 'left'},
                            {'name': 'subject', 'label': 'Betreff', 'field': 'subject', 'sortable': True, 'align': 'left'},
                        ],
                        rows=[],
                        row_key='path',
                        pagination={'rowsPerPage': 5}
                    ).classes('w-full cursor-pointer')
                    self.search_inbox_table.on('rowClick', lambda e: self.display_email_details(e.args[1], tab=3))

                    self.tab3_sent_label = ui.label('📤 Gesendete Elemente (SentItems)').classes('font-bold text-sm text-slate-700')
                    self.search_sent_table = ui.table(
                        columns=[
                            {'name': 'date', 'label': 'Datum', 'field': 'date', 'sortable': True, 'align': 'left'},
                            {'name': 'from', 'label': 'An/Von', 'field': 'from', 'sortable': True, 'align': 'left'},
                            {'name': 'subject', 'label': 'Betreff', 'field': 'subject', 'sortable': True, 'align': 'left'},
                        ],
                        rows=[],
                        row_key='path',
                        pagination={'rowsPerPage': 5}
                    ).classes('w-full cursor-pointer')
                    self.search_sent_table.on('rowClick', lambda e: self.display_email_details(e.args[1], tab=3))

            with splitter.after:
                with ui.column().classes('w-full p-4 h-full overflow-y-auto border-l'):
                    with ui.row().classes('w-full items-center justify-between pb-2 border-b'):
                        self.tab3_viewer_title = ui.label('E-Mail-Vorschau').classes('text-base font-bold text-slate-800')
                        with ui.row().classes('gap-2'):
                            self.tab3_class_label = ui.label('').classes(
                                'text-xs font-semibold text-blue-800 bg-blue-100 '
                                'border border-blue-200 rounded px-2 py-1'
                            )
                            self.tab3_class_label.set_visibility(False)

                            self.tab3_btn_outlook = ui.button(
                                'In Outlook öffnen',
                                icon='open_in_new',
                                on_click=lambda: self.trigger_open_outlook(3)
                            ).props('dense outline color=primary').classes('text-xs')
                            self.tab3_btn_outlook.set_visibility(False)

                            self.tab3_btn_explorer = ui.button(
                                'Im Explorer anzeigen',
                                icon='folder_open',
                                on_click=lambda: self.trigger_open_explorer(3)
                            ).props('dense outline color=secondary').classes('text-xs')
                            self.tab3_btn_explorer.set_visibility(False)

                    self.tab3_viewer_meta = ui.markdown('Führe eine Suche aus und wähle links eine E-Mail an.').classes('text-xs text-slate-600')
                    with ui.card().classes('w-full flex-grow p-3 bg-white border border-slate-200 overflow-y-auto'):
                        self.tab3_viewer_body = ui.markdown('').classes('text-sm font-sans')

    def _build_tab_archive_search(self) -> None:
        """Baut Tab 4 für die skill-gesteuerte Ollama-Recherche im E-Mail-Archiv auf."""
        with ui.splitter(value=50).classes('w-full h-[calc(100vh-170px)]') as splitter:
            with splitter.before:
                with ui.column().classes('w-full p-2 gap-3 h-full overflow-y-auto'):
                    ui.label('🗂️ Themensuche nur im ausgewählten EMailArchiv-Ordner').classes(
                        'font-bold text-sm text-slate-700'
                    )
                    ui.label(
                        'Diese agentische Suche lädt den OpenCode-Skill, wertet mit dem in '
                        'models.yaml konfigurierten lokalen Ollama-Modell die Zusammenfassungen '
                        'und relevante Originalmails unter dem ausgewählten Archivpfad aus. '
                        'Trainings- und Testdatenordner werden nicht durchsucht.'
                    ).classes('text-xs text-amber-900 bg-amber-50 border border-amber-200 rounded p-2 w-full')
                    self.archive_search_root_label = ui.label(
                        'Archivpfad: Bitte oben eine E-Mail-Klasse auswählen.'
                    ).classes('text-xs text-slate-600 font-mono break-all')

                    with ui.row().classes('w-full items-center gap-2'):
                        self.archive_search_input = ui.input(
                            label='Frage oder Thema im ausgewählten E-Mail-Archiv',
                            placeholder='z. B. Was wurde zum Nachholtermin vereinbart?',
                        ).props('dense outlined clearable').classes('flex-grow')
                        self.archive_search_input.on('keydown.enter', self.perform_archive_search)
                        ui.button(
                            'Mit Skill & Ollama recherchieren',
                            icon='manage_search',
                            on_click=self.perform_archive_search,
                        ).props('dense color=primary').classes('text-xs px-4')

                    self.archive_search_results_label = ui.label(
                        'Noch keine Archivsuche ausgeführt.'
                    ).classes('font-bold text-sm text-slate-700 mt-2')
                    self.archive_search_table = ui.table(
                        columns=[
                            {'name': 'relevance', 'label': 'Relevanz', 'field': 'relevance', 'sortable': True, 'align': 'right'},
                            {'name': 'date', 'label': 'Datum', 'field': 'date', 'sortable': True, 'align': 'left'},
                            {'name': 'from', 'label': 'Von', 'field': 'from', 'sortable': True, 'align': 'left'},
                            {'name': 'subject', 'label': 'Betreff', 'field': 'subject', 'sortable': True, 'align': 'left'},
                            {'name': 'reason', 'label': 'Warum relevant', 'field': 'reason', 'align': 'left'},
                        ],
                        rows=[],
                        row_key='path',
                        pagination={'rowsPerPage': 10},
                    ).classes('w-full cursor-pointer text-xs')
                    self.archive_search_table.on(
                        'rowClick',
                        lambda event: self.display_email_details(event.args[1], tab=4),
                    )

            with splitter.after:
                with ui.column().classes('w-full p-4 h-full overflow-y-auto border-l'):
                    with ui.row().classes('w-full items-center justify-between pb-2 border-b'):
                        self.archive_viewer_title = ui.label('Rechercheergebnis').classes(
                            'text-base font-bold text-slate-800'
                        )
                        self.archive_open_folder_btn = ui.button(
                            'Ordner öffnen',
                            icon='folder_open',
                            on_click=self.trigger_open_archive_markdown_folder,
                        ).props('dense outline color=secondary').classes('text-xs')
                        self.archive_open_folder_btn.set_visibility(False)
                    self.archive_viewer_meta = ui.markdown(
                        'Führe links eine skill-gesteuerte Ollama-Recherche aus.'
                    ).classes('text-xs text-slate-600')
                    with ui.card().classes(
                        'w-full flex-grow p-3 bg-white border border-slate-200 overflow-y-auto'
                    ):
                        self.archive_viewer_content = ui.markdown(
                            '',
                            extras=['fenced-code-blocks', 'tables', 'code-friendly'],
                        ).classes('text-sm font-sans')

    def build_appointment_detail_view(
        self,
        appointment: Dict[str, Any],
        back_callback: Any,
    ) -> None:
        """Baut die Termin-/Steckbriefansicht ohne die redundante Terminliste.

        Args:
            appointment: Bereits auf der Startseite ausgewählter Termin.
            back_callback: Callback für die Rückkehr zur Arbeitszentrale.

        Returns:
            None.
        """
        with ui.row().classes('w-full items-center gap-3 px-2'):
            ui.button(
                'Zurück',
                icon='arrow_back',
                on_click=back_callback,
            ).props('flat no-caps')
            ui.label(appointment.get('subject', 'Termin & Steckbrief')).classes(
                'text-xl font-bold'
            )
        self._build_tab_appointment(include_appointment_list=False)
        ui.timer(0.05, lambda: self.on_appointment_selected(appointment), once=True)

    def _build_tab_appointment(self, include_appointment_list: bool = True) -> None:
        """Baut die Wochen-Termin-/Steckbriefansicht mit Splitter auf.

        Args:
            include_appointment_list: Zeigt bei ``True`` die Tabelle aus
                ``appointments.md`` oberhalb der Teilnehmer-E-Mails an.

        Returns:
            None.
        """
        with ui.splitter(value=48).classes('w-full h-[calc(100vh-170px)]') as splitter:
            with splitter.before:
                with ui.column().classes('w-full p-2 gap-3 h-full overflow-y-auto'):
                    if include_appointment_list:
                        with ui.row().classes('w-full items-center justify-between'):
                            ui.label('📅 Termine dieser Woche (appointments.md)').classes('font-bold text-sm text-slate-700')
                            self.refresh_appointments_btn = ui.button(
                                'Termine aktualisieren',
                                icon='refresh',
                                on_click=self.load_appointments
                            ).props('dense outline color=primary').classes('text-xs')

                        self.appointments_table = ui.table(
                            columns=[
                                {'name': 'start', 'label': 'Start / Datum', 'field': 'start', 'sortable': True, 'align': 'left'},
                                {'name': 'subject', 'label': 'Betreff / Thema', 'field': 'subject', 'sortable': True, 'align': 'left'},
                                {'name': 'participant', 'label': 'Teilnehmer', 'field': 'participant', 'sortable': True, 'align': 'left'},
                            ],
                            rows=[],
                            row_key='start',
                            pagination={'rowsPerPage': 6}
                        ).classes('w-full cursor-pointer')
                        self.appointments_table.on('rowClick', lambda e: self.on_appointment_selected(e.args[1]))

                    # Verzeichnis & E-Mails des Teilnehmers
                    with ui.card().classes('w-full p-3 bg-slate-50 border border-slate-200 mt-2'):
                        with ui.row().classes('w-full items-center justify-between pb-1'):
                            ui.label('📁 Zugehöriger Studentenordner & E-Mails').classes('font-bold text-xs text-slate-700')
                            self.app_btn_explorer = ui.button(
                                'Ordner öffnen',
                                icon='folder_open',
                                on_click=self.trigger_open_student_folder
                            ).props('dense outline color=secondary').classes('text-xs hidden')

                        self.app_student_folder_label = ui.label('Kein Termin ausgewählt.').classes('text-xs text-slate-500 truncate')

                        with ui.tabs().classes('w-full mt-2') as app_mail_tabs:
                            self.app_mail_inbox_tab = ui.tab('app_inbox', label='📥 Posteingang', icon='inbox')
                            self.app_mail_sent_tab = ui.tab('app_sent', label='📤 Gesendet', icon='send')

                        with ui.tab_panels(app_mail_tabs, value=self.app_mail_inbox_tab).classes('w-full p-0'):
                            with ui.tab_panel(self.app_mail_inbox_tab):
                                self.app_inbox_table = ui.table(
                                    columns=[
                                        {'name': 'date', 'label': 'Datum', 'field': 'date', 'sortable': True, 'align': 'left'},
                                        {'name': 'from', 'label': 'Von', 'field': 'from', 'sortable': True, 'align': 'left'},
                                        {'name': 'subject', 'label': 'Betreff', 'field': 'subject', 'sortable': True, 'align': 'left'},
                                    ],
                                    rows=[],
                                    row_key='path',
                                    pagination={'rowsPerPage': 10}
                                ).classes('w-full cursor-pointer text-xs mt-1')
                                self.app_inbox_table.on('rowClick', lambda e: self.on_appointment_email_clicked(e.args[1]))

                            with ui.tab_panel(self.app_mail_sent_tab):
                                self.app_sent_table = ui.table(
                                    columns=[
                                        {'name': 'date', 'label': 'Datum', 'field': 'date', 'sortable': True, 'align': 'left'},
                                        {'name': 'from', 'label': 'An/Von', 'field': 'from', 'sortable': True, 'align': 'left'},
                                        {'name': 'subject', 'label': 'Betreff', 'field': 'subject', 'sortable': True, 'align': 'left'},
                                    ],
                                    rows=[],
                                    row_key='path',
                                    pagination={'rowsPerPage': 10}
                                ).classes('w-full cursor-pointer text-xs mt-1')
                                self.app_sent_table.on('rowClick', lambda e: self.on_appointment_email_clicked(e.args[1]))

                        self.app_file_status = ui.label('Klicke auf eine E-Mail, um sie zu öffnen.').classes('text-xs text-slate-400')

                        with ui.card().classes('w-full p-3 bg-blue-50 border border-blue-200'):
                            ui.label('👥 Vorgeschlagene Teilnehmer').classes('font-bold text-xs text-slate-700')
                            self.app_suggestion_status = ui.label(
                                'Teilnehmerlose Termine werden im Hintergrund analysiert.'
                            ).classes('text-xs text-slate-500')
                            self.app_suggestion_container = ui.column().classes('w-full gap-2')

            with splitter.after:
                with ui.column().classes('w-full p-4 h-full overflow-y-auto border-l gap-4'):
                    # 1. Steckbrief des Gesprächspartners (Sofortanzeige + Hintergrund-Aktualisierung)
                    with ui.card().classes('w-full p-4 bg-slate-50 border border-slate-200 shadow-sm'):
                        with ui.row().classes('w-full items-center justify-between pb-1'):
                            with ui.row().classes('items-center gap-2'):
                                ui.label('👤 Steckbrief des Gesprächspartners').classes('text-base font-bold text-slate-800')
                                self.app_steckbrief_spinner = ui.spinner(size='sm').classes('hidden')
                            with ui.row().classes('items-center gap-2'):
                                self.app_class_folder_btn = ui.button(
                                    'Klassenordner öffnen',
                                    icon='folder_open',
                                    on_click=self.trigger_open_class_folder
                                ).props('dense outline color=secondary').classes('text-xs hidden')
                                self.app_steckbrief_refresh_btn = ui.button(
                                    'Steckbrief aktualisieren',
                                    icon='sync',
                                    on_click=self.trigger_manual_steckbrief_update
                                ).props('dense outline color=primary').classes('text-xs hidden')

                        self.app_participant_select = ui.select(
                            options=[],
                            label='Teilnehmer / Gesprächspartner',
                            with_input=False,
                            on_change=self.on_appointment_participant_changed,
                        ).props('dense outlined clearable').classes('w-full mb-2')
                        self.app_participant_select.set_visibility(False)
                        self.app_class_folder_label = ui.label('Kein Klassenordner bestimmt.').classes('text-xs text-slate-500 mb-1')
                        with ui.expansion('📂 Oberste Ordnerstruktur der E-Mail-Klasse anzeigen', icon='account_tree').classes('w-full mb-2'):
                            self.app_class_structure_markdown = ui.markdown(
                                'Wähle links einen Termin aus.',
                                extras=['fenced-code-blocks', 'tables', 'code-friendly'],
                            ).classes('text-xs text-slate-700')

                        self.app_steckbrief_status = ui.label('').classes('text-xs text-slate-500 mb-2')
                        self.app_steckbrief_markdown = ui.markdown(
                            'Wähle links einen Termin aus, um den Steckbrief anzuzeigen.',
                            extras=['fenced-code-blocks', 'tables', 'code-friendly'],
                        ).classes('text-sm text-slate-700')

                    # 2. Ordner-Zusammenfassung (.emails_summary.md)
                    with ui.card().classes('w-full min-h-[420px] p-4 bg-white border border-slate-200 shadow-sm flex-grow overflow-y-auto'):
                        with ui.row().classes('w-full items-center justify-between pb-1 border-b'):
                            ui.label('📋 Ordner-Zusammenfassung (.emails_summary.md)').classes('font-bold text-sm text-slate-800')
                            with ui.row().classes('items-center gap-2'):
                                self.app_summary_open_btn = ui.button(
                                    'Zusammengefassten Ordner öffnen',
                                    icon='folder_open',
                                    on_click=self.trigger_open_student_folder
                                ).props('dense outline color=secondary').classes('text-xs hidden')
                                self.app_summary_refresh_btn = ui.button(
                                    'Zusammenfassung neu erstellen',
                                    icon='auto_awesome',
                                    on_click=self.trigger_summary_update
                                ).props('dense outline color=primary').classes('text-xs hidden')

                        self.app_summary_markdown = ui.markdown(
                            'Wähle links einen Termin aus.',
                            extras=['fenced-code-blocks', 'tables', 'code-friendly'],
                        ).classes('text-sm text-slate-700 mt-2 min-h-[340px]')

    def _build_tab_grading(self) -> None:
        """Baut Tab 6 zur Konfiguration und Erzeugung von Bewertungen auf."""
        thesis_class_paths = get_thesis_class_paths()
        with ui.splitter(value=40).classes('w-full h-[calc(100vh-170px)]') as splitter:
            with splitter.before:
                with ui.column().classes('w-full p-2 gap-3 h-full overflow-y-auto'):
                    ui.label('📝 Noch nicht bewertete Arbeiten').classes(
                        'font-bold text-sm text-slate-700'
                    )
                    self.grading_class_select = ui.select(
                        options=list(thesis_class_paths.keys()),
                        label='E-Mail-Klasse',
                        with_input=True,
                        on_change=self.on_grading_class_selected,
                    ).props('dense outlined clearable').classes('w-full')
                    self.grading_folders_table = ui.table(
                        columns=[
                            {'name': 'name', 'label': 'Ordner', 'field': 'name', 'sortable': True},
                            {'name': 'relative_path', 'label': 'Relativer Pfad', 'field': 'relative_path', 'sortable': True},
                        ],
                        rows=[],
                        row_key='path',
                        pagination={'rowsPerPage': 12},
                    ).classes('w-full cursor-pointer text-xs')
                    self.grading_folders_table.on(
                        'rowClick', lambda event: self.on_grading_folder_selected(event.args[1])
                    )
                    self.grading_status_label = ui.label(
                        'Wähle eine E-Mail-Klasse und anschließend einen Ordner aus.'
                    ).classes('text-xs text-slate-500')

            with splitter.after:
                with ui.column().classes('w-full p-4 gap-3 h-full overflow-y-auto border-l'):
                    with ui.row().classes('w-full items-center justify-between'):
                        ui.label('📁 Ordnerinhalt und Bewertungskonfiguration').classes(
                            'font-bold text-sm text-slate-700'
                        )
                        with ui.row().classes('items-center gap-2'):
                            self.grading_open_folder_button = ui.button(
                                'Ordner öffnen',
                                icon='folder_open',
                                on_click=self.open_grading_folder,
                            ).props('outline color=secondary').classes('text-xs')
                            self.grading_open_folder_button.set_enabled(False)
                            self.grading_create_button = ui.button(
                                'Bewertung erstellen',
                                icon='auto_awesome',
                                on_click=self.create_grading,
                            ).props('color=primary').classes('text-xs')
                        self.grading_create_button.set_enabled(False)
                    self.grading_files_table = ui.table(
                        columns=[
                            {'name': 'name', 'label': 'Datei', 'field': 'name', 'sortable': True},
                            {'name': 'type', 'label': 'Typ', 'field': 'type', 'sortable': True},
                            {'name': 'size', 'label': 'Größe', 'field': 'size', 'sortable': True},
                        ],
                        rows=[],
                        row_key='path',
                        pagination={'rowsPerPage': 8},
                    ).classes('w-full cursor-pointer text-xs')
                    self.grading_files_table.on(
                        'rowClick', lambda event: self.open_grading_file(event.args[1])
                    )
                    ui.label('Konfiguration (Änderungen werden sofort gespeichert)').classes(
                        'font-bold text-sm text-slate-700 mt-2'
                    )
                    self.grading_config_container = ui.column().classes('w-full gap-2')

    async def on_grading_class_selected(self, event: Any) -> None:
        """Listet offene Arbeitsordner für die ausgewählte E-Mail-Klasse auf.

        Args:
            event (Any): NiceGUI-Auswahlereignis.
        """
        self.selected_grading_class = _extract_event_text(event).strip()
        logger.info("Bewertungsklasse ausgewählt: %s", self.selected_grading_class or "<leer>")
        self.selected_grading_folder = None
        self.selected_grading_config = None
        thesis_paths = get_thesis_class_paths()
        class_path = thesis_paths.get(self.selected_grading_class)
        folders = await run.io_bound(find_ungraded_work_folders, Path(class_path)) if class_path else []
        if self.grading_folders_table:
            root = Path(class_path) if class_path else None
            self.grading_folders_table.rows = [
                {
                    'name': folder.name,
                    'relative_path': str(folder.relative_to(root)) if root else str(folder),
                    'path': str(folder),
                }
                for folder in folders
            ]
            self.grading_folders_table.update()
        if self.grading_files_table:
            self.grading_files_table.rows = []
            self.grading_files_table.update()
        if self.grading_config_container:
            self.grading_config_container.clear()
        if self.grading_create_button:
            self.grading_create_button.set_enabled(False)
        if self.grading_open_folder_button:
            self.grading_open_folder_button.set_enabled(False)
        message = f"{len(folders)} offene Arbeitsordner gefunden."
        if self.grading_status_label:
            self.grading_status_label.set_text(message)

    async def on_grading_folder_selected(self, row_data: Dict[str, Any]) -> None:
        """Zeigt Dateien und eine editierbare Generator-Konfiguration an.

        Args:
            row_data (Dict[str, Any]): Tabellenzeile des ausgewählten Ordners.
        """
        folder = Path(row_data.get('path', ''))
        logger.info("Bewertungsordner ausgewählt: %s", folder)
        if not folder.exists():
            safe_notify("Der ausgewählte Ordner existiert nicht mehr.", type='negative')
            return
        self.selected_grading_folder = folder
        config_path = find_grading_config(folder)
        try:
            if config_path is None:
                config_path = await run.io_bound(
                    create_grading_config, folder, self.selected_grading_class
                )
            config_data = await run.io_bound(
                lambda: json.loads(config_path.read_text(encoding="utf-8"))
            )
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            logger.error("Bewertungskonfiguration konnte nicht geladen werden: %s", exc)
            safe_notify(str(exc), type='negative')
            return
        self.selected_grading_config = config_path
        files = sorted(
            folder.iterdir(),
            key=lambda path: (path.is_file(), path.name.lower()),
        )
        if self.grading_files_table:
            self.grading_files_table.rows = [
                {
                    'name': path.name,
                    'type': 'Ordner' if path.is_dir() else (path.suffix.lower() or 'Datei'),
                    'size': '' if path.is_dir() else f"{path.stat().st_size / 1024:.1f} KB",
                    'path': str(path),
                }
                for path in files
            ]
            self.grading_files_table.update()
        self._render_grading_config(config_data)
        if self.grading_create_button:
            self.grading_create_button.set_enabled(True)
        if self.grading_open_folder_button:
            self.grading_open_folder_button.set_enabled(True)
        if self.grading_status_label:
            self.grading_status_label.set_text(f"Ausgewählt: {folder}")

    def _render_grading_config(self, config_data: Dict[str, Any]) -> None:
        """Erzeugt Eingabeelemente für sämtliche Blattfelder der JSON-Konfiguration.

        Args:
            config_data (Dict[str, Any]): Geladene Generator-Konfiguration.
        """
        if not self.grading_config_container or not self.selected_grading_config:
            return
        self.grading_config_container.clear()
        documents = [path.name for path in get_work_documents(self.selected_grading_folder or Path())]
        with self.grading_config_container:
            for field_path, value in flatten_config_fields(config_data):
                select_options: Optional[List[Any]] = None
                if isinstance(value, bool):
                    select_options = [True, False]
                    element = ui.select(
                        options=select_options,
                        value=value,
                        label=field_path,
                    ).props('dense outlined').classes('w-full')
                elif field_path == "pdf.filename":
                    selected = str(value) if value in documents else (documents[0] if documents else None)
                    select_options = documents
                    element = ui.select(
                        options=select_options,
                        value=selected,
                        label=field_path,
                    ).props('dense outlined').classes('w-full')
                elif field_path in {"project.mark", "project.grade", "mark", "grade"}:
                    select_options = GRADING_MARKS
                    element = ui.select(
                        options=select_options,
                        value=str(value) if value is not None else None,
                        label=field_path,
                    ).props('dense outlined clearable').classes('w-full')
                elif field_path == "task":
                    select_options = GRADING_TASKS
                    element = ui.select(
                        options=select_options,
                        value=str(value) if value in GRADING_TASKS else None,
                        label=field_path,
                    ).props('dense outlined').classes('w-full')
                elif field_path == "colloquium.time":
                    element = ui.input(
                        value="" if value is None else str(value),
                        label=field_path,
                        placeholder="HH:MM",
                        validation={
                            "Bitte HH:MM eingeben":
                            lambda entry, path=field_path: is_valid_grading_config_value(path, entry)
                        },
                    ).props("dense outlined mask='##:##' no-error-icon").classes('w-full')
                elif field_path == "colloquium.date":
                    element = ui.input(
                        value="" if value is None else str(value),
                        label=field_path,
                        placeholder="DD.MM.YYYY",
                        validation={
                            "Bitte DD.MM.YYYY eingeben":
                            lambda entry, path=field_path: is_valid_grading_config_value(path, entry)
                        },
                    ).props("dense outlined mask='##.##.####' no-error-icon").classes('w-full')
                else:
                    display_value = "" if value is None else str(value)
                    element = ui.input(value=display_value, label=field_path).props(
                        'dense outlined'
                    ).classes('w-full')
                element.on(
                    'update:model-value',
                    lambda event, path=field_path, options=select_options: self.save_grading_config_field(
                        path,
                        _extract_select_option(event, options)
                        if options is not None
                        else _extract_event_text(event),
                    ),
                )

    def save_grading_config_field(self, field_path: str, value: Any) -> None:
        """Speichert ein in der GUI geändertes Konfigurationsfeld.

        Args:
            field_path (str): Punktpfad des Feldes.
            value (Any): Neuer GUI-Wert.
        """
        if not self.selected_grading_config:
            logger.warning("Konfigurationsänderung ohne ausgewählte JSON-Datei verworfen: %s", field_path)
            return
        if field_path == "task":
            selected_task = str(value) if value in GRADING_TASKS else ""
            logger.info(
                "Task-Wechsel angefordert: Rohwert=%r, ausgewertet=%r, Konfiguration=%s",
                value,
                selected_task,
                self.selected_grading_config,
            )
            if not selected_task:
                safe_notify("Der ausgewählte Task konnte nicht gelesen werden.", type='negative')
                return
            try:
                config_data = switch_grading_config_task(
                    self.selected_grading_config,
                    selected_task,
                    self.selected_grading_class,
                )
                self._render_grading_config(config_data)
                if self.grading_status_label:
                    self.grading_status_label.set_text(
                        f"Task und Konfiguration gespeichert: {selected_task}"
                    )
            except (OSError, KeyError, ValueError, json.JSONDecodeError) as exc:
                logger.exception("Task konnte nicht gewechselt werden: %s", exc)
                safe_notify(f"Task-Wechsel fehlgeschlagen: {exc}", type='negative')
            return
        if not is_valid_grading_config_value(field_path, value):
            if self.grading_status_label:
                self.grading_status_label.set_text(f"Ungültiges Format: {field_path}")
            safe_notify(f"Ungültiges Format für {field_path}.", type='warning')
            return
        try:
            logger.info(
                "Speichere GUI-Konfigurationsfeld: Datei=%s, Feld=%s, Wert=%r",
                self.selected_grading_config,
                field_path,
                value,
            )
            update_config_field(self.selected_grading_config, field_path, value)
            if self.grading_status_label:
                self.grading_status_label.set_text(f"Gespeichert: {field_path}")
        except (OSError, KeyError, ValueError, json.JSONDecodeError) as exc:
            logger.exception("Konfigurationsfeld %s konnte nicht gespeichert werden: %s", field_path, exc)
            safe_notify(f"Speichern fehlgeschlagen: {exc}", type='negative')

    def open_grading_folder(self) -> None:
        """Öffnet den ausgewählten Studierendenordner im Datei-Explorer."""
        if not self.selected_grading_folder:
            safe_notify("Bitte zuerst einen Arbeitsordner auswählen.", type='warning')
            return
        result = open_in_explorer(str(self.selected_grading_folder))
        if self.grading_status_label:
            self.grading_status_label.set_text(result)

    def open_grading_file(self, row_data: Dict[str, Any]) -> None:
        """Öffnet eine Datei aus dem ausgewählten Arbeitsordner.

        Args:
            row_data (Dict[str, Any]): Tabellenzeile mit Dateipfad.
        """
        path = row_data.get('path', '')
        result = open_in_explorer(path) if Path(path).is_dir() else open_file(path)
        if self.grading_status_label:
            self.grading_status_label.set_text(result)

    async def create_grading(self) -> None:
        """Führt den installierten Academic-Document-Generator für den Ordner aus."""
        if not self.selected_grading_folder:
            safe_notify("Bitte zuerst einen Arbeitsordner auswählen.", type='warning')
            return
        if self.grading_create_button:
            self.grading_create_button.set_enabled(False)
        if self.grading_status_label:
            self.grading_status_label.set_text("Bewertung wird erstellt …")
        logger.info(
            "Bewertungserstellung gestartet: Ordner=%s, Konfiguration=%s",
            self.selected_grading_folder,
            self.selected_grading_config,
        )
        command = [
            sys.executable,
            "-X",
            "utf8",
            "-c",
            "from academic_doc_generator import cli; import sys; cli.run_from_config(sys.argv[1])",
            str(self.selected_grading_folder),
        ]
        try:
            result = await run.io_bound(
                subprocess.run,
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
                env=get_grading_subprocess_environment(),
            )
            output_parts = [part.strip() for part in (result.stdout, result.stderr) if part and part.strip()]
            output = "\n".join(output_parts) or "Keine Ausgabe."
            if result.returncode != 0:
                logger.error("Bewertung fehlgeschlagen (%s): %s", result.returncode, output)
                safe_notify("Bewertung konnte nicht erstellt werden.", type='negative')
            else:
                logger.info("Bewertung erfolgreich erstellt: %s", output)
                safe_notify("Bewertung erfolgreich erstellt.", type='positive')
            if self.grading_status_label:
                self.grading_status_label.set_text(output[-1000:])
            await self.on_grading_folder_selected({'path': str(self.selected_grading_folder)})
        except OSError as exc:
            logger.error("Generator konnte nicht gestartet werden: %s", exc)
            safe_notify(f"Generator konnte nicht gestartet werden: {exc}", type='negative')
        finally:
            if self.grading_create_button:
                self.grading_create_button.set_enabled(self.selected_grading_folder is not None)

    async def on_class_selected(self, event: Any) -> None:
        """Reagiert auf die Auswahl einer E-Mail-Klasse und befüllt Tabellen nicht-blockierend.

        Args:
            event (Any): Event-Objekt der Select-Komponente.
        """
        selected_val = _extract_event_text(event).strip()
        self.selected_class = selected_val or ""
        logger.info("E-Mail-Klasse in der GUI ausgewählt: %s", self.selected_class or "<leer>")

        if not self.selected_class:
            self._clear_all_tables()
            if self.status_label:
                self.status_label.set_text("Keine E-Mail-Klasse ausgewählt.")
            return

        if self.status_label:
            self.status_label.set_text(f"Lade Daten für E-Mail-Klasse '{self.selected_class}'...")

        # 1. Tab 1: Letzte Mails der Klasse
        recent_inbox, recent_sent = await run.io_bound(
            GUITools.engine().get_recent_emails_for_class,
            self.selected_class,
            RECENT_CLASS_EMAIL_LIMIT
        )

        if self.recent_inbox_table:
            self.recent_inbox_table.rows = [
                {
                    'date': str(m.get('date', ''))[:10],
                    'from': m.get('from_name') or m.get('from', ''),
                    'subject': m.get('subject', '(Kein Betreff)'),
                    'assignment': 'Zweitlabel' if m.get('class_match_type') == 'secondary' else 'Primär',
                    'path': m.get('path', '')
                }
                for m in recent_inbox
            ]
            self.recent_inbox_table.update()

        if self.recent_sent_table:
            self.recent_sent_table.rows = [
                {
                    'date': str(m.get('date', ''))[:10],
                    'from': m.get('from_name') or m.get('from', ''),
                    'subject': m.get('subject', '(Kein Betreff)'),
                    'assignment': 'Zweitlabel' if m.get('class_match_type') == 'secondary' else 'Primär',
                    'path': m.get('path', '')
                }
                for m in recent_sent
            ]
            self.recent_sent_table.update()

        # 2. Tab 2: Adressliste der Klasse
        addresses = await run.io_bound(
            GUITools.engine().get_addresses_for_class,
            self.selected_class
        )

        if self.addresses_table:
            self.addresses_table.rows = [
                {
                    'name': a.get('name') or '(Unbekannt)',
                    'email': a.get('email', ''),
                    'count': a.get('count', 0)
                }
                for a in addresses
            ]
            self.addresses_table.update()

        # Tab 2 Person-Daten initial leeren, bis eine Person angeklickt wird
        self.selected_address = ""
        if self.person_inbox_table:
            self.person_inbox_table.rows = []
            self.person_inbox_table.update()
        if self.person_sent_table:
            self.person_sent_table.rows = []
            self.person_sent_table.update()
        if self.archive_search_table:
            self.archive_search_table.rows = []
            self.archive_search_table.update()
        if self.archive_search_root_label:
            self.archive_search_root_label.set_text(
                "Archivpfad: Bitte oben eine E-Mail-Klasse auswählen."
            )
        if self.archive_search_results_label:
            self.archive_search_results_label.set_text(
                "Noch keine Archivsuche ausgeführt."
            )
        if self.archive_viewer_title:
            self.archive_viewer_title.set_text("Rechercheergebnis")
        if self.archive_viewer_meta:
            self.archive_viewer_meta.set_content("")
        if self.archive_viewer_content:
            self.archive_viewer_content.set_content("")
        if self.archive_open_folder_btn:
            self.archive_open_folder_btn.set_visibility(False)
        self.selected_archive_root = ""
        if self.tab_person_inbox:
            self.tab_person_inbox._props['label'] = '📥 Posteingang'
            self.tab_person_inbox.update()
        if self.tab_person_sent:
            self.tab_person_sent._props['label'] = '📤 Gesendet'
            self.tab_person_sent.update()
        if self.steckbrief_markdown:
            self.steckbrief_markdown.set_content(
                "Wähle oben eine Person aus der Adressliste aus."
            )
        if self.steckbrief_btn:
            self.steckbrief_btn.set_visibility(False)
        if self.tab2_viewer_meta:
            self.tab2_viewer_meta.set_content("")
        if self.tab2_viewer_body:
            self.tab2_viewer_body.set_content("")
        if self.tab2_btn_outlook:
            self.tab2_btn_outlook.set_visibility(False)
        if self.tab2_btn_explorer:
            self.tab2_btn_explorer.set_visibility(False)

        # Tab 4 zeigt immer exakt den konfigurierten Archivpfad der Auswahl.
        class_paths = await run.io_bound(get_class_paths)
        selected_archive_path = class_paths.get(self.selected_class, "")
        if self.archive_search_root_label:
            if selected_archive_path:
                self.archive_search_root_label.set_text(
                    f"Archivpfad (exklusive Suchwurzel): {selected_archive_path}"
                )
            else:
                self.archive_search_root_label.set_text(
                    "Archivpfad: Für diese Klasse ist kein Pfad in classifier_paths.yaml konfiguriert."
                )
        if self.archive_search_table:
            self.archive_search_table.rows = []
            self.archive_search_table.update()
        if self.archive_search_results_label:
            self.archive_search_results_label.set_text(
                "Noch keine Archivsuche für diese Klasse ausgeführt."
            )
        if self.archive_viewer_title:
            self.archive_viewer_title.set_text("Rechercheergebnis")
        if self.archive_viewer_meta:
            self.archive_viewer_meta.set_content("")
        if self.archive_viewer_content:
            self.archive_viewer_content.set_content("")
        if self.archive_open_folder_btn:
            self.archive_open_folder_btn.set_visibility(False)
        self.selected_archive_root = ""

        status_msg = (
            f"Klasse '{self.selected_class}': {len(addresses)} Personen, "
            f"{len(recent_inbox)} Inbox-Mails, {len(recent_sent)} Sent-Mails geladen."
        )
        if self.status_label:
            self.status_label.set_text(status_msg)
        safe_notify(status_msg, type='info', position='bottom-right')

    async def on_address_selected(self, row_data: Dict[str, Any]) -> None:
        """Wird aufgerufen, wenn eine Person in der Adressliste angeklickt wird.

        Args:
            row_data (Dict[str, Any]): Zeilendaten der ausgewählten Person.
        """
        email_addr = row_data.get('email', '')
        logger.info("Kontakt in der GUI ausgewählt: %s", email_addr or "<leer>")
        self.selected_address = email_addr

        if not email_addr:
            return

        if self.status_label:
            self.status_label.set_text(f"Lade Details & E-Mails für: {email_addr}...")

        # 1. Steckbrief prüfen
        profiler = GUITools.profiler()
        profile_file = profiler.storage_path / f"{email_addr}.md"
        if not profile_file.exists():
            profile_file = Path("Steckbriefe") / f"{email_addr}.md"

        if profile_file.exists() and profile_file.stat().st_size > 0:
            try:
                content = profile_file.read_text(encoding="utf-8", errors="replace")
                if self.steckbrief_markdown:
                    self.steckbrief_markdown.set_content(format_steckbrief_markdown(content))
                if self.steckbrief_btn:
                    self.steckbrief_btn.set_visibility(False)
            except Exception as e:
                if self.steckbrief_markdown:
                    self.steckbrief_markdown.set_content(f"Fehler beim Laden des Steckbriefs: {e}")
                if self.steckbrief_btn:
                    self.steckbrief_btn.set_visibility(True)
        else:
            if self.steckbrief_markdown:
                self.steckbrief_markdown.set_content(
                    f"### Kein Steckbrief vorhanden\nFür **{email_addr}** existiert noch kein Steckbrief."
                )
            if self.steckbrief_btn:
                self.steckbrief_btn.set_text("Steckbrief generieren")
                self.steckbrief_btn.set_visibility(True)

        # 2. Mails dieser Person laden
        inbox_mails, sent_mails = await run.io_bound(
            GUITools.engine().get_emails_for_class_and_address,
            self.selected_class,
            email_addr
        )

        if self.person_inbox_table:
            self.person_inbox_table.rows = [
                {
                    'date': str(m.get('date', ''))[:10],
                    'subject': m.get('subject', '(Kein Betreff)'),
                    'assignment': 'Zweitlabel' if m.get('class_match_type') == 'secondary' else 'Primär',
                    'path': m.get('path', '')
                }
                for m in inbox_mails
            ]
            self.person_inbox_table.update()

        if self.person_sent_table:
            self.person_sent_table.rows = [
                {
                    'date': str(m.get('date', ''))[:10],
                    'subject': m.get('subject', '(Kein Betreff)'),
                    'assignment': 'Zweitlabel' if m.get('class_match_type') == 'secondary' else 'Primär',
                    'path': m.get('path', '')
                }
                for m in sent_mails
            ]
            self.person_sent_table.update()

        if self.tab_person_inbox:
            self.tab_person_inbox._props['label'] = f"📥 Posteingang ({len(inbox_mails)})"
            self.tab_person_inbox.update()
        if self.tab_person_sent:
            self.tab_person_sent._props['label'] = f"📤 Gesendet ({len(sent_mails)})"
            self.tab_person_sent.update()

        if self.status_label:
            self.status_label.set_text(
                f"Person '{email_addr}': {len(inbox_mails)} Inbox- und {len(sent_mails)} Sent-Mails."
            )

    async def generate_steckbrief(self) -> None:
        """Erzeugt im Hintergrund einen Steckbrief für die in Tab 2 gewählte Person."""
        if not self.selected_address:
            safe_notify("Keine Person ausgewählt!", type='warning')
            return

        if self.steckbrief_spinner:
            self.steckbrief_spinner.classes(remove='hidden')
        if self.steckbrief_btn:
            self.steckbrief_btn.disable()
        if self.status_label:
            self.status_label.set_text(f"Generiere Steckbrief für {self.selected_address} mit LLM...")

        try:
            profile_content = await run.io_bound(
                GUITools.profiler().generate_profile,
                self.selected_address,
                True
            )
            if profile_content:
                if self.steckbrief_markdown:
                    self.steckbrief_markdown.set_content(format_steckbrief_markdown(profile_content))
                if self.steckbrief_btn:
                    self.steckbrief_btn.set_visibility(False)
                safe_notify(f"Steckbrief für {self.selected_address} erfolgreich erstellt!", type='positive')
            else:
                if self.steckbrief_markdown:
                    self.steckbrief_markdown.set_content(
                        f"Fehler: Für **{self.selected_address}** konnte kein Steckbrief erzeugt werden."
                    )
                if self.steckbrief_btn:
                    self.steckbrief_btn.set_text("Erneut versuchen")
                    self.steckbrief_btn.enable()
        except Exception as exc:
            logger.exception("Fehler bei Steckbrief-Generierung: %s", exc)
            if self.steckbrief_markdown:
                self.steckbrief_markdown.set_content(f"Fehler: {exc}")
            if self.steckbrief_btn:
                self.steckbrief_btn.enable()
        finally:
            if self.steckbrief_spinner:
                self.steckbrief_spinner.classes(add='hidden')
            if self.status_label:
                self.status_label.set_text("Bereit.")

    # -------------------------------------------------------------
    # TAB 3 METHODEN: E-Mail Schnellsuche
    # -------------------------------------------------------------
    async def on_search_input_change(self, event: Any) -> None:
        """Aktualisiert dynamisch die Suchvorschläge beim Tippen.

        Args:
            event (Any): Event oder String des Suchbegriffs.
        """
        query = _extract_event_text(event).strip()
        if not self.search_suggestions_select:
            return

        if len(query) >= 2:
            suggestions = await run.io_bound(GUITools.engine().get_suggestions, query)
            option_list = list(suggestions)[:20]
        else:
            option_list = []

        # NiceGUI ui.select: Optionen direkt per _props aktualisieren,
        # da die options-Zuweisung allein nicht immer ein Re-Render auslöst.
        self.search_suggestions_select.options = option_list
        self.search_suggestions_select._props['options'] = option_list
        self.search_suggestions_select.update()
        logger.debug(f"Suchvorschläge aktualisiert: {len(option_list)} Einträge für '{query}'")

    async def on_suggestion_selected(self, event: Any) -> None:
        """Übernimmt den ausgewählten Vorschlag in das Suchfeld und startet die Suche.

        Args:
            event (Any): Event der Select-Komponente.
        """
        val = _extract_event_text(event).strip()
        if val and self.search_input:
            self.search_input.value = val
            await self.perform_search()

    async def perform_search(self) -> None:
        """Führt die E-Mail-Suche asynchron über die EmailSearchEngine aus."""
        query_value = self.search_input.value if self.search_input else ""
        query = _extract_event_text(query_value).strip()
        if not query:
            safe_notify("Bitte einen Suchbegriff eingeben.", type='warning')
            return

        if self.status_label:
            self.status_label.set_text(f"Suche nach '{query}'...")

        search_engine = GUITools.engine()
        results = await run.io_bound(search_engine.search, query)

        inbox_rows = []
        sent_rows = []
        for res in results:
            path = res.get('path', '')
            email_class = res.get('email_class', '')
            if not email_class and path:
                email_class = search_engine.determine_email_class(Path(path))
            row = {
                'date': str(res.get('date', ''))[:10],
                'from': res.get('from_name') or res.get('from', ''),
                'subject': res.get('subject', '(Kein Betreff)'),
                'path': path,
                'email_class': email_class,
            }
            if res.get('folder') == 'SentItems':
                sent_rows.append(row)
            else:
                inbox_rows.append(row)

        if self.search_inbox_table:
            self.search_inbox_table.rows = inbox_rows
            self.search_inbox_table.update()
        if self.search_sent_table:
            self.search_sent_table.rows = sent_rows
            self.search_sent_table.update()

        if self.tab3_inbox_label:
            self.tab3_inbox_label.set_text(f"📥 Posteingang (Inbox) — {len(inbox_rows)} Treffer")
        if self.tab3_sent_label:
            self.tab3_sent_label.set_text(f"📤 Gesendete Elemente (SentItems) — {len(sent_rows)} Treffer")

        msg = f"Suche nach '{query}': {len(inbox_rows)} Inbox- und {len(sent_rows)} Sent-Mails gefunden."
        if self.status_label:
            self.status_label.set_text(msg)
        safe_notify(msg, type='info', position='bottom-right')

    # -------------------------------------------------------------
    # TAB 4 METHODEN: Themensuche ausschließlich im E-Mail-Archiv
    # -------------------------------------------------------------
    async def perform_archive_search(self) -> None:
        """Recherchiert mit Skill und Ollama nur im Archiv der ausgewählten Klasse."""
        query_value = self.archive_search_input.value if self.archive_search_input else ""
        query = _extract_event_text(query_value).strip()
        if not self.selected_class:
            safe_notify("Bitte zuerst oben eine E-Mail-Klasse auswählen.", type='warning')
            return
        if not query:
            safe_notify("Bitte ein Thema für die Archivsuche eingeben.", type='warning')
            return

        class_paths = await run.io_bound(get_class_paths)
        configured_path = class_paths.get(self.selected_class)
        if not configured_path:
            safe_notify(
                f"Für die Klasse '{self.selected_class}' ist kein Archivpfad konfiguriert.",
                type='warning',
            )
            return

        archive_root = Path(configured_path)
        if not archive_root.exists() or not archive_root.is_dir():
            message = f"Der konfigurierte Archivpfad existiert nicht: {archive_root}"
            logger.warning(message)
            if self.status_label:
                self.status_label.set_text(message)
            safe_notify(message, type='negative')
            return

        if self.status_label:
            self.status_label.set_text(
                f"Ollama recherchiert mit dem OpenCode-Skill nur in '{archive_root}' ..."
            )
        if self.archive_search_results_label:
            self.archive_search_results_label.set_text(
                "Skill wird geladen; Ollama prüft Zusammenfassungen und relevante Originalmails ..."
            )
        try:
            research_engine = EmailArchiveOllamaResearch()
            research_result = await run.io_bound(
                research_engine.research,
                archive_root,
                query,
            )
        except Exception as error:
            logger.error("Skill-gesteuerte Ollama-Archivsuche fehlgeschlagen: %s", error, exc_info=True)
            message = f"Archiv-Recherche fehlgeschlagen: {error}"
            if self.status_label:
                self.status_label.set_text(message)
            if self.archive_search_results_label:
                self.archive_search_results_label.set_text(message)
            safe_notify(message, type='negative')
            return

        results = research_result.get("emails", [])
        rows = [
            {
                'relevance': result.get('relevance', 0),
                'date': str(result.get('date', ''))[:16],
                'from': result.get('from_name') or result.get('from', ''),
                'subject': result.get('subject', '(Kein Betreff)'),
                'reason': result.get('reason', ''),
                'relative_path': result.get('relative_path', ''),
                'path': result.get('path', ''),
            }
            for result in results
        ]
        if self.archive_search_table:
            self.archive_search_table.rows = rows
            self.archive_search_table.update()
        if self.archive_search_results_label:
            self.archive_search_results_label.set_text(
                f"{len(rows)} relevante Originalmails — Modell: {research_result.get('model', 'Ollama')}"
            )
        if self.archive_viewer_title:
            self.archive_viewer_title.set_text(f"Recherchebericht: {query}")
        if self.archive_viewer_meta:
            self.archive_viewer_meta.set_content(
                f"**Archiv:** `{research_result.get('archive_root', archive_root)}`  \n"
                f"**OpenCode-Skill:** `{research_result.get('skill_path', '')}`  \n"
                f"**Lokales Ollama-Modell:** `{research_result.get('model', '')}`  \n"
                "**Abgrenzung:** keine Trainings-/Testdaten"
            )
        if self.archive_viewer_content:
            self.archive_viewer_content.set_content(
                research_result.get('report', 'Kein Bericht erzeugt.')
            )
        if self.archive_open_folder_btn:
            self.selected_archive_root = str(archive_root)
            self.archive_open_folder_btn.set_visibility(True)

        message = (
            f"Archiv-Themensuche '{query}': {len(rows)} Treffer. "
            "Trainings- und Testdaten wurden nicht durchsucht."
        )
        if self.status_label:
            self.status_label.set_text(message)
        safe_notify(message, type='info', position='bottom-right')

    def trigger_open_archive_markdown_folder(self) -> None:
        """Öffnet den aktuell recherchierten E-Mail-Archivordner."""
        if not self.selected_archive_root:
            safe_notify("Kein E-Mail-Archiv ausgewählt.", type='warning')
            return
        result = open_in_explorer(self.selected_archive_root)
        if self.status_label:
            self.status_label.set_text(result)
        safe_notify(result, type='info')

    # -------------------------------------------------------------
    # TAB 5 METHODEN: Wochen-Termine & Sofort-Steckbrief
    # -------------------------------------------------------------
    async def load_appointments(self) -> None:
        """Lädt die Termine aus appointments.md und befüllt die Tabelle."""
        logger.info("Lade Wochen-Termine für die GUI.")
        if self.status_label:
            self.status_label.set_text("Lade Wochen-Termine aus appointments.md...")
        appointments = await run.io_bound(parse_appointments)
        participantless_appointments = [
            appointment for appointment in appointments
            if not str(appointment.get("participant", "")).strip()
        ]
        logger.info(
            "Terminprüfung: %d Termine geladen, davon %d ohne Teilnehmer. "
            "Starte systematische Teilnehmeranalyse.",
            len(appointments),
            len(participantless_appointments),
        )
        for appointment in participantless_appointments:
            self._start_participant_suggestion_analysis(appointment)
        if self.appointments_table:
            self.appointments_table.rows = appointments
            self.appointments_table.update()
        msg = f"{len(appointments)} Termine geladen."
        if self.status_label:
            self.status_label.set_text(msg)
        safe_notify(msg, type='info', position='bottom-right')

    async def on_appointment_selected(self, row_data: Dict[str, Any]) -> None:
        """Wird aufgerufen, wenn ein Termin angeklickt wird.

        Zeigt vorhandene Steckbriefe und Ordner-Zusammenfassungen SOFORT an,
        ohne auf das LLM zu warten, und startet erst danach die
        asynchrone Hintergrund-Aktualisierung.

        Args:
            row_data (Dict[str, Any]): Die Zeilendaten des ausgewählten Termins.
        """
        self.selected_appointment = row_data
        subject = row_data.get('subject', '')
        participant_text = row_data.get('participant', '')
        logger.info(
            "Termin in der GUI ausgewählt: Betreff=%r, Teilnehmer=%r",
            subject,
            participant_text,
        )
        self.app_participants = parse_appointment_participants(participant_text)
        if not self.app_participants and participant_text:
            self.app_participants = [{
                "key": "participant-0",
                "label": participant_text,
                "email": extract_email(participant_text) or "",
                "raw": participant_text,
                "lastname": extract_lastname(participant_text),
            }]

        if self.status_label:
            self.status_label.set_text(f"Termin ausgewählt: {subject} ({participant_text})")

        if self.app_participant_select:
            options = {participant["key"]: participant["label"] for participant in self.app_participants}
            self.app_participant_select.options = options
            self.app_participant_select.value = self.app_participants[0]["key"] if self.app_participants else None
            self.app_participant_select.set_visibility(len(self.app_participants) > 1)
            self.app_participant_select.update()

        if not self.app_participants:
            await self._show_appointment_participant({"email": "", "raw": participant_text, "lastname": "Unknown", "label": "—"})
            self._start_participant_suggestion_analysis(row_data)
            return

        await self._show_appointment_participant(self.app_participants[0])

    def _start_participant_suggestion_analysis(self, appointment: Dict[str, Any]) -> None:
        """Startet die niedrig priorisierte Analyse eines teilnehmerlosen Termins.

        Args:
            appointment: Aktuell geöffneter Termin.

        Returns:
            None.
        """
        logger.info(
            "Teilnehmeranalyse angefordert: Termin=%r, Start=%r, E-Mail-Klasse=%r",
            appointment.get("subject", ""),
            appointment.get("start", ""),
            appointment.get("email_class", ""),
        )
        stored = self.app_suggestion_store.get(appointment)
        if stored is not None:
            logger.info(
                "Teilnehmeranalyse bereits vorhanden: Termin=%r, %d Vorschläge, Analyse=%s",
                appointment.get("subject", ""),
                len(stored.get("suggestions", [])),
                stored.get("analyzed_at", "unbekannt"),
            )
            self.app_suggestions = stored.get("suggestions", [])
            self._render_participant_suggestions(stored.get("added", []))
            return
        if self.app_suggestion_status:
            self.app_suggestion_status.set_text("Analyse läuft mit niedriger Priorität im Hintergrund …")
        asyncio.create_task(self._analyze_participant_suggestions_background(appointment))

    async def _analyze_participant_suggestions_background(self, appointment: Dict[str, Any]) -> None:
        """Sucht verzögert in höchstens einen Monat alten Mails der Terminklasse.

        Args:
            appointment: Zu analysierender Termin.

        Returns:
            None.
        """
        logger.info(
            "Teilnehmeranalyse gestartet: Termin=%r; Suche in aktuellen Mails der letzten 31 Tage.",
            appointment.get("subject", ""),
        )
        await asyncio.sleep(1)
        email_class = appointment.get("email_class") or self.app_class_name
        class_paths = await run.io_bound(get_class_paths)
        class_path = class_paths.get(str(email_class))
        suggestions: List[Dict[str, Any]] = []
        if class_path:
            logger.info(
                "Teilnehmeranalyse durchsucht Klassenordner: Termin=%r, Klasse=%r, Pfad=%s",
                appointment.get("subject", ""),
                email_class,
                class_path,
            )
            try:
                suggestions = await run.io_bound(
                    find_participant_suggestions,
                    appointment,
                    Path(class_path),
                    GUITools.parser(),
                )
            except Exception:
                logger.exception(
                    "Teilnehmeranalyse fehlgeschlagen: Termin=%r, Klasse=%r, Pfad=%s",
                    appointment.get("subject", ""),
                    email_class,
                    class_path,
                )
                raise
        else:
            logger.warning(
                "Teilnehmeranalyse konnte keinen Klassenordner ermitteln: Termin=%r, Klasse=%r",
                appointment.get("subject", ""),
                email_class,
            )
        await run.io_bound(self.app_suggestion_store.save_analysis, appointment, suggestions)
        logger.info(
            "Teilnehmeranalyse abgeschlossen: Termin=%r, %d potenzielle Teilnehmer gefunden.",
            appointment.get("subject", ""),
            len(suggestions),
        )
        if self.selected_appointment is not appointment:
            return
        self.app_suggestions = suggestions
        self._render_participant_suggestions([])

    def _render_participant_suggestions(self, added: List[Dict[str, Any]]) -> None:
        """Rendert Vorschläge samt Evidenz und Hinzufügen-Schaltfläche.

        Args:
            added: Bereits zum Termin hinzugefügte Personen.

        Returns:
            None.
        """
        if not self.app_suggestion_container:
            return
        self.app_suggestion_container.clear()
        added_emails = {str(item.get("email", "")).casefold() for item in added}
        if self.app_suggestion_status:
            self.app_suggestion_status.set_text(
                f"{len(self.app_suggestions)} passende Person(en) aus aktuellen Mails gefunden."
            )
        with self.app_suggestion_container:
            if not self.app_suggestions:
                ui.label('Keine ausreichend passende Person gefunden.').classes('text-xs text-slate-500')
            for suggestion in self.app_suggestions:
                terms = ", ".join(suggestion.get("matched_terms", []))
                with ui.row().classes('w-full items-center justify-between no-wrap'):
                    with ui.column().classes('gap-0'):
                        ui.label(f"{suggestion['name']} <{suggestion['email']}>").classes('text-sm font-semibold')
                        ui.label(f"Bezug in aktuellen Mails: {terms}").classes('text-xs text-slate-500')
                    button = ui.button(
                        'Zum Termin hinzufügen',
                        icon='person_add',
                        on_click=lambda item=suggestion: self.add_suggested_participant(item),
                    ).props('dense outline color=primary').classes('text-xs')
                    if suggestion["email"].casefold() in added_emails:
                        button.set_text('Hinzugefügt')
                        button.disable()

    async def add_suggested_participant(self, suggestion: Dict[str, Any]) -> None:
        """Fügt einen bestätigten Vorschlag dem Outlook-Termin hinzu.

        Args:
            suggestion: Vom Benutzer bestätigte Person.

        Returns:
            None.
        """
        if not self.selected_appointment:
            return
        success, message = await run.io_bound(
            add_outlook_appointment_participant,
            self.selected_appointment,
            suggestion["email"],
        )
        safe_notify(message, type='positive' if success else 'warning')
        if success:
            await run.io_bound(
                self.app_suggestion_store.mark_added,
                self.selected_appointment,
                suggestion,
            )
            record = self.app_suggestion_store.get(self.selected_appointment) or {}
            self._render_participant_suggestions(record.get("added", []))

    async def on_appointment_participant_changed(self, event: Any) -> None:
        """Wechselt im Termin-Tab zwischen mehreren eingeladenen Teilnehmern.

        Args:
            event (Any): NiceGUI-Event der Teilnehmerauswahl.
        """
        selected_key = _extract_event_text(event).strip()
        if not selected_key:
            return
        participant = next(
            (item for item in self.app_participants if item.get("key") == selected_key),
            None,
        )
        if participant:
            await self._show_appointment_participant(participant)

    async def _show_appointment_participant(self, participant_info: Dict[str, str]) -> None:
        """Lädt Steckbrief, Klassenordner, Personenordner und Summary für einen Teilnehmer.

        Args:
            participant_info (Dict[str, str]): Teilnehmerdaten aus ``parse_appointment_participants``.
        """
        subject = self.selected_appointment.get('subject', '') if self.selected_appointment else ""
        participant = participant_info.get("raw") or participant_info.get("label", "")
        email = participant_info.get("email") or extract_email(participant)
        lastname = participant_info.get("lastname") or extract_lastname(participant)
        self.app_participant_email = email or ""

        # 1. SOFORTIGE ANZEIGE DES VORHANDENEN STECKBRIEFS (ohne Wartezeit)
        existing_profile_content: Optional[str] = None
        if email:
            profiler = GUITools.profiler()
            candidate_paths = [
                profiler.storage_path / f"{email}.md",
                Path("Steckbriefe") / f"{email}.md",
                get_config().profiles_dir / f"{email}.md"
            ]
            for candidate in candidate_paths:
                if candidate.exists() and candidate.stat().st_size > 0:
                    try:
                        existing_profile_content = candidate.read_text(encoding="utf-8", errors="replace")
                        break
                    except Exception as exc:
                        logger.warning(f"Fehler beim Lesen des Steckbriefs {candidate}: {exc}")

        if existing_profile_content:
            if self.app_steckbrief_markdown:
                self.app_steckbrief_markdown.set_content(
                    format_steckbrief_markdown(existing_profile_content)
                )
            if self.app_steckbrief_status:
                self.app_steckbrief_status.set_text(
                    "Vorhandener Steckbrief sofort geladen. Prüfe im Hintergrund auf Aktualisierungen..."
                )
            if self.app_steckbrief_spinner:
                self.app_steckbrief_spinner.classes(remove='hidden')
            if self.app_steckbrief_refresh_btn:
                self.app_steckbrief_refresh_btn.set_visibility(True)
        elif email:
            if self.app_steckbrief_markdown:
                self.app_steckbrief_markdown.set_content(
                    f"### Kein lokaler Steckbrief vorhanden\nFür **{email}** existiert noch kein Steckbrief. Suche E-Mails und generiere Steckbrief im Hintergrund..."
                )
            if self.app_steckbrief_status:
                self.app_steckbrief_status.set_text("Generiere Steckbrief im Hintergrund...")
            if self.app_steckbrief_spinner:
                self.app_steckbrief_spinner.classes(remove='hidden')
            if self.app_steckbrief_refresh_btn:
                self.app_steckbrief_refresh_btn.set_visibility(True)
        else:
            if self.app_steckbrief_markdown:
                self.app_steckbrief_markdown.set_content(
                    f"### Kein Teilnehmer mit E-Mail-Adresse gefunden\nBetreff: {subject}\nTeilnehmer: {participant or '—'}"
                )
            if self.app_steckbrief_status:
                self.app_steckbrief_status.set_text("Keine Teilnehmer-E-Mail vorhanden.")
            if self.app_steckbrief_spinner:
                self.app_steckbrief_spinner.classes(add='hidden')
            if self.app_steckbrief_refresh_btn:
                self.app_steckbrief_refresh_btn.set_visibility(False)

        # 2. E-MAIL-KLASSE, KLASSENORDNER, STUDENTENORDNER & SUMMARY
        class_paths = await run.io_bound(get_class_paths)
        predicted_class = await run.io_bound(
            get_class_from_title,
            subject,
            class_paths,
            email,
            lastname,
        )
        cls, self.app_class_dir, student_dir = await run.io_bound(
            resolve_appointment_class_and_student_folder,
            predicted_class,
            class_paths,
            lastname,
        )
        self.app_class_name = cls

        if self.app_class_folder_label:
            if self.app_class_dir and self.app_class_dir.exists():
                self.app_class_folder_label.set_text(f"E-Mail-Klasse: {cls} — {self.app_class_dir}")
            else:
                self.app_class_folder_label.set_text(f"E-Mail-Klasse: {cls} — kein Klassenordner gefunden")
        if self.app_class_folder_btn:
            self.app_class_folder_btn.set_visibility(bool(self.app_class_dir and self.app_class_dir.exists()))
        if self.app_class_structure_markdown:
            structure_markdown = await run.io_bound(build_class_folder_structure_markdown, self.app_class_dir)
            self.app_class_structure_markdown.set_content(structure_markdown)

        self.app_student_dir = student_dir
        self._display_appointment_student_folder(student_dir)
        await self._load_appointment_participant_emails(cls, email)

        if email:
            asyncio.create_task(self._update_appointment_steckbrief_background(email))

    async def _load_appointment_participant_emails(self, email_class: str, email: Optional[str]) -> None:
        """Lädt die neuesten Inbox- und SentItems-Mails für den Termin-Gesprächspartner.

        Args:
            email_class (str): Aus dem Termin bestimmte E-Mail-Klasse.
            email (Optional[str]): E-Mail-Adresse des ausgewählten Gesprächspartners.
        """
        if not email_class or not email:
            inbox_mails: List[Dict[str, Any]] = []
            sent_mails: List[Dict[str, Any]] = []
        else:
            inbox_mails, sent_mails = await run.io_bound(
                GUITools.engine().get_emails_for_class_and_address,
                email_class,
                email,
            )
            inbox_mails = inbox_mails[:10]
            sent_mails = sent_mails[:10]

        if self.app_inbox_table:
            self.app_inbox_table.rows = [
                {
                    'date': str(mail.get('date', ''))[:10],
                    'from': mail.get('from_name') or mail.get('from', ''),
                    'subject': mail.get('subject', '(Kein Betreff)'),
                    'path': mail.get('path', ''),
                }
                for mail in inbox_mails
            ]
            self.app_inbox_table.update()
        if self.app_sent_table:
            self.app_sent_table.rows = [
                {
                    'date': str(mail.get('date', ''))[:10],
                    'from': mail.get('from_name') or mail.get('from', ''),
                    'subject': mail.get('subject', '(Kein Betreff)'),
                    'path': mail.get('path', ''),
                }
                for mail in sent_mails
            ]
            self.app_sent_table.update()

        if self.app_mail_inbox_tab:
            self.app_mail_inbox_tab._props['label'] = f"📥 Posteingang ({len(inbox_mails)})"
            self.app_mail_inbox_tab.update()
        if self.app_mail_sent_tab:
            self.app_mail_sent_tab._props['label'] = f"📤 Gesendet ({len(sent_mails)})"
            self.app_mail_sent_tab.update()
        if self.app_file_status:
            if email and email_class:
                self.app_file_status.set_text(
                    f"Zeige die 10 neuesten Mails für {email} in Klasse '{email_class}' je Richtung."
                )
            else:
                self.app_file_status.set_text("Keine E-Mail-Adresse oder E-Mail-Klasse für diesen Termin gefunden.")

    def _display_appointment_student_folder(self, student_dir: Optional[Path]) -> None:
        """Aktualisiert Explorer-Buttons und Summary für den Personenordner.

        Args:
            student_dir (Optional[Path]): Gefundener Personen-/Studentenordner.
        """
        if student_dir and student_dir.exists():
            if self.app_student_folder_label:
                self.app_student_folder_label.set_text(str(student_dir))
            if self.app_btn_explorer:
                self.app_btn_explorer.set_visibility(True)
            if self.app_summary_open_btn:
                self.app_summary_open_btn.set_visibility(True)
            if self.app_summary_refresh_btn:
                self.app_summary_refresh_btn.set_visibility(True)

            summary_file = student_dir / ".emails_summary.md"
            if summary_file.exists() and summary_file.stat().st_size > 0:
                summary_content = summary_file.read_text(encoding="utf-8", errors="replace")
                summary_header = f"**Pfad:** {make_open_folder_link(student_dir)}\n\n"
                if self.app_summary_markdown:
                    self.app_summary_markdown.set_content(summary_header + summary_content)
            else:
                if self.app_summary_markdown:
                    self.app_summary_markdown.set_content(
                        f"**Pfad:** {make_open_folder_link(student_dir)}\n\n*(Keine .emails_summary.md im Ordner vorhanden)*"
                    )

        else:
            if self.app_student_folder_label:
                self.app_student_folder_label.set_text("Kein Studentenordner gefunden.")
            if self.app_btn_explorer:
                self.app_btn_explorer.set_visibility(False)
            if self.app_summary_open_btn:
                self.app_summary_open_btn.set_visibility(False)
            if self.app_summary_refresh_btn:
                self.app_summary_refresh_btn.set_visibility(False)
            if self.app_summary_markdown:
                self.app_summary_markdown.set_content("Kein Studentenordner gefunden.")
            if self.app_inbox_table:
                self.app_inbox_table.rows = []
                self.app_inbox_table.update()
            if self.app_sent_table:
                self.app_sent_table.rows = []
                self.app_sent_table.update()
            if self.app_mail_inbox_tab:
                self.app_mail_inbox_tab._props['label'] = '📥 Posteingang (0)'
                self.app_mail_inbox_tab.update()
            if self.app_mail_sent_tab:
                self.app_mail_sent_tab._props['label'] = '📤 Gesendet (0)'
                self.app_mail_sent_tab.update()

    async def _update_appointment_steckbrief_background(self, email: str) -> None:
        """Aktualisiert den Steckbrief im Hintergrund, ohne die Benutzeroberfläche zu blockieren.

        Args:
            email (str): Die E-Mail-Adresse des Gesprächspartners.
        """
        logger.info(f"Hintergrund-Aktualisierung des Steckbriefs für {email} gestartet...")
        try:
            profiler = GUITools.profiler()
            updated_content = await run.io_bound(profiler.update_profile, email)

            # Prüfen ob der Nutzer inzwischen einen anderen Termin gewählt hat
            if self.app_participant_email != email:
                logger.info(f"Hintergrund-Update für {email} beendet, aber Teilnehmer hat gewechselt.")
                return

            if updated_content:
                if self.app_steckbrief_markdown:
                    self.app_steckbrief_markdown.set_content(
                        format_steckbrief_markdown(updated_content)
                    )
                if self.app_steckbrief_status:
                    self.app_steckbrief_status.set_text("✅ Steckbrief ist auf dem neuesten Stand.")
                safe_notify(f"Steckbrief für {email} aktualisiert!", type='positive')
            else:
                if self.app_steckbrief_status:
                    self.app_steckbrief_status.set_text("✅ Steckbrief unverändert / aktuell.")
        except Exception as exc:
            logger.error(f"Fehler bei Hintergrund-Aktualisierung für {email}: {exc}")
            if self.app_participant_email == email and self.app_steckbrief_status:
                self.app_steckbrief_status.set_text(f"Hinweis: Aktualisierung nicht möglich ({exc})")
        finally:
            if self.app_participant_email == email and self.app_steckbrief_spinner:
                self.app_steckbrief_spinner.classes(add='hidden')

    async def trigger_manual_steckbrief_update(self) -> None:
        """Stößt die manuelle Aktualisierung des Steckbriefs für den aktuellen Termin an."""
        if not self.app_participant_email:
            safe_notify("Kein Teilnehmer mit E-Mail vorhanden.", type='warning')
            return
        if self.app_steckbrief_spinner:
            self.app_steckbrief_spinner.classes(remove='hidden')
        if self.app_steckbrief_status:
            self.app_steckbrief_status.set_text(f"Erzwinge Steckbrief-Generierung für {self.app_participant_email}...")

        try:
            profiler = GUITools.profiler()
            content = await run.io_bound(profiler.generate_profile, self.app_participant_email, True)
            if content:
                if self.app_steckbrief_markdown:
                    self.app_steckbrief_markdown.set_content(
                        format_steckbrief_markdown(content)
                    )
                if self.app_steckbrief_status:
                    self.app_steckbrief_status.set_text("✅ Steckbrief erfolgreich neu generiert.")
                safe_notify("Steckbrief neu generiert!", type='positive')
            else:
                if self.app_steckbrief_status:
                    self.app_steckbrief_status.set_text("Konnte keinen Steckbrief erzeugen.")
        except Exception as exc:
            logger.exception("Fehler bei manueller Steckbrief-Generierung: %s", exc)
            if self.app_steckbrief_status:
                self.app_steckbrief_status.set_text(f"Fehler: {exc}")
        finally:
            if self.app_steckbrief_spinner:
                self.app_steckbrief_spinner.classes(add='hidden')

    async def trigger_summary_update(self) -> None:
        """Aktualisiert die Ordner-Zusammenfassung (.emails_summary.md) mittels LLM."""
        if not self.app_student_dir or not self.app_student_dir.exists():
            safe_notify("Kein gültiger Studentenordner vorhanden.", type='warning')
            return

        summarizer = GUITools.summarizer()
        if not summarizer:
            safe_notify("Summarizer ist nicht verfügbar.", type='warning')
            return

        if self.status_label:
            self.status_label.set_text("Erstelle neue Ordner-Zusammenfassung mit LLM...")
        try:
            email_files = list(self.app_student_dir.rglob("*.msg")) + list(self.app_student_dir.rglob("*.eml"))
            dated_emails = []
            parser = GUITools.parser()
            for f in email_files:
                try:
                    dated_emails.append((parser.get_email_date(f), f))
                except Exception:
                    dated_emails.append((datetime.min, f))
            dated_emails.sort(key=lambda x: x[0])

            conversation_content = ""
            for d, f in dated_emails:
                parsed = parser.parse(f)
                if parsed:
                    conversation_content += f"\n--- EMAIL VOM {d} ---\n{parsed}\n"

            new_summary = await run.io_bound(
                summarizer.summarize_email_conversation,
                self.app_student_dir.name,
                conversation_content
            )
            if new_summary:
                summary_file = self.app_student_dir / ".emails_summary.md"
                summary_file.write_text(new_summary, encoding="utf-8")
                if self.app_summary_markdown:
                    summary_header = f"**Pfad:** {make_open_folder_link(self.app_student_dir)}\n\n"
                    self.app_summary_markdown.set_content(summary_header + new_summary)
                safe_notify("Ordner-Zusammenfassung erfolgreich aktualisiert!", type='positive')
                if self.status_label:
                    self.status_label.set_text("Ordner-Zusammenfassung aktualisiert.")
        except Exception as exc:
            logger.exception("Fehler beim Aktualisieren der Zusammenfassung: %s", exc)
            safe_notify(f"Fehler bei Zusammenfassung: {exc}", type='negative')
        finally:
            if self.status_label:
                self.status_label.set_text("Bereit.")

    def trigger_open_student_folder(self) -> None:
        """Öffnet den Studentenordner im Dateimanager."""
        if not self.app_student_dir:
            safe_notify("Kein Ordner vorhanden.", type='warning')
            return
        result = open_in_explorer(str(self.app_student_dir))
        if self.status_label:
            self.status_label.set_text(result)
        safe_notify(result, type='info')

    def trigger_open_class_folder(self) -> None:
        """Öffnet den erkannten E-Mail-Klassenordner im Dateimanager."""
        if not self.app_class_dir:
            safe_notify("Kein Klassenordner vorhanden.", type='warning')
            return
        result = open_in_explorer(str(self.app_class_dir))
        if self.status_label:
            self.status_label.set_text(result)
        safe_notify(result, type='info')

    def on_appointment_email_clicked(self, row_data: Dict[str, Any]) -> None:
        """Öffnet eine ausgewählte Termin-Kontext-Mail in Outlook bzw. der Standardanwendung.

        Args:
            row_data (Dict[str, Any]): Zeilendaten der E-Mail.
        """
        path_str = row_data.get('path', '')
        if not path_str:
            return
        self.selected_email_path = path_str
        res = open_in_outlook(path_str)
        if self.app_file_status:
            self.app_file_status.set_text(res)
        safe_notify(res, type='info')

    # -------------------------------------------------------------
    # ALLGEMEINE DETAIL- & ÖFFNEN-METHODEN
    # -------------------------------------------------------------
    async def display_email_details(self, row_data: Dict[str, Any], tab: int) -> None:
        """Lädt und zeigt die E-Mail-Details asynchron im entsprechenden Viewer.

        Args:
            row_data (Dict[str, Any]): Zeilendaten der Mail.
            tab (int): 1 für Tab 1, 2 für Tab 2, 3 für Tab 3.
        """
        path_str = row_data.get('path', '')
        if not path_str:
            return

        self.selected_email_path = path_str
        if self.status_label:
            self.status_label.set_text(f"Lade E-Mail: {Path(path_str).name}...")

        try:
            details = await run.io_bound(
                GUITools.parser().get_email_details,
                Path(path_str)
            )

            subject = details.get('subject', '(Kein Betreff)')
            from_name = details.get('from_name', '')
            from_email = details.get('from_email', '')
            date_str = str(details.get('date', ''))
            body = details.get('body', '*(Kein Textkörper)*')

            to_list = details.get('to', [])
            to_formatted = []
            for t in to_list:
                if isinstance(t, dict):
                    to_formatted.append(f"{t.get('name', '')} <{t.get('email', '')}>".strip())
                else:
                    to_formatted.append(str(t))

            meta_md = (
                f"**Von:** {from_name} &lt;{from_email}&gt;  \n"
                f"**An:** {', '.join(to_formatted) if to_formatted else '—'}  \n"
                f"**Datum:** {date_str}  \n"
                f"**Betreff:** {subject}  \n"
                f"**Datei:** `{Path(path_str).name}`"
            )

            if tab == 1:
                if self.tab1_viewer_title:
                    self.tab1_viewer_title.set_text(subject)
                if self.tab1_viewer_meta:
                    self.tab1_viewer_meta.set_content(meta_md)
                if self.tab1_viewer_body:
                    self.tab1_viewer_body.set_content(body)
                if self.tab1_btn_outlook:
                    self.tab1_btn_outlook.set_visibility(True)
                if self.tab1_btn_explorer:
                    self.tab1_btn_explorer.set_visibility(True)
            elif tab == 2:
                if self.tab2_viewer_meta:
                    self.tab2_viewer_meta.set_content(meta_md)
                if self.tab2_viewer_body:
                    self.tab2_viewer_body.set_content(body)
                if self.tab2_btn_outlook:
                    self.tab2_btn_outlook.set_visibility(True)
                if self.tab2_btn_explorer:
                    self.tab2_btn_explorer.set_visibility(True)
            elif tab == 3:
                email_class = row_data.get('email_class', '')
                if not email_class:
                    email_class = GUITools.engine().determine_email_class(Path(path_str))
                if self.tab3_viewer_title:
                    self.tab3_viewer_title.set_text(subject)
                if self.tab3_viewer_meta:
                    self.tab3_viewer_meta.set_content(meta_md)
                if self.tab3_viewer_body:
                    self.tab3_viewer_body.set_content(body)
                if self.tab3_class_label:
                    self.tab3_class_label.set_text(f"E-Mail-Klasse: {email_class}")
                    self.tab3_class_label.set_visibility(True)
                if self.tab3_btn_outlook:
                    self.tab3_btn_outlook.set_visibility(True)
                if self.tab3_btn_explorer:
                    self.tab3_btn_explorer.set_visibility(True)
            elif tab == 4:
                if self.archive_viewer_title:
                    self.archive_viewer_title.set_text(subject)
                if self.archive_viewer_meta:
                    relevance = row_data.get('relevance', '—')
                    reason = row_data.get('reason', '—')
                    relative_path = row_data.get('relative_path', Path(path_str).name)
                    self.archive_viewer_meta.set_content(
                        f"{meta_md}  \n"
                        f"**Relativer Archivpfad:** `{relative_path}`  \n"
                        f"**Ollama-Relevanz:** {relevance}  \n"
                        f"**Begründung:** {reason}"
                    )
                if self.archive_viewer_content:
                    self.archive_viewer_content.set_content(body)

            if self.status_label:
                self.status_label.set_text(f"E-Mail geladen: {Path(path_str).name}")
        except Exception as exc:
            logger.exception("Fehler beim Parsen der E-Mail %s: %s", path_str, exc)
            err_text = f"Fehler beim Laden: {exc}"
            if tab == 1 and self.tab1_viewer_body:
                self.tab1_viewer_body.set_content(err_text)
            elif tab == 2 and self.tab2_viewer_body:
                self.tab2_viewer_body.set_content(err_text)
            elif tab == 3 and self.tab3_viewer_body:
                self.tab3_viewer_body.set_content(err_text)
            elif tab == 4 and self.archive_viewer_content:
                self.archive_viewer_content.set_content(err_text)

    def trigger_open_outlook(self, tab: int) -> None:
        """Öffnet die aktuell ausgewählte E-Mail in Outlook.

        Args:
            tab (int): Index des aufrufenden Tabs.
        """
        if not self.selected_email_path:
            safe_notify("Keine E-Mail ausgewählt!", type='warning')
            return
        result = open_in_outlook(self.selected_email_path)
        if self.status_label:
            self.status_label.set_text(result)
        safe_notify(result, type='info')

    def trigger_open_explorer(self, tab: int) -> None:
        """Öffnet den übergeordneten Ordner der E-Mail im Datei-Explorer.

        Args:
            tab (int): Index des aufrufenden Tabs.
        """
        if not self.selected_email_path:
            safe_notify("Keine E-Mail ausgewählt!", type='warning')
            return
        result = open_in_explorer(self.selected_email_path)
        if self.status_label:
            self.status_label.set_text(result)
        safe_notify(result, type='info')

    def _clear_all_tables(self) -> None:
        """Leert alle Tabellen und Textanzeigen bei leerer Klassenauswahl."""
        if self.recent_inbox_table:
            self.recent_inbox_table.rows = []
            self.recent_inbox_table.update()
        if self.recent_sent_table:
            self.recent_sent_table.rows = []
            self.recent_sent_table.update()
        if self.addresses_table:
            self.addresses_table.rows = []
            self.addresses_table.update()
        if self.person_inbox_table:
            self.person_inbox_table.rows = []
            self.person_inbox_table.update()
        if self.person_sent_table:
            self.person_sent_table.rows = []
            self.person_sent_table.update()
        if self.tab_person_inbox:
            self.tab_person_inbox._props['label'] = '📥 Posteingang'
            self.tab_person_inbox.update()
        if self.tab_person_sent:
            self.tab_person_sent._props['label'] = '📤 Gesendet'
            self.tab_person_sent.update()


def main() -> None:
    """Startet die NiceGUI-Applikation mit CLI-Parametern."""
    # Bei einem direkten Skriptstart enthält ``sys.path`` nur ``scripts/``.
    # Das Standard-Dashboard wird jedoch bewusst als ``scripts``-Modul geladen.
    project_root = str(Path(__file__).resolve().parents[1])
    if project_root not in sys.path:
        sys.path.insert(0, project_root)

    log_path = configure_gui_logging()
    install_gui_exception_logging()
    parser = argparse.ArgumentParser(description="NiceGUI E-Mail & Termin-Zentrale")
    parser.add_argument(
        "--native",
        action="store_true",
        help="Startet als natives Windows-Desktop-Fenster (via pywebview)"
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8080,
        help="Port für den lokalen Webserver (Standard: 8080)"
    )
    parser.add_argument(
        "--no-reload",
        action="store_true",
        help="Deaktiviert Auto-Reload (empfohlen für Production/Native)"
    )
    parser.add_argument(
        "--legacy",
        action="store_true",
        help="Startet die bisherige Detailansicht statt der zentralen Arbeitsoberfläche.",
    )
    args = parser.parse_args()

    if args.legacy:
        app_instance = EmailClassApp()
    else:
        from scripts.academic_memory_dashboard import AcademicMemoryDashboard

        app_instance = AcademicMemoryDashboard()
    if args.legacy:
        app_instance.build_ui()
        application_title = "Academic Memory — E-Mail-Suche"
    else:
        app_instance.build()
        application_title = "Academic Memory — Arbeitszentrale"

    logger.info(
        "Starte NiceGUI-Interface (native=%s, port=%s, reload=%s, Log=%s).",
        args.native,
        args.port,
        not args.no_reload,
        log_path,
    )

    try:
        ui.run(
            title=application_title,
            native=args.native,
            port=args.port,
            reload=not args.no_reload,
            window_size=(1400, 900) if args.native else None
        )
    except (KeyboardInterrupt, asyncio.CancelledError):
        logger.info("NiceGUI-Interface wurde durch Benutzerabbruch beendet.")
    except Exception:
        logger.exception("NiceGUI-Interface wurde durch einen unerwarteten Fehler beendet.")
        raise
    finally:
        logger.info("NiceGUI-Interface wurde beendet.")


if __name__ in {"__main__", "__mp_main__"}:
    main()
