"""E-Mail-Tagging-Logik: Vorschlagen, Konsolidieren, Prüfen und finales Labeln."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta
import json
import logging
from pathlib import Path
import re
from typing import Any, Iterable, Optional

import yaml

from mcp_university.config import get_config
from mcp_university.metadata.tag_store import EmailTagStore, normalize_tag_key
from mcp_university.utils.email_label_manifest import email_filename_id
from mcp_university.utils.llm_client_wrapper import LLMClientWrapper

logger = logging.getLogger(__name__)

TAGS_SUGGESTIONS_FILENAME = ".tags_suggestions.md"
DEFAULT_EMAIL_TAGS_DB_NAME = "email_tags.db"
DEFAULT_MONTHS_BACK = 6
DEFAULT_TARGET_TAG_COUNT = 20
DEFAULT_MIN_KEEP_COUNT = 30
DEFAULT_TAGS_PER_EMAIL = 3
TAG_SUGGESTIONS_MAX_AGE = timedelta(weeks=2)
SUPPORTED_MAIL_EXTENSIONS = {".eml", ".msg"}

_CODE_FENCE_PATTERN = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)
_APPROVED_TAG_PATTERN = re.compile(r"^\s*-\s*\[[xX]\]\s*(?P<tag>.+?)\s*$")
_ANY_TAG_PATTERN = re.compile(r"^\s*-\s*\[(?P<checked>[ xX])\]\s*(?P<tag>.+?)\s*$")
_ANNOTATION_SUFFIX_PATTERN = re.compile(r"\s*\([^)]*(?:×|x\b|Pflicht|Vorkommen)[^)]*\)\s*$", re.IGNORECASE)
_EQUIVALENCE_LINE_PATTERN = re.compile(r"^\s*-\s*\*\*(?P<new_tag>.+?)\*\*\s*:\s*(?P<old_tags>.+?)\s*$")
_HEADING_PATTERN = re.compile(r"^#{1,6}\s+(?P<title>.+?)\s*$")


def default_email_tags_db_path() -> Path:
    """Gibt den Standardpfad zur SQLite-Datenbank für E-Mail-Tags zurück.

    Returns:
        Path: Pfad unter ``data/metadata/email_tags.db``.
    """
    return get_config().data_dir / "metadata" / DEFAULT_EMAIL_TAGS_DB_NAME


def clean_tag_display(raw_tag: str) -> str:
    """Bereinigt einen einzelnen Tag-Text für die Anzeige und Speicherung.

    Args:
        raw_tag: Roher Tag-Text vom LLM oder aus Markdown.

    Returns:
        Bereinigter Tag-Text ohne führende Nummerierung, Anführungszeichen oder
        überflüssige Leerzeichen.
    """
    cleaned = str(raw_tag or "").strip()
    cleaned = re.sub(r"^\s*(?:[-*+]|\d+[\.\)])\s*", "", cleaned)
    cleaned = cleaned.strip("`\"'“”„‚’.,;:")
    cleaned = " ".join(cleaned.split())
    return cleaned


def parse_email_date(value: Any) -> Optional[datetime]:
    """Wandelt ein Parserdatum in ein naives ``datetime``-Objekt um.

    Args:
        value: Datumswert als ``datetime``, ISO-String oder deutsches Datumsformat.

    Returns:
        Naives ``datetime``-Objekt oder ``None``, wenn kein Datum erkannt wurde.
    """
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        pass
    for format_string in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d",
        "%d.%m.%Y %H:%M:%S",
        "%d.%m.%Y %H:%M",
        "%d.%m.%Y",
    ):
        try:
            candidate = text[: len(format_string) + 4]
            return datetime.strptime(candidate.strip(), format_string)
        except ValueError:
            continue
    return None


def load_class_paths(paths_config: Optional[Path] = None) -> dict[str, Path]:
    """Lädt alle E-Mailklassen und ihre Ordnerpfade aus ``classifier_paths.yaml``.

    Args:
        paths_config: Optionaler expliziter Pfad zur YAML-Konfigurationsdatei.

    Returns:
        Zuordnung ``klassenname -> ordnerpfad``.
    """
    config_file = paths_config or (get_config().config_dir / "classifier_paths.yaml")
    if not config_file.exists():
        logger.warning("Konfigurationsdatei nicht gefunden: %s", config_file)
        return {}
    raw_data = yaml.safe_load(config_file.read_text(encoding="utf-8")) or {}
    class_paths_raw = raw_data.get("class_paths") or {}
    class_paths: dict[str, Path] = {}
    for class_name, raw_path in class_paths_raw.items():
        if not raw_path:
            continue
        class_paths[str(class_name)] = Path(str(raw_path))
    return class_paths


def extract_email_body(mail_path: Path, mail_parser: Any, max_chars: int = 2500) -> str:
    """Liest den E-Mail-Text und kürzt ihn auf eine LLM-freundliche Länge.

    Args:
        mail_path: Pfad zur ``.eml``- oder ``.msg``-Datei.
        mail_parser: Instanz von ``MailParser``.
        max_chars: Maximale Zeichenanzahl des zurückgegebenen Textes.

    Returns:
        Extrahierter und ggf. gekürzter E-Mail-Text.
    """
    text = ""
    try:
        parsed = mail_parser.parse(mail_path)
        if parsed:
            text = str(parsed)
    except Exception as exc:
        logger.debug("E-Mail-Inhalt konnte nicht über parse() gelesen werden: %s (%s)", mail_path, exc)
    if not text.strip():
        try:
            details = mail_parser.get_email_details(mail_path)
            if isinstance(details, dict):
                text = str(details.get("body") or details.get("text") or "")
        except Exception as exc:
            logger.debug("E-Mail-Details konnten nicht gelesen werden: %s (%s)", mail_path, exc)
    normalized = " ".join(text.split())
    if len(normalized) > max_chars:
        return normalized[:max_chars] + " ..."
    return normalized


def collect_recent_emails(
    class_dir: Path,
    mail_parser: Any,
    months: int = DEFAULT_MONTHS_BACK,
    reference_date: Optional[datetime] = None,
) -> list[dict[str, Any]]:
    """Sammelt alle E-Mails der letzten ``months`` Monate in einem Klassenordner.

    Args:
        class_dir: Wurzelordner der E-Mailklasse.
        mail_parser: Instanz von ``MailParser`` mit ``get_email_details`` und ``parse``.
        months: Zeitraum in Monaten rückwirkend ab ``reference_date``.
        reference_date: Optionales Referenzdatum (Standard: jetzt).

    Returns:
        Liste von E-Mail-Dictionaries mit ``path``, ``subject``, ``mail_date`` und ``body``.
    """
    if not class_dir.is_dir():
        return []
    now = (reference_date or datetime.now()).replace(tzinfo=None)
    cutoff_date = now - timedelta(days=int(round(months * 30.5)))

    recent_emails: list[dict[str, Any]] = []
    for candidate_path in sorted(class_dir.rglob("*"), key=lambda item: str(item).casefold()):
        if not candidate_path.is_file():
            continue
        if candidate_path.suffix.lower() not in SUPPORTED_MAIL_EXTENSIONS:
            continue

        subject = ""
        parsed_date: Optional[datetime] = None
        try:
            details = mail_parser.get_email_details(candidate_path)
            if isinstance(details, dict):
                subject = str(details.get("subject") or "").strip()
                parsed_date = parse_email_date(details.get("date"))
        except Exception as exc:
            logger.debug("Mailmetadaten nicht lesbar für %s: %s", candidate_path, exc)

        if parsed_date is None:
            try:
                parsed_date = datetime.fromtimestamp(candidate_path.stat().st_mtime)
            except OSError as exc:
                logger.warning("Dateizeit konnte nicht gelesen werden für %s: %s", candidate_path, exc)
                continue

        if parsed_date < cutoff_date:
            continue

        body = extract_email_body(candidate_path, mail_parser)
        recent_emails.append(
            {
                "path": candidate_path,
                "subject": subject or candidate_path.stem,
                "mail_date": parsed_date.isoformat(),
                "body": body,
            }
        )

    return recent_emails


def _extract_json_payload(response_text: str) -> Any:
    """Extrahiert ein JSON-Objekt oder -Array aus einer LLM-Antwort.

    Args:
        response_text: Rohe Textantwort des LLM.

    Returns:
        Geparstes Python-Objekt (dict oder list) oder ``None``.
    """
    text = (response_text or "").strip()
    if not text:
        return None
    fence_match = _CODE_FENCE_PATTERN.search(text)
    if fence_match:
        text = fence_match.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    for opener, closer in (("{", "}"), ("[", "]")):
        start = text.find(opener)
        end = text.rfind(closer)
        if start != -1 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                continue
    return None


def suggest_tags_for_email(
    subject: str,
    body: str,
    llm_client: LLMClientWrapper,
    max_tags: int = DEFAULT_TAGS_PER_EMAIL,
) -> list[str]:
    """Lässt das lokale LLM genau drei prägnante deutsche Tags für eine Mail vorschlagen.

    Args:
        subject: Betreff der E-Mail.
        body: Textinhalt der E-Mail.
        llm_client: Konfigurierter ``LLMClientWrapper``.
        max_tags: Anzahl gewünschter Tags pro E-Mail (Standard: 3).

    Returns:
        Liste mit bis zu ``max_tags`` eindeutigen deutschen Schlagwörtern.
    """
    system_prompt = (
        "Du bist ein präziser Assistent zur Verschlagwortung akademischer E-Mails "
        "auf Deutsch. Antworte ausschließlich mit einem gültigen JSON-Array aus "
        f"genau {max_tags} kurzen, aussagekräftigen deutschen Tags (1 bis 3 Wörter)."
    )
    user_prompt = (
        f"Schlage genau {max_tags} deutsche Schlagwörter (Tags) für diese E-Mail vor.\n"
        f"Gib ausschließlich ein JSON-Array zurück, z. B. [\"Tag 1\", \"Tag 2\", \"Tag 3\"].\n\n"
        f"Betreff: {subject}\n"
        f"Inhalt:\n{body}"
    )

    response = llm_client.chat(
        messages=[{"role": "user", "content": user_prompt}],
        system_prompt=system_prompt,
    )
    raw_content = str((response.get("message") or {}).get("content") or "")
    parsed = _extract_json_payload(raw_content)

    candidates: list[str] = []
    if isinstance(parsed, list):
        candidates = [str(item) for item in parsed]
    elif isinstance(parsed, dict) and isinstance(parsed.get("tags"), list):
        candidates = [str(item) for item in parsed["tags"]]
    else:
        for line in raw_content.splitlines():
            line_cleaned = line.strip()
            if not line_cleaned:
                continue
            if "," in line_cleaned and len(raw_content.splitlines()) == 1:
                candidates.extend(line_cleaned.split(","))
            else:
                candidates.append(line_cleaned)

    result: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        cleaned = clean_tag_display(candidate)
        if not cleaned:
            continue
        key = normalize_tag_key(cleaned)
        if key in seen:
            continue
        seen.add(key)
        result.append(cleaned)
        if len(result) >= max_tags:
            break
    return result


def count_and_deduplicate_tags(tag_lists: Iterable[Iterable[str]]) -> list[tuple[str, int]]:
    """Prüft gesammelte Tags auf Duplikate und zählt ihre Häufigkeit.

    Groß-/Kleinschreibung und überflüssige Leerzeichen werden normalisiert. Als
    Anzeigename wird die am häufigsten verwendete Schreibweise beibehalten.

    Args:
        tag_lists: Sammlungen von temporären Tags je E-Mail.

    Returns:
        Liste von ``(Tag, Häufigkeit)``, absteigend nach Häufigkeit und dann
        alphabetisch sortiert.
    """
    counts: Counter[str] = Counter()
    display_variants: dict[str, Counter[str]] = defaultdict(Counter)

    for tag_list in tag_lists:
        for raw_tag in tag_list:
            cleaned = clean_tag_display(raw_tag)
            if not cleaned:
                continue
            key = normalize_tag_key(cleaned)
            counts[key] += 1
            display_variants[key][cleaned] += 1

    entries: list[tuple[str, int]] = []
    for key, total_count in counts.items():
        preferred_display = display_variants[key].most_common(1)[0][0]
        entries.append((preferred_display, total_count))

    entries.sort(key=lambda item: (-item[1], item[0].casefold()))
    return entries


def consolidate_tags_with_llm(
    email_class: str,
    tag_counts: list[tuple[str, int]],
    llm_client: LLMClientWrapper,
    target_tag_count: int = DEFAULT_TARGET_TAG_COUNT,
    min_keep_count: int = DEFAULT_MIN_KEEP_COUNT,
    existing_tags: Optional[list[str]] = None,
    locked_tags: Optional[list[str]] = None,
    locked_equivalence: Optional[dict[str, list[str]]] = None,
) -> tuple[list[str], dict[str, list[str]]]:
    """Verdichtet alle temporären Tags einer Klasse auf ca. 20 finale Tags samt Äquivalenzliste.

    Tags, die mindestens ``min_keep_count``-mal (Standard: 30) vorkommen, werden
    verbindlich als finale Tags übernommen. Seltenere ähnliche Tags werden durch
    allgemeinere Oberbegriffe zusammengefasst.

    Args:
        email_class: Name der E-Mailklasse.
        tag_counts: Deduplizierte Liste ``(Tag, Häufigkeit)``.
        llm_client: Konfigurierter ``LLMClientWrapper``.
        target_tag_count: Gewünschte Anzahl finaler Tags (Standard: 20).
        min_keep_count: Schwellwert, ab dem ein Tag zwingend erhalten bleibt (Standard: 30).
        existing_tags: Bereits in der Vorschlagsdatei vorhandene Tags.
        locked_tags: Bereits mit ``[x]`` bestätigte, unveränderliche Tags.
        locked_equivalence: Äquivalenzzuordnungen bestätigter Tags, die erhalten bleiben.

    Returns:
        Tupel ``(final_tags, equivalence_map)``, wobei ``equivalence_map`` jedem
        neuen finalen Tag die Liste der zugeordneten alten Tags zuweist.
    """
    if not tag_counts:
        return [], {}

    pinned_tags = [tag for tag, count in tag_counts if count >= min_keep_count]
    existing_tags = existing_tags or []
    locked_tags = locked_tags or []
    locked_equivalence = locked_equivalence or {}
    all_old_tags = [tag for tag, _ in tag_counts]
    old_by_key = {normalize_tag_key(tag): tag for tag in all_old_tags}

    formatted_counts = "\n".join(
        f"- {tag} ({count}x){' [PFLICHT-TAG]' if count >= min_keep_count else ''}"
        for tag, count in tag_counts
    )
    pinned_instruction = (
        f"Folgende Tags kamen mindestens {min_keep_count}-mal vor und MÜSSEN unverändert "
        f"in den finalen Tags enthalten sein: {', '.join(pinned_tags)}."
        if pinned_tags
        else f"Kein einzelnes Tag erreichte {min_keep_count} Nennungen."
    )

    system_prompt = (
        "Du bist ein Experte für Taxonomien und E-Mail-Kategorisierung an einer "
        "deutschen Hochschule. Antworte ausschließlich auf Deutsch und gib "
        "ausschließlich ein gültiges JSON-Objekt ohne zusätzlichen Fließtext zurück."
    )
    user_prompt = (
        f"Fasse die folgenden temporären Tags der E-Mailklasse '{email_class}' zu genau "
        f"{target_tag_count} finalen, etwas allgemeineren deutschen Tags zusammen.\n"
        f"{pinned_instruction}\n"
        "Die folgende Liste enthält bereits vorhandene finale Tags aus der bisherigen "
        "Vorschlagsdatei. Tags mit [x] sind vom Nutzer bestätigt und MÜSSEN mit exakt "
        "demselben Namen und derselben Bedeutung erhalten bleiben. Tags mit [ ] dürfen "
        "vom LLM geändert, zusammengefasst oder entfernt werden.\n"
        f"Bereits vorhandene Tags: {', '.join(existing_tags) or '(keine)'}\n"
        f"Unveränderlich bestätigte Tags: {', '.join(locked_tags) or '(keine)'}\n"
        "Ein neues Tag darf nur vorgeschlagen werden, wenn es wegen eines wirklich "
        "wichtigen, in den neuen E-Mails erkennbaren Themas unbedingt erforderlich ist.\n"
        "Tags, die nur einmal oder selten vorkamen, aber ähnliches beschreiben, "
        "sollen durch ein passendes allgemeineres Tag abgebildet werden.\n"
        "Gib zusätzlich eine vollständige Äquivalenzliste zurück, die jedem neuen Tag "
        "alle zugeordneten alten Tags zuweist. Jedes alte Tag muss genau einem neuen Tag "
        "zugeordnet sein.\n\n"
        "Erwartetes JSON-Format:\n"
        "{\n"
        '  "final_tags": ["Tag 1", "Tag 2"],\n'
        '  "equivalence": {\n'
        '    "Tag 1": ["altes Tag A", "altes Tag B"],\n'
        '    "Tag 2": ["altes Tag C"]\n'
        "  }\n"
        "}\n\n"
        f"Gesammelte Tags mit Häufigkeit:\n{formatted_counts}"
    )

    response = llm_client.chat(
        messages=[{"role": "user", "content": user_prompt}],
        system_prompt=system_prompt,
    )
    raw_content = str((response.get("message") or {}).get("content") or "")
    parsed = _extract_json_payload(raw_content)

    llm_final_tags: list[str] = []
    llm_equivalence: dict[str, list[str]] = {}
    if isinstance(parsed, dict):
        raw_final = parsed.get("final_tags")
        if isinstance(raw_final, list):
            llm_final_tags = [clean_tag_display(item) for item in raw_final if clean_tag_display(item)]
        raw_equiv = parsed.get("equivalence")
        if isinstance(raw_equiv, dict):
            for raw_new_tag, raw_old_list in raw_equiv.items():
                new_tag = clean_tag_display(str(raw_new_tag))
                if not new_tag:
                    continue
                if isinstance(raw_old_list, list):
                    llm_equivalence[new_tag] = [
                        clean_tag_display(str(old_item))
                        for old_item in raw_old_list
                        if clean_tag_display(str(old_item))
                    ]
                elif isinstance(raw_old_list, str) and clean_tag_display(raw_old_list):
                    llm_equivalence[new_tag] = [clean_tag_display(raw_old_list)]

    if not llm_final_tags:
        logger.warning(
            "LLM lieferte keine gültigen finalen Tags für '%s'; nutze die %d häufigsten Tags als Fallback.",
            email_class,
            target_tag_count,
        )
        llm_final_tags = [tag for tag, _ in tag_counts[:target_tag_count]]

    # Pflicht-Tags (>= min_keep_count) verbindlich sicherstellen
    final_tags: list[str] = []
    final_keys: set[str] = set()
    for pinned_tag in [*locked_tags, *pinned_tags]:
        key = normalize_tag_key(pinned_tag)
        if key not in final_keys:
            final_tags.append(pinned_tag)
            final_keys.add(key)

    max_allowed = max(target_tag_count, len(final_tags))
    for candidate in llm_final_tags:
        key = normalize_tag_key(candidate)
        if key in final_keys:
            continue
        if len(final_tags) >= max_allowed:
            break
        final_tags.append(candidate)
        final_keys.add(key)

    final_display_by_key = {normalize_tag_key(tag): tag for tag in final_tags}

    # Äquivalenzliste normalisieren und sicherstellen, dass jedes alte Tag erfasst ist
    equivalence_map: dict[str, list[str]] = {
        tag: list(locked_equivalence.get(tag, [])) for tag in final_tags
    }
    assigned_old_keys: set[str] = {
        normalize_tag_key(old_tag)
        for tag in locked_tags
        for old_tag in locked_equivalence.get(tag, [])
    }

    for raw_new_tag, old_list in llm_equivalence.items():
        new_key = normalize_tag_key(raw_new_tag)
        canonical_new_tag = final_display_by_key.get(new_key)
        if canonical_new_tag is None:
            continue
        for old_tag in old_list:
            old_key = normalize_tag_key(old_tag)
            if old_key in assigned_old_keys:
                continue
            canonical_old = old_by_key.get(old_key, old_tag)
            equivalence_map[canonical_new_tag].append(canonical_old)
            assigned_old_keys.add(old_key)

    # Nicht vom LLM zugeordnete alte Tags deterministisch ergänzen
    for old_tag, _ in tag_counts:
        old_key = normalize_tag_key(old_tag)
        if old_key in assigned_old_keys:
            continue
        if old_key in final_display_by_key:
            target_new = final_display_by_key[old_key]
            equivalence_map[target_new].append(old_tag)
            assigned_old_keys.add(old_key)
        else:
            equivalence_map.setdefault(old_tag, []).append(old_tag)
            assigned_old_keys.add(old_key)

    # Leere Listen sauber entfernen, falls sie nicht in final_tags sind
    for new_tag in list(equivalence_map.keys()):
        if not equivalence_map[new_tag] and normalize_tag_key(new_tag) not in final_keys:
            del equivalence_map[new_tag]

    return final_tags, equivalence_map


def write_tags_suggestions_markdown(
    class_dir: Path,
    email_class: str,
    final_tags: list[str],
    equivalence_map: dict[str, list[str]],
    tag_counts: list[tuple[str, int]],
    mail_count: int,
    months: int = DEFAULT_MONTHS_BACK,
    min_keep_count: int = DEFAULT_MIN_KEEP_COUNT,
    reference_date: Optional[datetime] = None,
    locked_tags: Optional[list[str]] = None,
) -> Path:
    """Schreibt die Tag-Vorschläge und Äquivalenzliste nach ``.tags_suggestions.md``.

    Args:
        class_dir: Wurzelordner der E-Mailklasse.
        email_class: Name der E-Mailklasse.
        final_tags: Vorgeschlagene finale Tags (typischerweise 20).
        equivalence_map: Zuordnung ``neues_tag -> [alte_tags]``.
        tag_counts: Häufigkeitsliste der ursprünglichen temporären Tags.
        mail_count: Anzahl analysierter E-Mails.
        months: Berücksichtigter Zeitraum in Monaten.
        min_keep_count: Schwellwert für Pflicht-Tags.
        reference_date: Optionales Referenzdatum für den Zeitstempel.
        locked_tags: Bereits bestätigte Tags, die weiterhin mit ``[x]`` erscheinen.

    Returns:
        Path: Pfad zur geschriebenen ``.tags_suggestions.md``.
    """
    class_dir.mkdir(parents=True, exist_ok=True)
    suggestions_path = class_dir / TAGS_SUGGESTIONS_FILENAME
    now = reference_date or datetime.now()
    count_by_key = {normalize_tag_key(tag): count for tag, count in tag_counts}
    locked_tags = locked_tags or []
    locked_keys = {normalize_tag_key(tag) for tag in locked_tags}
    ordered_tags = list(locked_tags)
    ordered_keys = set(locked_keys)
    for tag in final_tags:
        if normalize_tag_key(tag) not in ordered_keys:
            ordered_tags.append(tag)
            ordered_keys.add(normalize_tag_key(tag))

    lines = [
        f"# Tag-Vorschläge: {email_class}",
        "",
        f"Stand: {now.strftime('%Y-%m-%d %H:%M')}",
        f"Zeitraum: letzte {months} Monate",
        f"Analysierte E-Mails: {mail_count}",
        f"Eindeutige temporäre Tags: {len(tag_counts)}",
        "",
        "> Prüfe die vorgeschlagenen Tags. Markiere alle freigegebenen Tags mit `[x]`",
        "> (optional kannst du den Tag-Namen direkt anpassen) und führe anschließend",
        "> `python scripts/apply_email_tags.py` aus, um die temporären Tags in der",
        "> Datenbank durch die finalen Tags zu überschreiben.",
        "",
        "## Vorgeschlagene finale Tags",
        "",
    ]

    if not final_tags:
        lines.append("Keine Tags vorgeschlagen.")
    else:
        for tag in ordered_tags:
            raw_count = count_by_key.get(normalize_tag_key(tag), 0)
            checkbox = "x" if normalize_tag_key(tag) in locked_keys else " "
            if raw_count >= min_keep_count:
                lines.append(f"- [{checkbox}] {tag} ({raw_count}x, Pflicht-Tag)")
            elif raw_count > 0:
                lines.append(f"- [{checkbox}] {tag} ({raw_count}x direkt)")
            else:
                lines.append(f"- [{checkbox}] {tag}")

    lines.extend(["", "## Äquivalenzliste (Neues Tag -> Alte Tags)", ""])
    if not equivalence_map:
        lines.append("Keine Zuordnungen vorhanden.")
    else:
        for new_tag, old_tags in equivalence_map.items():
            joined_old = ", ".join(old_tags) if old_tags else "-"
            lines.append(f"- **{new_tag}**: {joined_old}")

    lines.extend(["", "## Häufigkeit der ursprünglichen temporären Tags", ""])
    if not tag_counts:
        lines.append("Keine temporären Tags gefunden.")
    else:
        lines.append("| Tag | Häufigkeit |")
        lines.append("| --- | ---: |")
        for tag, count in tag_counts:
            lines.append(f"| {tag} | {count} |")

    suggestions_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return suggestions_path


def parse_tags_suggestions_state(
    suggestions_path: Path,
) -> tuple[list[str], list[str], dict[str, list[str]]]:
    """Liest alle vorhandenen Tags, bestätigte Tags und Äquivalenzzuordnungen.

    Args:
        suggestions_path: Pfad zur Vorschlagsdatei.

    Returns:
        Tupel aus allen Tags, bestätigten Tags und Äquivalenzliste.
    """
    if not suggestions_path.exists():
        return [], [], {}
    all_tags: list[str] = []
    locked_tags: list[str] = []
    equivalence_map: dict[str, list[str]] = {}
    current_section = ""
    for line in suggestions_path.read_text(encoding="utf-8").splitlines():
        heading_match = _HEADING_PATTERN.match(line)
        if heading_match:
            title = heading_match.group("title").casefold()
            current_section = (
                "tags" if "vorgeschlagene finale tags" in title
                else "equivalence" if "äquivalenzliste" in title
                else "other"
            )
            continue
        if current_section == "tags":
            tag_match = _ANY_TAG_PATTERN.match(line)
            if not tag_match:
                continue
            tag = clean_tag_display(_ANNOTATION_SUFFIX_PATTERN.sub("", tag_match.group("tag")))
            if not tag or normalize_tag_key(tag) in {normalize_tag_key(item) for item in all_tags}:
                continue
            all_tags.append(tag)
            if tag_match.group("checked").casefold() == "x":
                locked_tags.append(tag)
        elif current_section == "equivalence":
            eq_match = _EQUIVALENCE_LINE_PATTERN.match(line)
            if eq_match:
                new_tag = clean_tag_display(eq_match.group("new_tag"))
                old_raw = eq_match.group("old_tags").strip()
                equivalence_map[new_tag] = [] if old_raw == "-" else [
                    clean_tag_display(part) for part in old_raw.split(",") if clean_tag_display(part)
                ]
    return all_tags, locked_tags, equivalence_map


def parse_tags_suggestions_markdown(
    suggestions_path: Path,
) -> tuple[list[str], dict[str, list[str]]]:
    """Liest freigegebene Tags (``[x]``) und die Äquivalenzliste aus ``.tags_suggestions.md``.

    Args:
        suggestions_path: Pfad zur ``.tags_suggestions.md``.

    Returns:
        Tupel ``(approved_tags, equivalence_map)``.
    """
    if not suggestions_path.exists():
        return [], {}

    approved_tags: list[str] = []
    approved_keys: set[str] = set()
    equivalence_map: dict[str, list[str]] = {}
    current_section = ""

    content = suggestions_path.read_text(encoding="utf-8")
    for line in content.splitlines():
        heading_match = _HEADING_PATTERN.match(line)
        if heading_match:
            title = heading_match.group("title").casefold()
            if "vorgeschlagene finale tags" in title:
                current_section = "tags"
            elif "äquivalenzliste" in title:
                current_section = "equivalence"
            else:
                current_section = "other"
            continue

        if current_section == "tags":
            tag_match = _APPROVED_TAG_PATTERN.match(line)
            if not tag_match:
                continue
            raw_tag = _ANNOTATION_SUFFIX_PATTERN.sub("", tag_match.group("tag")).strip()
            cleaned_tag = clean_tag_display(raw_tag)
            if not cleaned_tag:
                continue
            key = normalize_tag_key(cleaned_tag)
            if key not in approved_keys:
                approved_tags.append(cleaned_tag)
                approved_keys.add(key)

        elif current_section == "equivalence":
            eq_match = _EQUIVALENCE_LINE_PATTERN.match(line)
            if not eq_match:
                continue
            new_tag = clean_tag_display(eq_match.group("new_tag"))
            if not new_tag:
                continue
            old_raw = eq_match.group("old_tags").strip()
            if old_raw == "-":
                equivalence_map[new_tag] = []
                continue
            old_items = [
                clean_tag_display(part)
                for part in old_raw.split(",")
                if clean_tag_display(part)
            ]
            equivalence_map[new_tag] = old_items

    return approved_tags, equivalence_map


def generate_tag_suggestions_for_class(
    email_class: str,
    class_dir: Path,
    mail_parser: Any,
    llm_client: LLMClientWrapper,
    tag_store: EmailTagStore,
    months: int = DEFAULT_MONTHS_BACK,
    target_tag_count: int = DEFAULT_TARGET_TAG_COUNT,
    min_keep_count: int = DEFAULT_MIN_KEEP_COUNT,
    tags_per_email: int = DEFAULT_TAGS_PER_EMAIL,
    reference_date: Optional[datetime] = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Erzeugt temporäre Mail-Tags, konsolidiert sie und schreibt ``.tags_suggestions.md``.

    Args:
        email_class: Name der E-Mailklasse.
        class_dir: Wurzelordner der E-Mailklasse.
        mail_parser: Instanz von ``MailParser``.
        llm_client: Konfigurierter ``LLMClientWrapper``.
        tag_store: Persistenter ``EmailTagStore``.
        months: Zeitraum in Monaten rückwirkend.
        target_tag_count: Zielanzahl finaler Tags (Standard: 20).
        min_keep_count: Schwellwert für Pflicht-Tags (Standard: 30).
        tags_per_email: Anzahl temporärer Tags pro E-Mail (Standard: 3).
        reference_date: Optionales Referenzdatum.
        dry_run: Wenn ``True``, keine Schreibvorgänge in DB oder Datei.

    Returns:
        Zusammenfassungsdictionary des Durchlaufs.
    """
    now = reference_date or datetime.now()
    suggestions_path = class_dir / TAGS_SUGGESTIONS_FILENAME
    existing_tags, locked_tags, locked_equivalence = parse_tags_suggestions_state(suggestions_path)
    if suggestions_path.is_file():
        try:
            suggestions_modified_at = datetime.fromtimestamp(
                suggestions_path.stat().st_mtime
            )
            if suggestions_modified_at >= now - TAG_SUGGESTIONS_MAX_AGE:
                logger.info(
                    "Tag-Vorschläge für '%s' sind höchstens zwei Wochen alt; "
                    "überspringe Aktualisierung: %s",
                    email_class,
                    suggestions_path,
                )
                return {
                    "email_class": email_class,
                    "mail_count": 0,
                    "total_temp_tags": 0,
                    "unique_temp_tags": 0,
                    "final_tags": [],
                    "suggestions_path": str(suggestions_path),
                    "status": "skipped_fresh",
                }
        except OSError as exc:
            logger.warning(
                "Zeitstempel der Tag-Vorschläge konnte nicht gelesen werden; "
                "Datei wird vorsichtshalber aktualisiert: %s (%s)",
                suggestions_path,
                exc,
            )

    recent_emails = collect_recent_emails(
        class_dir=class_dir,
        mail_parser=mail_parser,
        months=months,
        reference_date=reference_date,
    )
    if not recent_emails:
        logger.info("Keine E-Mails der letzten %d Monate in Klasse '%s' (%s).", months, email_class, class_dir)
        return {
            "email_class": email_class,
            "mail_count": 0,
            "total_temp_tags": 0,
            "unique_temp_tags": 0,
            "final_tags": [],
            "suggestions_path": None,
        }

    collected_tag_lists: list[list[str]] = []
    for email_item in recent_emails:
        mail_path = email_item["path"]
        subject = email_item["subject"]
        body = email_item["body"]
        mail_date = email_item["mail_date"]

        suggested_tags = suggest_tags_for_email(
            subject=subject,
            body=body,
            llm_client=llm_client,
            max_tags=tags_per_email,
        )
        if not suggested_tags:
            logger.debug("Keine temporären Tags für %s erhalten.", mail_path)
            continue

        collected_tag_lists.append(suggested_tags)
        if not dry_run:
            tag_store.save_temporary_tags(
                email_id=email_filename_id(mail_path),
                file_path=str(mail_path),
                email_class=email_class,
                tags=suggested_tags,
                subject=subject,
                mail_date=mail_date,
            )

    tag_counts = count_and_deduplicate_tags(collected_tag_lists)
    total_temp_tags = sum(count for _, count in tag_counts)
    final_tags, equivalence_map = consolidate_tags_with_llm(
        email_class=email_class,
        tag_counts=tag_counts,
        llm_client=llm_client,
        target_tag_count=target_tag_count,
        min_keep_count=min_keep_count,
        existing_tags=existing_tags,
        locked_tags=locked_tags,
        locked_equivalence=locked_equivalence,
    )

    if not dry_run:
        tag_store.save_tag_equivalence(email_class, equivalence_map)
        suggestions_path = write_tags_suggestions_markdown(
            class_dir=class_dir,
            email_class=email_class,
            final_tags=final_tags,
            equivalence_map=equivalence_map,
            tag_counts=tag_counts,
            mail_count=len(recent_emails),
            months=months,
            min_keep_count=min_keep_count,
            reference_date=reference_date,
            locked_tags=locked_tags,
        )
        tag_store.record_suggestion_run(
            email_class=email_class,
            class_dir=str(class_dir),
            mail_count=len(recent_emails),
            total_temp_tags=total_temp_tags,
            unique_temp_tags=len(tag_counts),
            suggestions_path=str(suggestions_path),
            status="suggested",
        )
        logger.info(
            "Tag-Vorschläge erstellt für '%s' (%d Mails, %d eindeutige Tags -> %d finale Tags): %s",
            email_class,
            len(recent_emails),
            len(tag_counts),
            len(final_tags),
            suggestions_path,
        )

    return {
        "email_class": email_class,
        "mail_count": len(recent_emails),
        "total_temp_tags": total_temp_tags,
        "unique_temp_tags": len(tag_counts),
        "final_tags": final_tags,
        "equivalence_map": equivalence_map,
        "suggestions_path": str(suggestions_path) if suggestions_path else None,
    }


def apply_approved_tags_for_class(
    email_class: str,
    class_dir: Path,
    tag_store: EmailTagStore,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Übernimmt freigegebene Tags aus ``.tags_suggestions.md`` und überschreibt temporäre Tags.

    Wird eine E-Mail über zwei verschiedene temporäre Tags auf dasselbe finale
    Tag gemappt, wird das finale Tag nur einmal gespeichert (z. B. 2 statt 3 Tags).

    Args:
        email_class: Name der E-Mailklasse.
        class_dir: Wurzelordner der E-Mailklasse.
        tag_store: Persistenter ``EmailTagStore``.
        dry_run: Wenn ``True``, werden keine Änderungen in der Datenbank gespeichert.

    Returns:
        Zusammenfassungsdictionary mit Anzahl aktualisierter E-Mails und Status.
    """
    suggestions_path = class_dir / TAGS_SUGGESTIONS_FILENAME
    if not suggestions_path.exists():
        logger.debug("Keine %s in Klasse '%s' gefunden.", TAGS_SUGGESTIONS_FILENAME, email_class)
        return {
            "email_class": email_class,
            "status": "skipped_no_file",
            "approved_tags": [],
            "emails_updated": 0,
        }

    approved_tags, md_equivalence_map = parse_tags_suggestions_markdown(suggestions_path)
    if not approved_tags:
        logger.info("Keine freigegebenen Tags ([x]) in %s gefunden; überspringe '%s'.", suggestions_path, email_class)
        return {
            "email_class": email_class,
            "status": "skipped_no_approvals",
            "approved_tags": [],
            "emails_updated": 0,
        }

    approved_by_key = {normalize_tag_key(tag): tag for tag in approved_tags}

    # Invertiere Äquivalenzliste: Markdown hat Vorrang vor DB-Fallback
    inverted_map: dict[str, str] = dict(tag_store.get_tag_equivalence_inverted(email_class))
    for new_tag, old_tags in md_equivalence_map.items():
        for old_tag in old_tags:
            inverted_map[normalize_tag_key(old_tag)] = new_tag

    if not dry_run and md_equivalence_map:
        tag_store.save_tag_equivalence(email_class, md_equivalence_map)

    pending_emails = tag_store.get_emails_with_temporary_tags(email_class)
    updated_count = 0
    tag_distribution: Counter[str] = Counter()

    for email_item in pending_emails:
        mapped_final_tags: list[str] = []
        seen_final_keys: set[str] = set()
        for temp_tag in email_item.get("tags", []):
            temp_key = normalize_tag_key(temp_tag)
            candidate_new_tag = inverted_map.get(temp_key, temp_tag)
            candidate_new_key = normalize_tag_key(candidate_new_tag)
            approved_display = approved_by_key.get(candidate_new_key)
            if approved_display is None:
                continue
            if candidate_new_key in seen_final_keys:
                continue
            seen_final_keys.add(candidate_new_key)
            mapped_final_tags.append(approved_display)

        if not dry_run:
            tag_store.replace_with_final_tags(email_item["email_id"], mapped_final_tags)
        updated_count += 1
        for final_tag in mapped_final_tags:
            tag_distribution[final_tag] += 1

    if not dry_run:
        tag_store.mark_class_applied(email_class)
        logger.info(
            "Finale Tags für '%s' angewendet: %d E-Mails aktualisiert (%d freigegebene Tags).",
            email_class,
            updated_count,
            len(approved_tags),
        )

    return {
        "email_class": email_class,
        "status": "applied",
        "approved_tags": approved_tags,
        "emails_updated": updated_count,
        "tag_distribution": dict(tag_distribution),
    }
