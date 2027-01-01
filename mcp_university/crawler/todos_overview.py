"""Extraktion, Konsolidierung und Sortierung offener Aufgaben aus Semester-Summaries."""
from datetime import date, datetime
import logging
from pathlib import Path
import re
from typing import Any, List, Optional, Tuple

from mcp_university.utils.semester import get_previous_semester, get_semester

logger = logging.getLogger(__name__)

TODOS_OVERVIEW_FILENAME = ".todos_overview.md"

_HEADING_PATTERN = re.compile(r"^(?P<hashes>#{1,6})\s+(?P<title>.+?)\s*$")
_LIST_ITEM_PATTERN = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+(?P<text>.+?)\s*$")
_DONE_CHECKBOX_PATTERN = re.compile(r"^\[[xX]\]\s*")
_OPEN_CHECKBOX_PATTERN = re.compile(r"^\[\s*\]\s*")
_PLACEHOLDER_VALUES = {
    "",
    "-",
    "...",
    "…",
    "keine",
    "keine.",
    "keine offenen aufgaben",
    "keine offenen aufgaben.",
    "keine bekannt",
    "keine bekannt.",
    "n/a",
    "none",
    "aufgabe 1",
}
_LEADING_ISO_DATE_PATTERN = re.compile(
    r"^(?:\*\*|\[|\()?(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})(?:\*\*|\]|\))?(?:\s*[:\-–—]\s*|\s+)(?P<rest>.+)$"
)
_LEADING_GERMAN_DATE_PATTERN = re.compile(
    r"^(?:\*\*|\[|\()?(?P<day>\d{1,2})\.(?P<month>\d{1,2})\.(?P<year>\d{2,4})(?:\*\*|\]|\))?(?:\s*[:\-–—]\s*|\s+)(?P<rest>.+)$"
)


def _is_open_tasks_heading(title: str) -> bool:
    """Prüft, ob eine Markdown-Überschrift den Abschnitt 'Offene Aufgaben' bezeichnet.

    Args:
        title (str): Überschriftstext ohne führende ``#``-Zeichen.

    Returns:
        bool: True, wenn es sich um den Abschnitt 'Offene Aufgaben' handelt.
    """
    normalized = title.strip()
    normalized = re.sub(r"^\d+[\.)]\s*", "", normalized)
    normalized = normalized.strip("*_ :")
    return normalized.casefold() == "offene aufgaben"


def extract_open_tasks_from_markdown(markdown_text: str) -> List[str]:
    """Liest alle offenen Aufgaben aus dem Abschnitt 'Offene Aufgaben' einer Markdown-Datei.

    Erledigte Checkbox-Einträge (``[x]``) und offensichtliche Platzhalter wie
    ``Keine`` oder ``...`` werden verworfen.

    Args:
        markdown_text (str): Vollständiger Inhalt einer ``*_summary.md``-Datei.

    Returns:
        List[str]: Bereinigte Liste der extrahierten offenen Aufgaben.
    """
    tasks: List[str] = []
    in_open_tasks_section = False
    section_level = 0

    for line in markdown_text.splitlines():
        heading_match = _HEADING_PATTERN.match(line)
        if heading_match:
            level = len(heading_match.group("hashes"))
            title = heading_match.group("title")
            if _is_open_tasks_heading(title):
                in_open_tasks_section = True
                section_level = level
                continue
            if in_open_tasks_section and level <= section_level:
                in_open_tasks_section = False
                section_level = 0
                continue

        if not in_open_tasks_section:
            continue

        item_match = _LIST_ITEM_PATTERN.match(line)
        if not item_match:
            continue

        raw_item = item_match.group("text").strip()
        if _DONE_CHECKBOX_PATTERN.match(raw_item):
            continue
        cleaned_item = _OPEN_CHECKBOX_PATTERN.sub("", raw_item).strip()
        if cleaned_item.casefold() in _PLACEHOLDER_VALUES:
            continue
        tasks.append(cleaned_item)

    return tasks


def collect_open_tasks_for_class(
    class_dir: Path,
    reference_date: Optional[datetime] = None,
) -> Tuple[List[str], List[str]]:
    """Sammelt offene Aufgaben aus direkten ``*_summary.md``-Dateien der beiden relevanten Semester.

    Durchsucht ausschließlich das vorherige und das aktuelle Semester direkt
    unterhalb von ``class_dir`` und ignoriert weitere Unterordner.

    Args:
        class_dir (Path): Wurzelordner einer definierten E-Mailklasse.
        reference_date (Optional[datetime]): Optionales Referenzdatum für Tests.

    Returns:
        Tuple[List[str], List[str]]: (Extrahierte Aufgaben, vorhandene Semesterordnernamen).
    """
    now = reference_date or datetime.now()
    previous_semester = get_previous_semester(now)
    current_semester = get_semester(now)
    target_semesters = [previous_semester, current_semester]

    existing_semesters: List[str] = []
    collected_tasks: List[str] = []

    for semester_name in target_semesters:
        semester_dir = class_dir / semester_name
        if not semester_dir.is_dir():
            continue
        existing_semesters.append(semester_name)
        for entry in sorted(semester_dir.iterdir(), key=lambda item: item.name.casefold()):
            if not entry.is_file() or not entry.name.endswith("_summary.md"):
                continue
            try:
                content = entry.read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                logger.warning(
                    "Summary-Datei konnte für TODO-Übersicht nicht gelesen werden: %s (%s)",
                    entry,
                    exc,
                )
                continue
            tasks = extract_open_tasks_from_markdown(content)
            if tasks:
                logger.debug(
                    "%d offene Aufgaben aus %s (%s) extrahiert.",
                    len(tasks),
                    entry.name,
                    semester_name,
                )
                collected_tasks.extend(tasks)

    return collected_tasks, existing_semesters


def parse_leading_date(task_text: str) -> Tuple[Optional[date], str]:
    """Extrahiert ein führendes Datum aus einer Aufgabe und normalisiert es auf ISO-Format.

    Args:
        task_text (str): Einzelner Aufgabentext ohne führendes Aufzählungszeichen.

    Returns:
        Tuple[Optional[date], str]: (Erkanntes Datum oder None, normalisierter Aufgabentext).
    """
    cleaned = task_text.strip()

    iso_match = _LEADING_ISO_DATE_PATTERN.match(cleaned)
    if iso_match:
        try:
            parsed = date(
                int(iso_match.group("year")),
                int(iso_match.group("month")),
                int(iso_match.group("day")),
            )
            rest = iso_match.group("rest").strip()
            return parsed, f"{parsed.isoformat()}: {rest}"
        except ValueError:
            pass

    german_match = _LEADING_GERMAN_DATE_PATTERN.match(cleaned)
    if german_match:
        year_value = int(german_match.group("year"))
        if year_value < 100:
            year_value += 2000
        try:
            parsed = date(
                year_value,
                int(german_match.group("month")),
                int(german_match.group("day")),
            )
            rest = german_match.group("rest").strip()
            return parsed, f"{parsed.isoformat()}: {rest}"
        except ValueError:
            pass

    return None, cleaned


def sort_todos_by_urgency(markdown_list_text: str) -> List[str]:
    """Sortiert eine Markdown-Aufgabenliste nach Dringlichkeit (frühestes Datum zuerst).

    Aufgaben mit erkanntem führendem Datum stehen aufsteigend sortiert oben
    (überfällige bzw. früheste Deadlines zuerst). Aufgaben ohne Datum folgen
    alphabetisch sortiert darunter. Exakte Dubletten werden entfernt.

    Args:
        markdown_list_text (str): Vom LLM zurückgegebene Aufgabenliste.

    Returns:
        List[str]: Sortierte, eindeutige Aufgabentexte ohne führendes ``- ``.
    """
    sortable_entries: List[Tuple[int, date, str, str]] = []
    seen: set[str] = set()

    for line in markdown_list_text.splitlines():
        item_match = _LIST_ITEM_PATTERN.match(line)
        if not item_match:
            continue
        raw_item = _OPEN_CHECKBOX_PATTERN.sub("", item_match.group("text").strip()).strip()
        if raw_item.casefold() in _PLACEHOLDER_VALUES:
            continue
        parsed_date, normalized_text = parse_leading_date(raw_item)
        dedupe_key = normalized_text.casefold()
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        if parsed_date is not None:
            sortable_entries.append((0, parsed_date, normalized_text.casefold(), normalized_text))
        else:
            sortable_entries.append((1, date.max, normalized_text.casefold(), normalized_text))

    sortable_entries.sort(key=lambda entry: (entry[0], entry[1], entry[2]))
    return [entry[3] for entry in sortable_entries]


def update_todos_overview_for_class(
    class_dir: Path,
    summarizer: Any,
    reference_date: Optional[datetime] = None,
    owner_name: Optional[str] = None,
) -> Optional[Path]:
    """Erstellt oder aktualisiert ``.todos_overview.md`` für einen E-Mailklassen-Ordner.

    Args:
        class_dir (Path): Wurzelordner der E-Mailklasse.
        summarizer (Any): Summarizer-Instanz mit ``consolidate_todos``.
        reference_date (Optional[datetime]): Optionales Referenzdatum für Tests.
        owner_name (Optional[str]): Optionaler Name des Tool-Besitzers zur Filterung der Aufgaben.

    Returns:
        Optional[Path]: Pfad zur geschriebenen ``.todos_overview.md`` oder None,
        wenn keine relevanten Semesterordner vorhanden sind, die bestehende
        Übersicht mindestens so neu wie ihre Summary-Quellen ist oder das LLM
        fehlschlägt.
    """
    if not class_dir.is_dir():
        return None

    now = reference_date or datetime.now()
    raw_tasks, existing_semesters = collect_open_tasks_for_class(class_dir, reference_date=now)
    if not existing_semesters:
        logger.debug(
            "Keine aktuellen/vorherigen Semesterordner in %s gefunden; überspringe %s.",
            class_dir,
            TODOS_OVERVIEW_FILENAME,
        )
        return None

    overview_path = class_dir / TODOS_OVERVIEW_FILENAME
    summary_paths = [
        summary_path
        for semester_name in existing_semesters
        for summary_path in (class_dir / semester_name).iterdir()
        if summary_path.is_file() and summary_path.name.endswith("_summary.md")
    ]
    if overview_path.is_file() and summary_paths:
        try:
            newest_summary_mtime = max(path.stat().st_mtime for path in summary_paths)
            if overview_path.stat().st_mtime >= newest_summary_mtime:
                logger.info(
                    "TODO-Übersicht ist nicht älter als die neueste Summary; überspringe Aktualisierung: %s",
                    overview_path,
                )
                return None
        except OSError as exc:
            logger.warning(
                "Zeitstempel für TODO-Aktualitätsprüfung konnten nicht gelesen werden; "
                "Übersicht wird vorsichtshalber aktualisiert: %s (%s)",
                overview_path,
                exc,
            )

    header_lines = [
        f"# Offene Aufgaben: {class_dir.name}",
        "",
        f"Stand: {now.strftime('%Y-%m-%d %H:%M')}",
        f"Berücksichtigte Semester: {', '.join(existing_semesters)}",
    ]
    if isinstance(owner_name, str) and owner_name.strip():
        header_lines.append(f"Zuständig: {owner_name.strip()}")
    header_lines.append("")

    if not raw_tasks:
        content = "\n".join(header_lines + ["Keine offenen Aufgaben."]) + "\n"
        overview_path.write_text(content, encoding="utf-8")
        logger.info("TODO-Übersicht aktualisiert (keine offenen Aufgaben): %s", overview_path)
        return overview_path

    if isinstance(owner_name, str) and owner_name.strip():
        consolidated = summarizer.consolidate_todos(
            class_dir.name, raw_tasks, owner_name=owner_name.strip()
        )
    else:
        consolidated = summarizer.consolidate_todos(class_dir.name, raw_tasks)
    if not consolidated or not consolidated.strip():
        logger.warning(
            "LLM-Konsolidierung für %s lieferte kein Ergebnis; bestehende %s bleibt unverändert.",
            class_dir,
            TODOS_OVERVIEW_FILENAME,
        )
        return None

    sorted_tasks = sort_todos_by_urgency(consolidated)
    if not sorted_tasks:
        body_lines = ["Keine offenen Aufgaben."]
    else:
        body_lines = [f"- {task}" for task in sorted_tasks]

    content = "\n".join(header_lines + body_lines) + "\n"
    overview_path.write_text(content, encoding="utf-8")
    logger.info(
        "TODO-Übersicht aktualisiert (%d Einträge aus %d Rohaufgaben): %s",
        len(sorted_tasks),
        len(raw_tasks),
        overview_path,
    )
    return overview_path
