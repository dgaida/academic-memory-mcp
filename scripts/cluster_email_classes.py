"""Skript zum semantischen Clustering von E-Mail-Klassen anhand ihrer Summary-Dateien.

Liest für jede in ``config/classifier_paths.yaml`` konfigurierte E-Mail-Klasse die
parallel zum Klassenordner liegende ``*_summary.md``-Datei ein, extrahiert daraus den
Abschnitt ``Gesamtübersicht`` (oder lässt den Inhalt bei Fehlen in 1–2 Sätzen durch
das lokale LLM zusammenfassen) und übergibt alle Kurzfassungen an das lokale LLM, um
sie genau der gewünschten Anzahl an Clustern (Standard: 8) zuzuordnen.
Die Kurzfassungen werden bis zu 60 Tage in ``data/cache`` wiederverwendet, solange
sich die konfigurierte Menge der E-Mail-Klassen nicht ändert.
"""

import argparse
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

from mcp_university.config import get_config
from mcp_university.utils.llm_client_wrapper import LLMClientWrapper

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

# Reihenfolge bestimmt die Priorität beim Auffinden eines Übersichtsabschnitts.
PRIMARY_OVERVIEW_KEYWORDS = ("gesamtübersicht",)
FALLBACK_OVERVIEW_KEYWORDS = (
    "zusammenfassung",
    "überblick",
    "kurzübersicht",
    "overview",
    "summary",
)

HEADING_PATTERN = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
BOLD_HEADER_PATTERN = re.compile(r"^\*\*\s*([^*\n]+?)\s*:?\s*\*\*\s*:?\s*$")
HORIZONTAL_RULE_PATTERN = re.compile(r"^\s*(?:\*{3,}|-{3,}|_{3,})\s*$")
CLASS_SUMMARY_CACHE_MAX_AGE = timedelta(days=60)


def load_class_paths(config_path: Path) -> Dict[str, Path]:
    """Lädt die Zuordnung von E-Mail-Klassen zu Ordnerpfaden aus einer YAML-Datei.

    Args:
        config_path (Path): Pfad zur YAML-Datei (z. B. ``config/classifier_paths.yaml``).

    Returns:
        Dict[str, Path]: Mapping von Klassenname auf den konfigurierten Ordnerpfad.

    Raises:
        FileNotFoundError: Wenn die Konfigurationsdatei nicht existiert.
        ValueError: Wenn der Abschnitt ``class_paths`` fehlt oder ungültig ist.
    """
    if not config_path.exists():
        raise FileNotFoundError(f"Konfigurationsdatei nicht gefunden: {config_path}")

    with open(config_path, "r", encoding="utf-8") as config_file:
        raw_config = yaml.safe_load(config_file) or {}

    class_paths_raw = raw_config.get("class_paths")
    if not isinstance(class_paths_raw, dict):
        raise ValueError(
            f"Ungültige Konfiguration in {config_path}: Schlüssel 'class_paths' fehlt."
        )

    return {
        str(class_name): Path(str(folder_path))
        for class_name, folder_path in class_paths_raw.items()
    }


def find_parallel_summary_file(class_folder: Path) -> Optional[Path]:
    """Sucht die parallel zum Klassenordner liegende ``*_summary.md``-Datei.

    Unterstützt die vom Crawler erzeugte Konvention ``.<ordnername>_summary.md``
    (case-insensitive) sowie ``<ordnername>_summary.md`` als Fallback ohne führenden Punkt.

    Args:
        class_folder (Path): Pfad zum Ordner der E-Mail-Klasse.

    Returns:
        Optional[Path]: Gefundener Pfad zur Summary-Datei oder ``None``.
    """
    parent_directory = class_folder.parent
    if not parent_directory.exists() or not parent_directory.is_dir():
        logger.debug("Übergeordneter Ordner existiert nicht: %s", parent_directory)
        return None

    folder_name_lower = class_folder.name.lower()
    expected_names = (
        f".{folder_name_lower}_summary.md",
        f"{folder_name_lower}_summary.md",
    )

    try:
        entries = list(parent_directory.iterdir())
    except OSError as error:
        logger.warning(
            "Konnte übergeordneten Ordner %s nicht lesen: %s",
            parent_directory,
            error,
        )
        return None

    entries_by_lower_name = {
        entry.name.lower(): entry for entry in entries if entry.is_file()
    }

    for candidate_name in expected_names:
        match = entries_by_lower_name.get(candidate_name)
        if match is not None:
            return match

    return None


def find_memory_summary_files(class_folder: Path) -> List[Path]:
    """Sucht alle ``.Memory_summary.md``-Dateien im E-Mail-Klassenordner.

    Args:
        class_folder: Konfigurierter Ordner der E-Mail-Klasse.

    Returns:
        List[Path]: Eindeutige, alphabetisch sortierte Memory-Summary-Dateien.
    """
    if not class_folder.is_dir():
        return []
    try:
        candidates = [
            path
            for path in class_folder.rglob("*")
            if path.is_file() and path.name.casefold() == ".memory_summary.md"
        ]
    except OSError as error:
        logger.warning("Memory-Summaries konnten unter %s nicht gesucht werden: %s", class_folder, error)
        return []
    return sorted({path.resolve(): path for path in candidates}.values(), key=lambda path: str(path).casefold())


def read_memory_summaries(class_folder: Path, max_chars: int = 6000) -> Tuple[str, List[str]]:
    """Liest Memory-Summaries einer E-Mail-Klasse als zusätzlichen Clusterkontext.

    Args:
        class_folder: Konfigurierter Ordner der E-Mail-Klasse.
        max_chars: Maximale Gesamtzeichenanzahl pro Klasse.

    Returns:
        Tuple[str, List[str]]: Zusammengeführter Inhalt und verwendete Dateipfade.
    """
    sections: List[str] = []
    source_paths: List[str] = []
    remaining_chars = max_chars
    for memory_summary_path in find_memory_summary_files(class_folder):
        if remaining_chars <= 0:
            break
        try:
            content = memory_summary_path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError as error:
            logger.warning("Memory-Summary konnte nicht gelesen werden: %s (%s)", memory_summary_path, error)
            continue
        if not content:
            continue
        included_content = content[:remaining_chars]
        sections.append(included_content)
        source_paths.append(str(memory_summary_path))
        remaining_chars -= len(included_content)
    return "\n\n".join(sections), source_paths


def _extract_sections_by_keywords(
    markdown_text: str,
    keywords: Tuple[str, ...],
) -> List[str]:
    """Extrahiert alle Markdown-Abschnitte, deren Überschrift ein Schlüsselwort enthält.

    Args:
        markdown_text (str): Vollständiger Inhalt einer Markdown-Datei.
        keywords (Tuple[str, ...]): Kleingeschriebene Schlüsselwörter für Überschriften.

    Returns:
        List[str]: Liste der extrahierten Abschnittsinhalte (ohne Überschrift).
    """
    lines = markdown_text.splitlines()
    extracted_sections: List[str] = []
    collecting = False
    active_level = 0
    current_lines: List[str] = []

    def flush_section() -> None:
        """Speichert den aktuell gesammelten Abschnitt, sofern Inhalt vorhanden ist."""
        section_text = "\n".join(current_lines).strip()
        if section_text:
            extracted_sections.append(section_text)
        current_lines.clear()

    for line in lines:
        heading_match = HEADING_PATTERN.match(line)
        if heading_match:
            level = len(heading_match.group(1))
            title_lower = heading_match.group(2).strip().lower()

            if collecting and level <= active_level:
                flush_section()
                collecting = False

            if any(keyword in title_lower for keyword in keywords):
                if collecting:
                    flush_section()
                collecting = True
                active_level = level
                continue

        bold_match = BOLD_HEADER_PATTERN.match(line)
        if bold_match:
            title_lower = bold_match.group(1).strip().lower()
            if collecting:
                flush_section()
                collecting = False
            if any(keyword in title_lower for keyword in keywords):
                collecting = True
                active_level = 7
                continue

        if collecting and HORIZONTAL_RULE_PATTERN.match(line):
            flush_section()
            collecting = False
            continue

        if collecting:
            current_lines.append(line)

    if collecting:
        flush_section()

    return extracted_sections


def extract_overview_sections(markdown_text: str) -> str:
    """Extrahiert den Abschnitt ``Gesamtübersicht`` (oder Ähnliches) aus Markdown.

    Falls mehrere passende Abschnitte in derselben Datei vorkommen (z. B. pro
    Unterordner/Semester), werden alle Abschnitte zusammengeführt.

    Args:
        markdown_text (str): Inhalt der ``*_summary.md``-Datei.

    Returns:
        str: Extrahierter Text der Übersichtsabschnitte oder leerer String.
    """
    if not markdown_text or not markdown_text.strip():
        return ""

    primary_sections = _extract_sections_by_keywords(
        markdown_text,
        PRIMARY_OVERVIEW_KEYWORDS,
    )
    if primary_sections:
        return "\n\n".join(primary_sections).strip()

    fallback_sections = _extract_sections_by_keywords(
        markdown_text,
        FALLBACK_OVERVIEW_KEYWORDS,
    )
    if fallback_sections:
        return "\n\n".join(fallback_sections).strip()

    return ""


def summarize_with_llm(
    llm: LLMClientWrapper,
    class_name: str,
    full_text: str,
    max_input_chars: int = 12000,
) -> str:
    """Fasst einen Summary-Text über das lokale LLM in 1–2 Sätzen auf Deutsch zusammen.

    Args:
        llm (LLMClientWrapper): Initialisierter Wrapper für das lokale LLM.
        class_name (str): Name der E-Mail-Klasse.
        full_text (str): Vollständiger Inhalt der Summary-Datei.
        max_input_chars (int): Maximale Zeichenanzahl, die an das LLM übergeben wird.

    Returns:
        str: Kurzzusammenfassung in 1–2 Sätzen auf Deutsch.
    """
    truncated_text = full_text.strip()
    if len(truncated_text) > max_input_chars:
        logger.debug(
            "Kürze Eingabetext für Klasse '%s' von %d auf %d Zeichen.",
            class_name,
            len(truncated_text),
            max_input_chars,
        )
        truncated_text = truncated_text[:max_input_chars]

    prompt = (
        f"Fasse den folgenden Inhalt der Zusammenfassung für die E-Mail-Klasse "
        f"'{class_name}' in genau 1 bis 2 prägnanten Sätzen auf Deutsch zusammen. "
        "Beschreibe ausschließlich das zentrale Thema und die Art der E-Mails, "
        "ohne Einleitung oder Aufzählungszeichen.\n\n"
        f"{truncated_text}"
    )

    response = llm.chat(
        messages=[{"role": "user", "content": prompt}],
        system_prompt=(
            "Du bist ein präziser Assistent für akademisches Wissensmanagement. "
            "Antworte immer knapp auf Deutsch."
        ),
    )
    summary_text = str(response.get("message", {}).get("content", "")).strip()
    return summary_text


def _truncate_overview_text(overview_text: str, max_overview_chars: int) -> str:
    """Begrenzt sehr lange Übersichtsabschnitte sauber auf eine maximale Länge.

    Args:
        overview_text (str): Extrahierter Übersichtstext.
        max_overview_chars (int): Maximale Anzahl Zeichen pro Klasse.

    Returns:
        str: Unveränderter oder sauber gekürzter Text.
    """
    cleaned_text = " ".join(overview_text.split())
    if len(cleaned_text) <= max_overview_chars:
        return cleaned_text
    return cleaned_text[:max_overview_chars].rstrip() + " ..."


def prepare_class_summaries(
    class_paths: Dict[str, Path],
    llm: Optional[LLMClientWrapper],
    max_overview_chars: int = 1500,
    max_input_chars: int = 12000,
    dry_run: bool = False,
) -> Tuple[List[Dict[str, str]], List[str]]:
    """Liest alle parallelen Summary-Dateien ein und bereitet Kurzfassungen vor.

    Args:
        class_paths (Dict[str, Path]): Zuordnung von Klassenname zu Ordnerpfad.
        llm (Optional[LLMClientWrapper]): Lokales LLM für den Fallback bei fehlender
            ``Gesamtübersicht``. Darf im ``dry_run``-Modus ``None`` sein.
        max_overview_chars (int): Maximale Zeichenanzahl pro Klasse für das Clustering.
        max_input_chars (int): Maximale Zeichenanzahl für die LLM-Fallback-Zusammenfassung.
        dry_run (bool): Wenn ``True``, werden keine LLM-Aufrufe ausgeführt.

    Returns:
        Tuple[List[Dict[str, str]], List[str]]: Liste mit Klassenmetadaten und
            extrahierter/zusammengefasster Übersicht sowie Liste der Klassen ohne Summary-Datei.
    """
    prepared_entries: List[Dict[str, str]] = []
    missing_summary_classes: List[str] = []
    file_summary_cache: Dict[Path, Tuple[str, str]] = {}

    for class_name, folder_path in class_paths.items():
        memory_summary, memory_summary_files = read_memory_summaries(folder_path)
        summary_file = find_parallel_summary_file(folder_path)
        if summary_file is None:
            logger.warning(
                "Keine parallele '*_summary.md'-Datei für Klasse '%s' (%s) gefunden.",
                class_name,
                folder_path,
            )
            missing_summary_classes.append(class_name)
            continue

        resolved_summary_file = summary_file.resolve()
        if resolved_summary_file in file_summary_cache:
            overview_text, source_kind = file_summary_cache[resolved_summary_file]
            logger.info(
                "Verwende gecachte Übersicht für Klasse '%s' aus %s (%s).",
                class_name,
                summary_file.name,
                source_kind,
            )
        else:
            try:
                file_content = summary_file.read_text(encoding="utf-8", errors="replace")
            except OSError as error:
                logger.warning(
                    "Fehler beim Lesen der Summary-Datei %s für Klasse '%s': %s",
                    summary_file,
                    class_name,
                    error,
                )
                missing_summary_classes.append(class_name)
                continue

            extracted_overview = extract_overview_sections(file_content)
            if extracted_overview:
                overview_text = _truncate_overview_text(
                    extracted_overview,
                    max_overview_chars,
                )
                source_kind = "gesamtuebersicht"
                logger.info(
                    "Abschnitt 'Gesamtübersicht' für Klasse '%s' aus %s extrahiert (%d Zeichen).",
                    class_name,
                    summary_file,
                    len(overview_text),
                )
            elif dry_run or llm is None:
                overview_text = _truncate_overview_text(
                    file_content,
                    min(max_overview_chars, 400),
                )
                source_kind = "dry_run_fallback"
                logger.info(
                    "Keine 'Gesamtübersicht' in %s gefunden; im Dry-Run wird keine "
                    "LLM-Zusammenfassung erstellt.",
                    summary_file,
                )
            else:
                logger.info(
                    "Keine 'Gesamtübersicht' in %s für Klasse '%s' gefunden. "
                    "Erstelle 1–2-Satz-Zusammenfassung mit lokalem LLM.",
                    summary_file,
                    class_name,
                )
                overview_text = summarize_with_llm(
                    llm=llm,
                    class_name=class_name,
                    full_text=file_content,
                    max_input_chars=max_input_chars,
                )
                source_kind = "llm_fallback"

            file_summary_cache[resolved_summary_file] = (overview_text, source_kind)

        prepared_entries.append(
            {
                "class_name": class_name,
                "folder_path": str(folder_path),
                "summary_file": str(summary_file),
                "source": source_kind,
                "overview": overview_text,
                "memory_summary": memory_summary,
                "memory_summary_files": memory_summary_files,
            }
        )

    return prepared_entries, missing_summary_classes


def load_class_summary_cache(
    cache_path: Path,
    expected_classes: List[str],
    now: Optional[datetime] = None,
    max_age: timedelta = CLASS_SUMMARY_CACHE_MAX_AGE,
) -> Optional[Tuple[List[Dict[str, str]], List[str]]]:
    """Lädt einen aktuellen Kurzbeschreibungs-Cache für dieselbe Klassenmenge.

    Args:
        cache_path (Path): Pfad zur JSON-Cache-Datei.
        expected_classes (List[str]): Aktuell konfigurierte E-Mail-Klassen.
        now (Optional[datetime]): Prüfzeitpunkt in UTC, vor allem für Tests.
        max_age (timedelta): Maximales Cache-Alter. Standardmäßig 60 Tage.

    Returns:
        Optional[Tuple[List[Dict[str, str]], List[str]]]: Gecachte Beschreibungen
            und Klassen ohne Summary-Datei oder ``None`` bei ungültigem Cache.
    """
    if not cache_path.is_file():
        logger.info("Noch kein Klassen-Kurzbeschreibungs-Cache vorhanden: %s", cache_path)
        return None

    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    try:
        cache_modified_at = datetime.fromtimestamp(
            cache_path.stat().st_mtime,
            tz=timezone.utc,
        )
        cache_age = current_time.astimezone(timezone.utc) - cache_modified_at
        if cache_age >= max_age:
            logger.info(
                "Klassen-Kurzbeschreibungs-Cache ist %d Tage alt und wird neu erstellt.",
                cache_age.days,
            )
            return None
        cache_data = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as error:
        logger.warning(
            "Klassen-Kurzbeschreibungs-Cache %s konnte nicht geladen werden: %s",
            cache_path,
            error,
        )
        return None

    cached_classes = cache_data.get("class_names")
    if not isinstance(cached_classes, list) or set(cached_classes) != set(expected_classes):
        logger.info(
            "Konfigurierte E-Mail-Klassen haben sich geändert; Kurzbeschreibungen "
            "werden neu erstellt."
        )
        return None

    summaries = cache_data.get("class_summaries")
    missing_classes = cache_data.get("missing_summary_classes", [])
    if not isinstance(summaries, list) or not isinstance(missing_classes, list):
        logger.warning("Klassen-Kurzbeschreibungs-Cache hat ein ungültiges Format.")
        return None

    summary_classes = {
        entry.get("class_name") for entry in summaries if isinstance(entry, dict)
    }
    cached_class_coverage = summary_classes | set(missing_classes)
    if cached_class_coverage != set(expected_classes) or any(
        not isinstance(entry, dict)
        or not isinstance(entry.get("class_name"), str)
        or not isinstance(entry.get("overview"), str)
        or "memory_summary" not in entry
        or not isinstance(entry.get("memory_summary"), str)
        for entry in summaries
    ):
        logger.warning("Klassen-Kurzbeschreibungs-Cache ist unvollständig oder ungültig.")
        return None

    logger.info(
        "Verwende %d Klassen-Kurzbeschreibungen aus dem Cache %s.",
        len(summaries),
        cache_path,
    )
    return summaries, [str(class_name) for class_name in missing_classes]


def save_class_summary_cache(
    cache_path: Path,
    class_names: List[str],
    class_summaries: List[Dict[str, str]],
    missing_summary_classes: List[str],
) -> None:
    """Speichert die Kurzbeschreibungen der E-Mail-Klassen als JSON-Cache.

    Args:
        cache_path (Path): Zielpfad unter ``data/cache``.
        class_names (List[str]): Vollständige konfigurierte Klassenmenge.
        class_summaries (List[Dict[str, str]]): Erzeugte Klassenbeschreibungen.
        missing_summary_classes (List[str]): Klassen ohne Summary-Datei.

    Returns:
        None: Die Cache-Datei wird auf dem Dateisystem gespeichert.
    """
    normalized_summaries = [
        {
            **summary,
            "memory_summary": str(summary.get("memory_summary", "")),
            "memory_summary_files": list(summary.get("memory_summary_files", [])),
        }
        for summary in class_summaries
    ]
    cache_data = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "max_age_days": CLASS_SUMMARY_CACHE_MAX_AGE.days,
        "class_names": sorted(class_names),
        "class_summaries": normalized_summaries,
        "missing_summary_classes": missing_summary_classes,
    }
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(
        json.dumps(cache_data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    logger.info("Klassen-Kurzbeschreibungs-Cache gespeichert unter: %s", cache_path)


def prepare_cached_class_summaries(
    class_paths: Dict[str, Path],
    llm: Optional[LLMClientWrapper],
    cache_path: Path,
    max_overview_chars: int = 1500,
) -> Tuple[List[Dict[str, str]], List[str]]:
    """Lädt aktuelle Klassenbeschreibungen oder erstellt und speichert sie neu.

    Args:
        class_paths (Dict[str, Path]): Zuordnung von Klassenname zu Ordnerpfad.
        llm (Optional[LLMClientWrapper]): Lokales LLM für fehlende Übersichtsabschnitte.
        cache_path (Path): Persistenter JSON-Cache unter ``data/cache``.
        max_overview_chars (int): Maximale Zeichenanzahl je Klassenbeschreibung.

    Returns:
        Tuple[List[Dict[str, str]], List[str]]: Klassenbeschreibungen und Klassen
            ohne verfügbare Summary-Datei.
    """
    class_names = list(class_paths)
    cached_result = load_class_summary_cache(cache_path, class_names)
    if cached_result is not None:
        return cached_result

    prepared_summaries, missing_summary_classes = prepare_class_summaries(
        class_paths=class_paths,
        llm=llm,
        max_overview_chars=max_overview_chars,
        dry_run=False,
    )
    save_class_summary_cache(
        cache_path=cache_path,
        class_names=class_names,
        class_summaries=prepared_summaries,
        missing_summary_classes=missing_summary_classes,
    )
    return prepared_summaries, missing_summary_classes


def build_clustering_prompt(
    class_summaries: List[Dict[str, str]],
    num_clusters: int = 8,
    owner_profile: str = "",
) -> str:
    """Erstellt den deutschen Prompt für das LLM-basierte Clustering der E-Mail-Klassen.

    Args:
        class_summaries (List[Dict[str, str]]): Vorbereitete Klassen-Übersichten.
        num_clusters (int): Gewünschte Anzahl an Clustern.
        owner_profile: Lokaler Steckbrief des Tool-Owners als Rollenkontext.

    Returns:
        str: Vollständiger Prompt-Text inklusive Klassenliste und JSON-Schema.
    """
    class_blocks: List[str] = []
    class_names: List[str] = []
    for index, entry in enumerate(class_summaries, start=1):
        class_name = entry["class_name"]
        overview_text = entry["overview"]
        memory_summary = str(entry.get("memory_summary", "")).strip()
        class_names.append(class_name)
        memory_section = (
            f"\n   Memory-Zusammenfassung: {memory_summary}"
            if memory_summary
            else ""
        )
        class_blocks.append(
            f"{index}. Klasse: {class_name}\n   Beschreibung: {overview_text}{memory_section}"
        )

    classes_formatted = "\n\n".join(class_blocks)
    exact_names_list = ", ".join(f'"{name}"' for name in class_names)
    owner_context = owner_profile.strip()
    owner_section = (
        "ROLLENKONTEXT DES TOOL-OWNERS:\n"
        f"{owner_context}\n\n"
        "Berücksichtige die dort genannten Funktionen und Zuständigkeiten. "
        "Naheliegende Rollen wie Prüfungsausschussvorsitz oder Dekan sollen "
        "passende fachliche Cluster begünstigen, ohne die Klassenliste oder "
        "die exakte Clusteranzahl zu verändern.\n\n"
        if owner_context
        else ""
    )

    prompt = (
        f"Du erhältst {len(class_summaries)} E-Mail-Klassen einer Hochschule (TH Köln) "
        "mit ihren jeweiligen Gesamtübersichten.\n\n"
        f"AUFGABE:\n"
        f"Finde genau {num_clusters} inhaltlich sinnvolle, klar voneinander abgegrenzte "
        "Cluster, in die diese E-Mail-Klassen gruppiert werden können.\n\n"
        "BEISPIELE FÜR MÖGLICHE CLUSTER (als Orientierung):\n"
        '- "Lehre"\n'
        '- "Forschung"\n'
        '- "Hochschulorgane" (z. B. Campus-IT, Justiziariat, Dekanat, Verwaltung)\n'
        '- "Hoheitliche Aufgaben" (z. B. Prüfungsausschuss, Dekan, Studiengangsleiter)\n'
        '- "Projekt- und Abschlussarbeiten"\n'
        '- "Privates"\n'
        '- "Divers" (für alles, was zu keinem anderen Cluster passt)\n\n'
        f"{owner_section}"
        "VERBINDLICHE REGELN:\n"
        f"1. Erstelle genau {num_clusters} Cluster.\n"
        "2. JEDE der unten aufgeführten E-Mail-Klassen MUSS genau EINEM Cluster "
        "zugeordnet sein (keine Klasse darf fehlen oder doppelt vorkommen).\n"
        "3. Verwende die EXAKTEN Klassennamen aus der Liste unten (keine Umbenennung).\n"
        "4. Alle Clusternamen und Beschreibungen müssen auf Deutsch sein.\n"
        "5. Antworte AUSSCHLIESSLICH mit gültigem JSON im folgenden Format:\n"
        "{\n"
        '  "clusters": [\n'
        "    {\n"
        '      "name": "Clustername",\n'
        '      "description": "Kurze Beschreibung, welche Art von Klassen hier gebündelt wird.",\n'
        '      "classes": ["Klassenname1", "Klassenname2"]\n'
        "    }\n"
        "  ]\n"
        "}\n\n"
        f"EXAKTE LISTE ALLER {len(class_names)} ZUZUORDNENDEN KLASSEN:\n"
        f"[{exact_names_list}]\n\n"
        "ÜBERSICHTEN DER E-MAIL-KLASSEN:\n"
        f"{classes_formatted}\n"
    )
    return prompt


def load_owner_profile(config: Any, max_chars: int = 6000) -> str:
    """Lädt den lokalen Steckbrief des Tool-Owners für das Clustering.

    Args:
        config: Anwendungskonfiguration mit ``profiles_dir`` und Nutzerdaten.
        max_chars: Maximale Zahl übernommener Zeichen.

    Returns:
        str: Steckbrieftext oder ein leerer String, falls kein Profil existiert.
    """
    user = getattr(config, "user", None)
    configured_emails = list(getattr(user, "emails", []) or [])
    primary_email = str(getattr(user, "email", "") or "").strip()
    if primary_email and primary_email not in configured_emails:
        configured_emails.insert(0, primary_email)
    profiles_dir = Path(config.profiles_dir)
    for email_address in configured_emails:
        profile_path = profiles_dir / f"{email_address}.md"
        try:
            if profile_path.is_file():
                profile_text = profile_path.read_text(
                    encoding="utf-8",
                    errors="replace",
                ).strip()
                if profile_text:
                    logger.info(
                        "Tool-Owner-Steckbrief für das Clustering geladen: %s",
                        profile_path,
                    )
                    return profile_text[:max_chars]
        except OSError as error:
            logger.warning(
                "Tool-Owner-Steckbrief %s konnte nicht gelesen werden: %s",
                profile_path,
                error,
            )
    logger.info("Kein lokaler Tool-Owner-Steckbrief für das Clustering gefunden.")
    return ""


def parse_clustering_response(response_text: str) -> Dict[str, Any]:
    """Extrahiert und parst das JSON-Ergebnis aus der LLM-Antwort.

    Args:
        response_text (str): Roher Antworttext des LLM.

    Returns:
        Dict[str, Any]: Geparstes JSON-Dictionary mit dem Schlüssel ``clusters``.

    Raises:
        ValueError: Wenn kein gültiges JSON-Objekt mit ``clusters`` gefunden wird.
    """
    cleaned_text = response_text.strip()

    code_fence_match = re.search(
        r"```(?:json)?\s*(\{.*?\})\s*```",
        cleaned_text,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if code_fence_match:
        json_candidate = code_fence_match.group(1)
    else:
        first_brace = cleaned_text.find("{")
        last_brace = cleaned_text.rfind("}")
        if first_brace == -1 or last_brace == -1 or last_brace <= first_brace:
            raise ValueError("LLM-Antwort enthält kein JSON-Objekt.")
        json_candidate = cleaned_text[first_brace : last_brace + 1]

    try:
        parsed_data = json.loads(json_candidate)
    except json.JSONDecodeError as error:
        raise ValueError(f"Ungültiges JSON in der LLM-Antwort: {error}") from error

    if not isinstance(parsed_data, dict) or not isinstance(
        parsed_data.get("clusters"), list
    ):
        raise ValueError(
            "LLM-Antwort muss ein JSON-Objekt mit einer Liste 'clusters' enthalten."
        )

    return parsed_data


def validate_clustering(
    clustering_result: Dict[str, Any],
    expected_classes: List[str],
    num_clusters: int = 8,
    assign_missing_to_divers: bool = True,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Prüft und bereinigt das Clustering-Ergebnis gegen die erwarteten Klassen.

    Entfernt unbekannte und doppelte Zuordnungen. Optional werden vom LLM
    vergessene Klassen automatisch dem Cluster ``Divers`` zugeordnet.

    Args:
        clustering_result (Dict[str, Any]): Geparste LLM-Antwort.
        expected_classes (List[str]): Alle erwarteten Klassennamen.
        num_clusters (int): Soll-Anzahl an Clustern.
        assign_missing_to_divers (bool): Fehlende Klassen in ``Divers`` einordnen.

    Returns:
        Tuple[Dict[str, Any], Dict[str, Any]]: Bereinigtes Clustering-Dictionary und
            Validierungsbericht mit Statistiken zu Abweichungen.
    """
    expected_set = set(expected_classes)
    seen_classes = set()
    duplicate_classes: List[str] = []
    unknown_classes: List[str] = []
    cleaned_clusters: List[Dict[str, Any]] = []

    for cluster_entry in clustering_result.get("clusters", []):
        if not isinstance(cluster_entry, dict):
            continue
        cluster_name = str(cluster_entry.get("name", "Unbenannt")).strip() or "Unbenannt"
        cluster_description = str(cluster_entry.get("description", "")).strip()
        raw_classes = cluster_entry.get("classes", [])
        if not isinstance(raw_classes, list):
            raw_classes = []

        valid_classes: List[str] = []
        for raw_class_name in raw_classes:
            class_name = str(raw_class_name).strip()
            if class_name not in expected_set:
                unknown_classes.append(class_name)
                continue
            if class_name in seen_classes:
                duplicate_classes.append(class_name)
                continue
            seen_classes.add(class_name)
            valid_classes.append(class_name)

        cleaned_clusters.append(
            {
                "name": cluster_name,
                "description": cluster_description,
                "classes": valid_classes,
            }
        )

    missing_classes = [name for name in expected_classes if name not in seen_classes]
    if missing_classes and assign_missing_to_divers:
        divers_cluster = next(
            (
                cluster
                for cluster in cleaned_clusters
                if cluster["name"].lower() in ("divers", "sonstiges", "verschiedenes")
            ),
            None,
        )
        if divers_cluster is None:
            divers_cluster = {
                "name": "Divers",
                "description": (
                    "Klassen, die keinem anderen Cluster eindeutig zugeordnet wurden."
                ),
                "classes": [],
            }
            cleaned_clusters.append(divers_cluster)
        divers_cluster["classes"].extend(missing_classes)
        logger.warning(
            "Folgende %d Klassen fehlten in der LLM-Antwort und wurden '%s' "
            "zugeordnet: %s",
            len(missing_classes),
            divers_cluster["name"],
            ", ".join(missing_classes),
        )

    if len(cleaned_clusters) != num_clusters:
        logger.warning(
            "Erwartete %d Cluster, erhalten: %d.",
            num_clusters,
            len(cleaned_clusters),
        )
    if duplicate_classes:
        logger.warning(
            "Doppelte Klassenzuordnungen entfernt: %s",
            ", ".join(duplicate_classes),
        )
    if unknown_classes:
        logger.warning(
            "Unbekannte Klassennamen entfernt: %s",
            ", ".join(unknown_classes),
        )

    validation_report = {
        "expected_cluster_count": num_clusters,
        "actual_cluster_count": len(cleaned_clusters),
        "expected_class_count": len(expected_classes),
        "missing_from_llm": missing_classes,
        "duplicate_classes_removed": duplicate_classes,
        "unknown_classes_removed": unknown_classes,
    }
    return {"clusters": cleaned_clusters, "validation": validation_report}, validation_report


def format_markdown_report(
    clustering: Dict[str, Any],
    missing_summary_classes: List[str],
    model_name: str,
) -> str:
    """Erstellt einen lesbaren Markdown-Bericht des Clustering-Ergebnisses.

    Args:
        clustering (Dict[str, Any]): Bereinigtes Clustering-Ergebnis.
        missing_summary_classes (List[str]): Klassen ohne parallele Summary-Datei.
        model_name (str): Verwendeter Ollama-Modellname.

    Returns:
        str: Formatierter Markdown-Bericht auf Deutsch.
    """
    clusters = clustering.get("clusters", [])
    total_assigned = sum(len(cluster.get("classes", [])) for cluster in clusters)
    lines = [
        "# Clustering der E-Mail-Klassen",
        "",
        f"- **Modell:** `{model_name}`",
        f"- **Anzahl Cluster:** {len(clusters)}",
        f"- **Zugeordnete Klassen:** {total_assigned}",
        f"- **Übersprungen (keine Summary-Datei):** {len(missing_summary_classes)}",
        "",
    ]

    for index, cluster in enumerate(clusters, start=1):
        cluster_name = cluster.get("name", "Unbenannt")
        cluster_description = cluster.get("description", "")
        cluster_classes = cluster.get("classes", [])
        lines.append(f"## {index}. {cluster_name} ({len(cluster_classes)})")
        if cluster_description:
            lines.append("")
            lines.append(cluster_description)
        lines.append("")
        for class_name in cluster_classes:
            lines.append(f"- {class_name}")
        lines.append("")

    if missing_summary_classes:
        lines.append("## Übersprungene Klassen (ohne parallele `*_summary.md`)")
        lines.append("")
        for class_name in missing_summary_classes:
            lines.append(f"- {class_name}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def parse_args() -> argparse.Namespace:
    """Parst die Kommandozeilenargumente des Skripts.

    Returns:
        argparse.Namespace: Geparste CLI-Argumente.
    """
    parser = argparse.ArgumentParser(
        description=(
            "Clustert E-Mail-Klassen anhand ihrer parallelen '*_summary.md'-Dateien "
            "mithilfe des lokalen LLM."
        )
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config/classifier_paths.yaml"),
        help="Pfad zu classifier_paths.yaml (Standard: config/classifier_paths.yaml).",
    )
    parser.add_argument(
        "--num-clusters",
        type=int,
        default=8,
        help="Gewünschte Anzahl an Clustern (Standard: 8).",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="Optionales Ollama-Modell als Überschreibung der Konfiguration.",
    )
    parser.add_argument(
        "--base-url",
        type=str,
        default=None,
        help="Optionale Ollama-Basis-URL als Überschreibung der Konfiguration.",
    )
    parser.add_argument(
        "--max-overview-chars",
        type=int,
        default=1500,
        help="Maximale Zeichenanzahl pro Klassenübersicht im Clustering-Prompt (Standard: 1500).",
    )
    parser.add_argument(
        "--summary-cache",
        type=Path,
        default=Path("data/cache/email_class_descriptions.json"),
        help=(
            "Cache für Klassen-Kurzbeschreibungen "
            "(Standard: data/cache/email_class_descriptions.json)."
        ),
    )
    parser.add_argument(
        "--output-json",
        type=Path,
        default=Path("data/cache/email_class_clusters.json"),
        help="Ausgabepfad für das JSON-Ergebnis (Standard: data/cache/email_class_clusters.json).",
    )
    parser.add_argument(
        "--output-md",
        type=Path,
        default=Path("data/cache/email_class_clusters.md"),
        help="Ausgabepfad für den Markdown-Bericht (Standard: data/cache/email_class_clusters.md).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "Liest alle Summary-Dateien ein und prüft die extrahierten Übersichten, "
            "ohne das lokale LLM aufzurufen."
        ),
    )
    return parser.parse_args()


def main() -> None:
    """Hauptfunktion: Liest Summary-Dateien ein und lässt sie vom lokalen LLM clustern."""
    args = parse_args()
    config = get_config()

    class_paths = load_class_paths(args.config)
    logger.info(
        "%d E-Mail-Klassen aus %s geladen.",
        len(class_paths),
        args.config,
    )

    model_name = args.model or config.llm.resolved_model()
    base_url = args.base_url or config.llm.resolved_base_url()

    llm_client: Optional[LLMClientWrapper] = None
    if not args.dry_run:
        logger.info(
            "Nutze lokales Ollama-LLM '%s' unter %s.",
            model_name,
            base_url,
        )
        llm_client = LLMClientWrapper(
            provider="ollama",
            model=model_name,
            base_url=base_url,
        )

    if args.dry_run:
        prepared_summaries, missing_summary_classes = prepare_class_summaries(
            class_paths=class_paths,
            llm=llm_client,
            max_overview_chars=args.max_overview_chars,
            dry_run=True,
        )
    else:
        prepared_summaries, missing_summary_classes = prepare_cached_class_summaries(
            class_paths=class_paths,
            llm=llm_client,
            cache_path=args.summary_cache,
            max_overview_chars=args.max_overview_chars,
        )

    if not prepared_summaries:
        logger.error("Keine Summary-Dateien gefunden. Clustering abgebrochen.")
        return

    clustering_prompt = build_clustering_prompt(
        class_summaries=prepared_summaries,
        num_clusters=args.num_clusters,
        owner_profile=load_owner_profile(config),
    )
    logger.info(
        "Clustering-Prompt erstellt für %d Klassen (%d Zeichen). Übersprungen: %d.",
        len(prepared_summaries),
        len(clustering_prompt),
        len(missing_summary_classes),
    )

    if args.dry_run:
        print(
            f"Dry-Run abgeschlossen: {len(prepared_summaries)} Klassen vorbereitet, "
            f"{len(missing_summary_classes)} ohne Summary-Datei übersprungen."
        )
        print(f"Prompt-Länge: {len(clustering_prompt)} Zeichen")
        if missing_summary_classes:
            print("Übersprungene Klassen:", ", ".join(missing_summary_classes))
        return

    assert llm_client is not None
    logger.info("Starte Clustering mit lokalem LLM (%d Cluster)...", args.num_clusters)
    response = llm_client.chat(
        messages=[{"role": "user", "content": clustering_prompt}],
        system_prompt=(
            "Du bist ein Experte für Informationsarchitektur und akademisches "
            "Wissensmanagement. Antworte ausschließlich mit gültigem JSON."
        ),
    )
    raw_content = str(response.get("message", {}).get("content", "")).strip()

    parsed_result = parse_clustering_response(raw_content)
    expected_class_names = [entry["class_name"] for entry in prepared_summaries]
    validated_result, _ = validate_clustering(
        clustering_result=parsed_result,
        expected_classes=expected_class_names,
        num_clusters=args.num_clusters,
        assign_missing_to_divers=True,
    )

    validated_result["model"] = model_name
    validated_result["missing_summary_classes"] = missing_summary_classes

    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(
        json.dumps(validated_result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    logger.info("JSON-Ergebnis gespeichert unter: %s", args.output_json)

    markdown_report = format_markdown_report(
        clustering=validated_result,
        missing_summary_classes=missing_summary_classes,
        model_name=model_name,
    )
    args.output_md.parent.mkdir(parents=True, exist_ok=True)
    args.output_md.write_text(markdown_report, encoding="utf-8")
    logger.info("Markdown-Bericht gespeichert unter: %s", args.output_md)

    print(markdown_report)


if __name__ == "__main__":
    main()
