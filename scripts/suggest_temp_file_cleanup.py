"""Schlägt temporäre Dateien in classifier_paths-Ordnern zur Bereinigung vor."""

import argparse
import os
import re
import zipfile
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterable

import yaml

LATEX_TEMP_SUFFIXES = (".log", ".aux", ".synctex.gz")
TEMP_NAME_PATTERN = re.compile(r"(temp|vorläufig|vorlaeufig|vorab|entwurf)", re.IGNORECASE)
ENTWURF_EXCLUSION_PATTERN = re.compile(r"(systementwurf|entwurfsmuster|objektentwurf)", re.IGNORECASE)
COLLOQUIUM_PATTERN = re.compile(r"^kolloquium.*\.(ics|md)$", re.IGNORECASE)
ASSESSMENT_PATTERN = re.compile(r"^bewertung.*\.md$", re.IGNORECASE)
UNNAMED_ATTACHMENT_PATTERN = re.compile(r"^unbenannte\s+anlage.*\.htm$", re.IGNORECASE)
GENERATED_MD_PATTERN = re.compile(r"^\..+\.md$", re.IGNORECASE)
SUMMARY_FILE_PATTERN = re.compile(r"^\..+_summary\.md$", re.IGNORECASE)
ORPHANED_FOLDER_SUMMARY_PATTERN = re.compile(r"^\.(?P<folder_name>.+)_summary\.md$", re.IGNORECASE)
EXTRACTED_EMAIL_PATTERN = re.compile(r"^(?P<email_name>\d{8}_\d{6}.+)_extracted\.md$", re.IGNORECASE)
FOLDER_SUMMARY_DEBUG_PATTERN = re.compile(
    r"^\.folder_summary_(?:combined|items)_debug\.txt$",
    re.IGNORECASE,
)
NON_FOLDER_SUMMARY_NAMES = {"emails", "inbox", "sentitems"}
DEFAULT_EXCLUSIONS_PATH = Path("config/suggest_temp_file_cleanup_exclusions.txt")
ARCHIVE_SUFFIXES = {
    ".7z",
    ".gz",
    ".rar",
    ".tar",
    ".tgz",
    ".zip",
    ".bz2",
    ".xz",
    ".tar.bz2",
    ".tar.gz",
    ".tar.xz",
}


@dataclass(frozen=True)
class DeletionCandidate:
    """Beschreibt eine potenziell löschbare Datei oder einen löschbaren Ordner.

    Args:
        path (Path): Pfad zur Datei bzw. zum Ordner.
        reason (str): Begründung für den Löschvorschlag.
        is_folder (bool): True, wenn der Ordner samt seiner generierten Dateien gelöscht werden soll.
    """

    path: Path
    reason: str
    is_folder: bool = False


@dataclass(frozen=True)
class ManualReviewHint:
    """Beschreibt einen nur manuell zu prüfenden Ordner.

    Args:
        archive_path (Path): Pfad zur gefundenen Archivdatei.
        folder_path (Path): Pfad zum mutmaßlich entpackten Ordner.
        reason (str): Begründung für den Hinweis.
    """

    archive_path: Path
    folder_path: Path
    reason: str


def load_classifier_roots(config_path: Path) -> list[Path]:
    """Lädt eindeutige, existierende Wurzelordner aus classifier_paths.yaml.

    Args:
        config_path (Path): Pfad zur classifier_paths.yaml.

    Returns:
        list[Path]: Sortierte Liste eindeutiger, existierender Ordner.
    """
    if not config_path.exists():
        raise FileNotFoundError(f"Konfigurationsdatei nicht gefunden: {config_path}")

    with open(config_path, "r", encoding="utf-8") as file_handle:
        raw_config = yaml.safe_load(file_handle) or {}

    class_paths = raw_config.get("class_paths", {})
    if not isinstance(class_paths, dict):
        raise ValueError(f"class_paths in {config_path} ist kein Dictionary.")

    existing_roots: dict[str, Path] = {}
    for raw_path in class_paths.values():
        if not raw_path:
            continue
        root_path = Path(str(raw_path)).expanduser()
        if not root_path.exists() or not root_path.is_dir():
            print(f"WARNUNG: Classifier-Pfad existiert nicht oder ist kein Ordner: {root_path}")
            continue
        resolved_path = root_path.resolve()
        existing_roots[_path_key(resolved_path)] = resolved_path

    return sorted(_remove_nested_roots(existing_roots.values()), key=lambda item: str(item).lower())


def _path_key(path: Path) -> str:
    """Erzeugt einen plattformabhängig normalisierten Schlüssel für einen Pfad.

    Args:
        path (Path): Zu normalisierender Pfad.

    Returns:
        str: Normalisierter Schlüssel.
    """
    path_text = str(path)
    if os.name == "nt":
        return path_text.lower()
    return path_text


def _remove_nested_roots(paths: Iterable[Path]) -> list[Path]:
    """Entfernt Unterordner, wenn bereits ein übergeordneter Root gescannt wird.

    Args:
        paths (Iterable[Path]): Kandidaten für Scan-Wurzelordner.

    Returns:
        list[Path]: Bereinigte Root-Liste ohne redundante Unterordner.
    """
    sorted_paths = sorted(paths, key=lambda item: len(item.parts))
    roots: list[Path] = []
    for candidate in sorted_paths:
        if any(_is_relative_to(candidate, existing_root) for existing_root in roots):
            continue
        roots.append(candidate)
    return roots


def _is_relative_to(path: Path, parent: Path) -> bool:
    """Prüft Python-3.10-kompatibel, ob path unterhalb von parent liegt.

    Args:
        path (Path): Zu prüfender Pfad.
        parent (Path): Möglicher übergeordneter Pfad.

    Returns:
        bool: True, wenn path gleich parent oder darunter liegt.
    """
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True


def scan_roots(roots: Iterable[Path], age_months: int, unnamed_attachment_kb: int) -> tuple[list[DeletionCandidate], list[ManualReviewHint]]:
    """Durchsucht Root-Ordner rekursiv nach Löschkandidaten und Prüfhilfen.

    Args:
        roots (Iterable[Path]): Zu durchsuchende Wurzelordner.
        age_months (int): Mindestalter in Monaten für Entwurfs-/Temp-Dateien.
        unnamed_attachment_kb (int): Maximalgröße kleiner unbenannter HTML-Anlagen in KiB.

    Returns:
        tuple[list[DeletionCandidate], list[ManualReviewHint]]: Löschkandidaten und nur manuell zu prüfende Ordner.
    """
    cutoff_date = datetime.now() - timedelta(days=age_months * 31)
    max_attachment_bytes = unnamed_attachment_kb * 1024
    candidates_by_path: dict[str, DeletionCandidate] = {}
    hints_by_folder: dict[str, ManualReviewHint] = {}

    for root in roots:
        print(f"Durchsuche: {root}")
        for folder_path, dir_names, file_names in os.walk(root):
            current_folder = Path(folder_path)
            folder_is_deletion_candidate = False
            if current_folder != root and not dir_names and not file_names:
                candidates_by_path.setdefault(
                    _path_key(current_folder.resolve()),
                    DeletionCandidate(path=current_folder, reason="Leerer Ordner", is_folder=True),
                )
                folder_is_deletion_candidate = True
            elif current_folder != root and not dir_names and _only_generated_files(file_names, cutoff_date, current_folder):
                candidates_by_path.setdefault(
                    _path_key(current_folder.resolve()),
                    DeletionCandidate(
                        path=current_folder,
                        reason="Ordner enthält ausschließlich von der Software erzeugte Dateien (.*.md)",
                        is_folder=True,
                    ),
                )
                folder_is_deletion_candidate = True
            dir_names[:] = [directory_name for directory_name in dir_names if not _should_skip_directory(directory_name)]
            entries = [current_folder / file_name for file_name in file_names]
            if not folder_is_deletion_candidate:
                folder_candidates = _find_folder_candidates(
                    current_folder,
                    entries,
                    cutoff_date,
                    max_attachment_bytes,
                )
                for candidate in folder_candidates:
                    candidates_by_path.setdefault(_path_key(candidate.path.resolve()), candidate)

            for archive_path in _find_archives(entries, cutoff_date):
                for hint in _find_matching_extracted_folders(archive_path, current_folder):
                    hints_by_folder.setdefault(_path_key(hint.folder_path.resolve()), hint)

    candidates = sorted(candidates_by_path.values(), key=lambda item: str(item.path).lower())
    hints = sorted(hints_by_folder.values(), key=lambda item: str(item.folder_path).lower())
    return candidates, hints


def _only_generated_files(
    file_names: Iterable[str],
    cutoff_date: datetime | None = None,
    folder_path: Path | None = None,
) -> bool:
    """Prüft, ob eine nicht leere Dateiliste nur aus erzeugten Dateien (.*.md) besteht.

    Args:
        file_names (Iterable[str]): Dateinamen eines Ordners.
        cutoff_date (datetime | None): Optionaler Stichtag für die Altersprüfung.
        folder_path (Path | None): Optionaler Ordnerpfad für Dateistatistiken.

    Returns:
        bool: True, wenn mindestens eine Datei existiert und alle dem Muster ".*.md" entsprechen.
    """
    names = list(file_names)
    if not names or not all(GENERATED_MD_PATTERN.match(name) for name in names):
        return False
    if cutoff_date is None:
        return True
    summary_cutoff = datetime.now() - timedelta(days=365)
    return all(
        not SUMMARY_FILE_PATTERN.match(name)
        or _is_older_than((folder_path or Path.cwd()) / name, summary_cutoff)
        for name in names
    )


def _delete_folder_with_generated_files(folder_path: Path) -> None:
    """Löscht einen leeren Ordner oder einen Ordner, der weiterhin nur erzeugte Dateien (.*.md) enthält.

    Args:
        folder_path (Path): Zu löschender Ordner.

    Returns:
        None: Der Ordner wird gelöscht oder es wird ein OSError ausgelöst.
    """
    entries = list(folder_path.iterdir())
    if not all(entry.is_file() and GENERATED_MD_PATTERN.match(entry.name) for entry in entries):
        raise OSError("Ordner enthält inzwischen andere Dateien oder Unterordner.")
    for entry in entries:
        entry.unlink()
    folder_path.rmdir()


def _should_skip_directory(directory_name: str) -> bool:
    """Prüft, ob ein Verzeichnis beim Scan übersprungen werden soll.

    Args:
        directory_name (str): Name des Verzeichnisses.

    Returns:
        bool: True, wenn das Verzeichnis übersprungen werden soll.
    """
    return directory_name in {".git", "__pycache__", ".pytest_cache", "htmlcov"}


def _find_folder_candidates(
    folder_path: Path,
    files: Iterable[Path],
    cutoff_date: datetime,
    max_attachment_bytes: int,
) -> list[DeletionCandidate]:
    """Ermittelt Löschkandidaten in einem einzelnen Ordner.

    Args:
        folder_path (Path): Aktuell untersuchter Ordner.
        files (Iterable[Path]): Dateien im aktuellen Ordner.
        cutoff_date (datetime): Stichtag für alte Entwurfs-/Temp-Dateien.
        max_attachment_bytes (int): Maximalgröße kleiner unbenannter HTML-Anlagen in Bytes.

    Returns:
        list[DeletionCandidate]: Kandidaten aus diesem Ordner.
    """
    file_list = list(files)
    file_names_lower = {file_path.name.lower() for file_path in file_list}
    candidates: list[DeletionCandidate] = []
    has_tex_file = any(file_path.suffix.lower() == ".tex" for file_path in file_list)

    if has_tex_file:
        for file_path in file_list:
            if _has_latex_temp_suffix(file_path):
                candidates.append(
                    DeletionCandidate(
                        path=file_path,
                        reason=f"LaTeX-Hilfsdatei in Ordner mit .tex-Datei: {folder_path}",
                    ),
                )

    for file_path in file_list:
        file_name = file_path.name
        if COLLOQUIUM_PATTERN.match(file_name):
            candidates.append(DeletionCandidate(path=file_path, reason="Kolloquium-Datei (.ics/.md)"))
        elif ASSESSMENT_PATTERN.match(file_name):
            candidates.append(DeletionCandidate(path=file_path, reason="Bewertungs-Markdown-Datei"))
        elif _is_old_folder_summary_debug_file(file_path, cutoff_date):
            candidates.append(
                DeletionCandidate(
                    path=file_path,
                    reason="Alte Debug-Datei der Ordner-Zusammenfassung",
                ),
            )
        elif _is_old_temp_named_file(file_path, cutoff_date):
            candidates.append(
                DeletionCandidate(
                    path=file_path,
                    reason="Temp-/Vorab-/Entwurfsdatei älter als konfigurierte Altersgrenze",
                ),
            )
        elif _is_small_unnamed_attachment(file_path, max_attachment_bytes):
            candidates.append(
                DeletionCandidate(
                    path=file_path,
                    reason="Kleine unbenannte HTML-Anlage",
                ),
            )
        elif _is_okf_summary_in_email_class(file_path, folder_path, cutoff_date):
            candidates.append(
                DeletionCandidate(
                    path=file_path,
                    reason="OKF-Ordner-Zusammenfassung neben Memory und okf",
                ),
            )
        elif _is_orphaned_folder_summary(file_path, folder_path, cutoff_date):
            candidates.append(
                DeletionCandidate(
                    path=file_path,
                    reason="Verwaiste Ordner-Zusammenfassung: zugehöriger Ordner existiert nicht mehr",
                ),
            )
        elif _is_extracted_email_markdown(file_path, file_names_lower):
            candidates.append(
                DeletionCandidate(
                    path=file_path,
                    reason="Extrahierte E-Mail-Markdown-Datei; zugehörige MSG-Datei ist vorhanden",
                ),
            )

    return candidates


def _is_old_folder_summary_debug_file(path: Path, cutoff_date: datetime) -> bool:
    """Prüft eine alte, vom Crawler erzeugte Ordner-Summary-Debugdatei.

    Args:
        path (Path): Zu prüfende Datei.
        cutoff_date (datetime): Mindestalter für temporäre Dateien.

    Returns:
        bool: True, wenn Dateiname und Änderungsdatum passen.
    """
    return FOLDER_SUMMARY_DEBUG_PATTERN.match(path.name) is not None and _is_older_than(path, cutoff_date)


def _is_okf_summary_in_email_class(path: Path, folder_path: Path, cutoff_date: datetime | None = None) -> bool:
    """Prüft eine überflüssige ``.okf_summary.md`` im E-Mailklassen-Hauptordner.

    Args:
        path (Path): Zu prüfende Datei.
        folder_path (Path): Ordner, in dem die Datei liegt.
        cutoff_date (datetime | None): Optionaler Stichtag für die Altersprüfung.

    Returns:
        bool: True, wenn ``Memory`` und ``okf`` als Geschwisterordner existieren.
    """
    summary_cutoff = datetime.now() - timedelta(days=365)
    return (
        path.name.casefold() == ".okf_summary.md"
        and _is_older_than(path, summary_cutoff)
        and (folder_path / "Memory").is_dir()
        and (folder_path / "okf").is_dir()
    )


def _has_latex_temp_suffix(path: Path) -> bool:
    """Prüft, ob eine Datei eine typische LaTeX-Hilfsdatei ist.

    Args:
        path (Path): Zu prüfender Dateipfad.

    Returns:
        bool: True, wenn die Datei eine bekannte LaTeX-Hilfsendung hat.
    """
    lower_name = path.name.lower()
    return any(lower_name.endswith(suffix) for suffix in LATEX_TEMP_SUFFIXES)


def _is_old_temp_named_file(path: Path, cutoff_date: datetime) -> bool:
    """Prüft, ob eine namentliche Temp-/Entwurfsdatei alt genug ist.

    Args:
        path (Path): Zu prüfender Dateipfad.
        cutoff_date (datetime): Stichtag; ältere Dateien werden vorgeschlagen.

    Returns:
        bool: True, wenn Name und Alter passen und die Datei keine MSG-Datei ist.
    """
    if path.suffix.lower() == ".msg":
        return False
    if ENTWURF_EXCLUSION_PATTERN.search(path.name):
        return False
    if not TEMP_NAME_PATTERN.search(path.name):
        return False
    return _is_older_than(path, cutoff_date)


def _is_older_than(path: Path, cutoff_date: datetime) -> bool:
    """Prüft, ob eine Datei älter als der angegebene Stichtag ist.

    Args:
        path (Path): Zu prüfender Dateipfad.
        cutoff_date (datetime): Stichtag, mit dem das Änderungsdatum verglichen wird.

    Returns:
        bool: True, wenn die Datei älter als der Stichtag ist.
    """
    try:
        modified_date = datetime.fromtimestamp(path.stat().st_mtime)
    except OSError:
        return False
    return modified_date < cutoff_date


def _is_small_unnamed_attachment(path: Path, max_attachment_bytes: int) -> bool:
    """Prüft, ob eine kleine Datei wie 'Unbenannte Anlage ...htm' aussieht.

    Args:
        path (Path): Zu prüfender Dateipfad.
        max_attachment_bytes (int): Maximalgröße in Bytes.

    Returns:
        bool: True, wenn Name und Größe passen.
    """
    if not UNNAMED_ATTACHMENT_PATTERN.match(path.name):
        return False
    try:
        return path.stat().st_size < max_attachment_bytes
    except OSError:
        return False


def _is_orphaned_folder_summary(path: Path, folder_path: Path, cutoff_date: datetime | None = None) -> bool:
    """Prüft, ob eine Ordner-Zusammenfassung ohne zugehörigen Ordner vorliegt.

    Args:
        path (Path): Zu prüfender Dateipfad.
        folder_path (Path): Ordner, in dem die Zusammenfassungsdatei liegt.
        cutoff_date (datetime | None): Optionaler Stichtag für die Altersprüfung.

    Returns:
        bool: True, wenn die Datei wie ".<Ordnername>_summary.md" heißt und der Ordner fehlt.
    """
    summary_match = ORPHANED_FOLDER_SUMMARY_PATTERN.match(path.name)
    if not summary_match:
        return False
    if not _is_older_than(path, datetime.now() - timedelta(days=365)):
        return False
    folder_name = summary_match.group("folder_name")
    if folder_name.lower() in NON_FOLDER_SUMMARY_NAMES:
        return False
    referenced_folder = folder_path / folder_name
    return not referenced_folder.is_dir()


def _is_extracted_email_markdown(path: Path, file_names_lower: set[str]) -> bool:
    """Prüft, ob zu einer extrahierten Markdown-Datei die ursprüngliche MSG-Datei existiert.

    Args:
        path (Path): Zu prüfender Markdown-Dateipfad.
        file_names_lower (set[str]): Kleingeschriebene Dateinamen im selben Ordner.

    Returns:
        bool: True, wenn der Zeitstempel und eine gleichnamige MSG-Datei vorhanden sind.
    """
    extracted_match = EXTRACTED_EMAIL_PATTERN.match(path.name)
    if not extracted_match:
        return False
    msg_name = f"{extracted_match.group('email_name')}.msg"
    return msg_name.lower() in file_names_lower


def _find_archives(files: Iterable[Path], cutoff_date: datetime) -> list[Path]:
    """Findet bekannte Archivdateien, die älter als der Stichtag sind.

    Args:
        files (Iterable[Path]): Dateien im aktuellen Ordner.
        cutoff_date (datetime): Stichtag; nur ältere Archive werden geprüft.

    Returns:
        list[Path]: Gefundene ältere Archivdateien.
    """
    archives = []
    for file_path in files:
        lower_name = file_path.name.lower()
        if any(lower_name.endswith(suffix) for suffix in ARCHIVE_SUFFIXES) and _is_older_than(file_path, cutoff_date):
            archives.append(file_path)
    return archives


def _find_matching_extracted_folders(archive_path: Path, parent_folder: Path) -> list[ManualReviewHint]:
    """Sucht im Archivordner nach mutmaßlich entpackten Archivinhalten.

    Args:
        archive_path (Path): Gefundene Archivdatei.
        parent_folder (Path): Ordner, in dem die Archivdatei liegt.

    Returns:
        list[ManualReviewHint]: Nur manuell zu prüfende Ordnerhinweise.
    """
    candidate_folders = [path for path in parent_folder.iterdir() if path.is_dir()]
    archive_names = _expected_archive_folder_names(archive_path)
    hints = []

    for folder_path in candidate_folders:
        normalized_folder_name = _normalize_name(folder_path.name)
        if normalized_folder_name in archive_names:
            hints.append(
                ManualReviewHint(
                    archive_path=archive_path,
                    folder_path=folder_path,
                    reason="Ordnername entspricht dem Archivnamen",
                ),
            )

    if archive_path.suffix.lower() == ".zip":
        hints.extend(_find_zip_content_folders(archive_path, candidate_folders))

    return hints


def _expected_archive_folder_names(archive_path: Path) -> set[str]:
    """Ermittelt erwartbare Ordnernamen zu einer Archivdatei.

    Args:
        archive_path (Path): Pfad zur Archivdatei.

    Returns:
        set[str]: Normalisierte erwartbare Ordnernamen.
    """
    archive_name = archive_path.name
    lower_name = archive_name.lower()
    for suffix in sorted(ARCHIVE_SUFFIXES, key=len, reverse=True):
        if lower_name.endswith(suffix):
            return {_normalize_name(archive_name[: -len(suffix)]), _normalize_name(archive_path.stem)}
    return {_normalize_name(archive_path.stem)}


def _find_zip_content_folders(archive_path: Path, candidate_folders: Iterable[Path]) -> list[ManualReviewHint]:
    """Sucht bei ZIP-Dateien Ordner, die Top-Level-Inhalte des ZIPs enthalten.

    Args:
        archive_path (Path): Pfad zur ZIP-Datei.
        candidate_folders (Iterable[Path]): Ordner neben der ZIP-Datei.

    Returns:
        list[ManualReviewHint]: Gefundene Hinweise auf entpackte ZIP-Inhalte.
    """
    try:
        with zipfile.ZipFile(archive_path) as zip_file:
            top_level_names = _zip_top_level_names(zip_file.namelist())
    except (OSError, zipfile.BadZipFile):
        return []

    hints = []
    normalized_top_level_names = {_normalize_name(name) for name in top_level_names if name}
    for folder_path in candidate_folders:
        normalized_folder_name = _normalize_name(folder_path.name)
        if normalized_folder_name in normalized_top_level_names:
            hints.append(
                ManualReviewHint(
                    archive_path=archive_path,
                    folder_path=folder_path,
                    reason="Ordner entspricht einem Top-Level-Eintrag der ZIP-Datei",
                ),
            )
    return hints


def _zip_top_level_names(member_names: Iterable[str]) -> set[str]:
    """Extrahiert Top-Level-Namen aus ZIP-Mitgliedspfaden.

    Args:
        member_names (Iterable[str]): Pfade innerhalb der ZIP-Datei.

    Returns:
        set[str]: Top-Level-Datei- oder Ordnernamen.
    """
    top_level_names = set()
    for member_name in member_names:
        cleaned_name = member_name.replace("\\", "/").strip("/")
        if not cleaned_name:
            continue
        top_level_names.add(cleaned_name.split("/", maxsplit=1)[0])
    return top_level_names


def _normalize_name(name: str) -> str:
    """Normalisiert Dateioder Ordnernamen für lockere Vergleiche.

    Args:
        name (str): Name, der normalisiert werden soll.

    Returns:
        str: Kleingeschriebener Name ohne häufige Trennzeichen.
    """
    normalized_name = name.lower().strip()
    return re.sub(r"[\s_.\-()\[\]{}]+", "", normalized_name)


def print_candidates(candidates: list[DeletionCandidate], hints: list[ManualReviewHint]) -> None:
    """Gibt Löschkandidaten und manuelle Prüfhilfen nummeriert aus.

    Args:
        candidates (list[DeletionCandidate]): Potenziell löschbare Dateien.
        hints (list[ManualReviewHint]): Nur manuell zu prüfende Ordner.

    Returns:
        None: Die Funktion schreibt ausschließlich auf stdout.
    """
    if not candidates:
        print("\nKeine löschbaren Kandidaten gefunden.")
    else:
        print("\nLöschkandidaten:")
        for index, candidate in enumerate(candidates, start=1):
            print(f"[{index}] {candidate.path}")
            print(f"    Grund: {candidate.reason}")

    if not hints:
        print("\nKeine Archiv-/Ordner-Hinweise gefunden.")
    else:
        print("\nNur manuell prüfen, wird vom Skript NICHT gelöscht:")
        for index, hint in enumerate(hints, start=1):
            print(f"[H{index}] {hint.folder_path}")
            print(f"     Archiv: {hint.archive_path}")
            print(f"     Grund: {hint.reason}")


def load_persistent_exclusions(exclusions_path: Path) -> set[str]:
    """Lädt dauerhaft auszunehmende Dateinamen aus einer Textdatei.

    Args:
        exclusions_path (Path): Pfad zur Ausnahmedatei mit einem Namen pro Zeile.

    Returns:
        set[str]: Gespeicherte Datei- und Ordnernamen ohne Leerzeilen.
    """
    if not exclusions_path.exists():
        return set()
    try:
        return {
            line.strip()
            for line in exclusions_path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        }
    except OSError as exc:
        print(f"WARNUNG: Ausnahmedatei konnte nicht gelesen werden: {exclusions_path}: {exc}")
        return set()


def print_persistent_exclusions(exclusions_path: Path, excluded_names: set[str]) -> None:
    """Zeigt beim Programmstart den Inhalt der dauerhaften Ausnahmedatei an.

    Args:
        exclusions_path (Path): Pfad zur Ausnahmedatei.
        excluded_names (set[str]): Geladene Datei- und Ordnernamen.

    Returns:
        None: Die Funktion schreibt ausschließlich auf stdout.
    """
    print(f"Dauerhafte Lösch-Ausnahmen aus: {exclusions_path}")
    if not excluded_names:
        print("  (keine Einträge)")
        return
    for excluded_name in sorted(excluded_names, key=str.casefold):
        print(f"  - {excluded_name}")


def filter_persistent_exclusions(
    candidates: list[DeletionCandidate],
    excluded_names: set[str],
) -> tuple[list[DeletionCandidate], list[DeletionCandidate]]:
    """Entfernt dauerhaft ausgenommene Namen aus der Liste der Löschkandidaten.

    Args:
        candidates (list[DeletionCandidate]): Ermittelte Löschkandidaten.
        excluded_names (set[str]): Dauerhaft zu behaltende Datei- und Ordnernamen.

    Returns:
        tuple[list[DeletionCandidate], list[DeletionCandidate]]: Aktive und übersprungene Kandidaten.
    """
    normalized_exclusions = {name.casefold() for name in excluded_names}
    active_candidates = []
    skipped_candidates = []
    for candidate in candidates:
        if candidate.path.name.casefold() in normalized_exclusions:
            skipped_candidates.append(candidate)
        else:
            active_candidates.append(candidate)
    return active_candidates, skipped_candidates


def save_persistent_exclusions(
    exclusions_path: Path,
    candidates: list[DeletionCandidate],
    excluded_numbers: set[int],
    existing_names: set[str],
) -> set[str]:
    """Speichert interaktiv ausgenommene Kandidatennamen dauerhaft.

    Args:
        exclusions_path (Path): Zielpfad der Ausnahmedatei.
        candidates (list[DeletionCandidate]): Nummerierte Löschkandidaten.
        excluded_numbers (set[int]): Vom Nutzer ausgenommene Kandidatennummern.
        existing_names (set[str]): Bereits gespeicherte Namen.

    Returns:
        set[str]: Vollständige gespeicherte Ausnahmemenge.
    """
    names_by_key = {name.casefold(): name for name in existing_names}
    for number in excluded_numbers:
        if 1 <= number <= len(candidates):
            candidate_name = candidates[number - 1].path.name
            names_by_key.setdefault(candidate_name.casefold(), candidate_name)
    saved_names = set(names_by_key.values())
    exclusions_path.parent.mkdir(parents=True, exist_ok=True)
    exclusions_path.write_text(
        "# Dauerhafte Lösch-Ausnahmen: ein Datei- oder Ordnername pro Zeile.\n"
        + "".join(f"{name}\n" for name in sorted(saved_names, key=str.casefold)),
        encoding="utf-8",
    )
    return saved_names


def ask_for_exclusions(candidate_count: int) -> set[int] | None:
    """Fragt interaktiv ab, ob gelöscht werden soll und welche Nummern ausgenommen werden.

    Args:
        candidate_count (int): Anzahl der Löschkandidaten.

    Returns:
        set[int] | None: Auszunehmende 1-basierte Nummern oder None bei Abbruch.
    """
    if candidate_count == 0:
        return None

    print("\nZum Löschen geben Sie 'alle' ein. Jede andere Eingabe bricht ohne Löschen ab.")
    confirmation = input("Alle Löschkandidaten bis auf Ausnahmen löschen? ").strip().lower()
    if confirmation not in {"alle", "all", "ja", "j"}:
        print("Abbruch: Es wurde nichts gelöscht.")
        return None

    print("\nAusnahmen sind die Nummern aus der Liste der Löschkandidaten, die behalten werden sollen.")
    print("Eingabeformat:")
    print("  - einzelne Nummer: 3")
    print("  - mehrere Nummern mit Komma trennen: 3, 8, 12")
    print("  - Bereiche mit Bindestrich angeben: 5-9")
    print("  - Kombinationen sind erlaubt: 2, 5-7, 11")
    print("  - leer lassen bedeutet: keine Ausnahmen, alle Kandidaten löschen")
    exclusion_text = input("Welche Nummern sollen NICHT gelöscht werden? ").strip()
    return _parse_number_selection(exclusion_text, candidate_count)


def _parse_number_selection(selection_text: str, maximum: int) -> set[int]:
    """Parst eine kommagetrennte Nummern- und Bereichsliste.

    Args:
        selection_text (str): Nutzereingabe, z. B. "1, 3-5".
        maximum (int): Höchste zulässige Nummer.

    Returns:
        set[int]: Gültige ausgewählte Nummern.
    """
    selected_numbers: set[int] = set()
    if not selection_text:
        return selected_numbers

    for chunk in selection_text.split(","):
        item = chunk.strip()
        if not item:
            continue
        if "-" in item:
            start_text, end_text = item.split("-", maxsplit=1)
            if not start_text.strip().isdigit() or not end_text.strip().isdigit():
                print(f"WARNUNG: Ungültiger Bereich ignoriert: {item}")
                continue
            start_number = int(start_text)
            end_number = int(end_text)
            selected_numbers.update(_bounded_range(start_number, end_number, maximum))
        elif item.isdigit():
            number = int(item)
            if 1 <= number <= maximum:
                selected_numbers.add(number)
            else:
                print(f"WARNUNG: Nummer außerhalb des gültigen Bereichs ignoriert: {number}")
        else:
            print(f"WARNUNG: Ungültige Nummer ignoriert: {item}")

    return selected_numbers


def _bounded_range(start_number: int, end_number: int, maximum: int) -> set[int]:
    """Erzeugt einen gültigen Nummernbereich innerhalb der Kandidatenanzahl.

    Args:
        start_number (int): Erste Nummer des Bereichs.
        end_number (int): Letzte Nummer des Bereichs.
        maximum (int): Höchste zulässige Nummer.

    Returns:
        set[int]: Gültige Nummern im Bereich.
    """
    lower_number = min(start_number, end_number)
    upper_number = max(start_number, end_number)
    return {number for number in range(lower_number, upper_number + 1) if 1 <= number <= maximum}


def delete_candidates(candidates: list[DeletionCandidate], excluded_numbers: set[int]) -> tuple[int, int]:
    """Löscht Kandidaten, deren Nummer nicht ausgeschlossen wurde.

    Args:
        candidates (list[DeletionCandidate]): Zu löschende Kandidatenliste.
        excluded_numbers (set[int]): 1-basierte Nummern, die nicht gelöscht werden dürfen.

    Returns:
        tuple[int, int]: Anzahl erfolgreich gelöschter und fehlgeschlagener Dateien/Ordner.
    """
    deleted_count = 0
    error_count = 0
    for index, candidate in enumerate(candidates, start=1):
        if index in excluded_numbers:
            print(f"Behalte [{index}]: {candidate.path}")
            continue
        try:
            if candidate.is_folder:
                _delete_folder_with_generated_files(candidate.path)
            else:
                candidate.path.unlink()
            deleted_count += 1
            print(f"Gelöscht [{index}]: {candidate.path}")
        except OSError as exc:
            error_count += 1
            print(f"FEHLER beim Löschen [{index}] {candidate.path}: {exc}")
    return deleted_count, error_count


def build_parser() -> argparse.ArgumentParser:
    """Erstellt den Kommandozeilenparser.

    Returns:
        argparse.ArgumentParser: Konfigurierter Parser.
    """
    parser = argparse.ArgumentParser(
        description="Findet temporäre Dateien in den Ordnern aus classifier_paths.yaml und löscht sie nach Bestätigung.",
    )
    parser.add_argument(
        "--config-paths",
        type=Path,
        default=Path("config/classifier_paths.yaml"),
        help="Pfad zu classifier_paths.yaml (Default: config/classifier_paths.yaml).",
    )
    parser.add_argument(
        "--age-months",
        type=int,
        default=4,
        help="Mindestalter für Temp-/Vorab-/Entwurfsdateien in Monaten (Default: 4).",
    )
    parser.add_argument(
        "--unnamed-attachment-kb",
        type=int,
        default=10,
        help="Maximalgröße für 'Unbenannte Anlage ...htm' in KiB (Default: 10).",
    )
    parser.add_argument(
        "--exclusions-file",
        type=Path,
        default=DEFAULT_EXCLUSIONS_PATH,
        help="Datei für dauerhafte Lösch-Ausnahmen (ein Dateiname pro Zeile).",
    )
    return parser


def main() -> None:
    """Startet die interaktive Bereinigung temporärer Dateien.

    Returns:
        None: Der Ablauf schreibt Statusmeldungen auf stdout.
    """
    parser = build_parser()
    args = parser.parse_args()

    persistent_exclusions = load_persistent_exclusions(args.exclusions_file)
    print_persistent_exclusions(args.exclusions_file, persistent_exclusions)

    roots = load_classifier_roots(args.config_paths)
    if not roots:
        print("Keine existierenden Classifier-Pfade gefunden.")
        return

    print(f"Es werden {len(roots)} eindeutige Root-Ordner durchsucht.")
    candidates, hints = scan_roots(
        roots=roots,
        age_months=args.age_months,
        unnamed_attachment_kb=args.unnamed_attachment_kb,
    )
    candidates, skipped_candidates = filter_persistent_exclusions(candidates, persistent_exclusions)
    if skipped_candidates:
        print(f"\nDauerhaft ausgenommene Kandidaten übersprungen: {len(skipped_candidates)}")
        for candidate in skipped_candidates:
            print(f"  - {candidate.path}")
    print_candidates(candidates, hints)

    excluded_numbers = ask_for_exclusions(len(candidates))
    if excluded_numbers is None:
        return

    try:
        save_persistent_exclusions(
            args.exclusions_file,
            candidates,
            excluded_numbers,
            persistent_exclusions,
        )
    except OSError as exc:
        print(f"FEHLER: Dauerhafte Ausnahmen konnten nicht gespeichert werden: {exc}")
        print("Abbruch: Es wurde nichts gelöscht.")
        return

    deleted_count, error_count = delete_candidates(candidates, excluded_numbers)
    print(f"\nFertig. Gelöscht: {deleted_count}. Fehler: {error_count}. Ausgenommen: {len(excluded_numbers)}.")


if __name__ == "__main__":
    main()
