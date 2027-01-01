"""Daten- und Integrationsdienste für die Academic-Memory-Zentrale."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import json
import logging
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from typing import Any, Iterable, Optional

from rank_bm25 import BM25Okapi
import yaml

from mcp_university.config import get_config
from mcp_university.crawler.todos_overview import parse_leading_date
from mcp_university.metadata.tag_store import EmailTagStore
from mcp_university.utils.llm_client_wrapper import LLMClientWrapper
from mcp_university.crawler.web_crawler import WebCrawlerManager

logger = logging.getLogger(__name__)

EMAIL_PATTERN = re.compile(r"(?<![\w.+-])[\w.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
LIST_ITEM_PATTERN = re.compile(r"^(?P<prefix>\s*[-*+]\s+)(?P<checkbox>\[[ xX]\]\s*)?(?P<text>.+?)\s*$")
SUMMARY_SUFFIXES = ("_summary.md", ".summary.md")
EMAIL_SUMMARY_NAMES = {".emails_summary.md", ".inbox_summary.md", ".sentitems_summary.md"}


@dataclass(frozen=True)
class DashboardTask:
    """Eine datierte Aufgabe aus einer ``.todos_overview.md``-Datei."""

    task_id: str
    email_class: str
    deadline: date
    text: str
    path: Path
    line_number: int
    completed: bool = False


@dataclass(frozen=True)
class SummaryHit:
    """Ein relevanter Ausschnitt aus einer lokalen Summary oder E-Mail."""

    path: Path
    email_class: str
    score: float
    content: str
    source_kind: str = "Zusammenfassung"


class EmailAddressStore:
    """Schneller persistenter SQLite-Speicher für E-Mail-Autovervollständigung."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        """Initialisiert Datenbank und Präfixindex.

        Args:
            db_path: Optionaler abweichender Datenbankpfad.

        Returns:
            None.
        """
        config = get_config()
        self.db_path = db_path or config.data_dir / "cache" / "email_addresses.db"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS email_addresses (
                    address TEXT PRIMARY KEY COLLATE NOCASE,
                    display_name TEXT NOT NULL DEFAULT '',
                    frequency INTEGER NOT NULL DEFAULT 1,
                    last_seen TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_email_address_prefix
                ON email_addresses(address COLLATE NOCASE);
                """
            )

    def _connect(self) -> sqlite3.Connection:
        """Öffnet eine SQLite-Verbindung.

        Returns:
            sqlite3.Connection: Geöffnete Verbindung.
        """
        return sqlite3.connect(self.db_path)

    @staticmethod
    def normalize(address: str) -> Optional[str]:
        """Validiert und normalisiert eine vollständige E-Mail-Adresse.

        Args:
            address: Zu prüfender Rohwert.

        Returns:
            Optional[str]: Normalisierte Adresse oder ``None``.
        """
        candidate = address.strip().strip("<>;, ").casefold()
        match = EMAIL_PATTERN.fullmatch(candidate)
        return match.group(0) if match and not candidate.startswith("@") else None

    def add(self, address: str, display_name: str = "") -> bool:
        """Fügt eine Adresse ein oder erhöht deren Nutzungshäufigkeit.

        Args:
            address: Vollständige E-Mail-Adresse.
            display_name: Optionaler Anzeigename.

        Returns:
            bool: ``True`` bei einer gültigen Adresse.
        """
        normalized = self.normalize(address)
        if not normalized:
            return False
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO email_addresses(address, display_name, frequency, last_seen)
                VALUES (?, ?, 1, ?)
                ON CONFLICT(address) DO UPDATE SET
                    display_name = CASE WHEN excluded.display_name != '' THEN excluded.display_name ELSE display_name END,
                    frequency = frequency + 1,
                    last_seen = excluded.last_seen
                """,
                (normalized, display_name.strip(), datetime.now().isoformat()),
            )
        return True

    def add_many(self, addresses: Iterable[tuple[str, str]]) -> int:
        """Speichert mehrere Adressen.

        Args:
            addresses: Paare aus Adresse und Anzeigename.

        Returns:
            int: Anzahl gültiger Einträge.
        """
        return sum(1 for address, name in addresses if self.add(address, name))

    def add_mail_details(self, details: dict[str, Any]) -> int:
        """Übernimmt Absender, To- und CC-Adressen aus Parserdaten.

        Args:
            details: Ergebnis von ``MailParser.get_email_details``.

        Returns:
            int: Anzahl verarbeiteter gültiger Adressen.
        """
        addresses = [(str(details.get("from_email", "")), str(details.get("from_name", "")))]
        for field in ("to", "cc", "bcc"):
            for recipient in details.get(field, []) or []:
                if isinstance(recipient, dict):
                    addresses.append((str(recipient.get("email", "")), str(recipient.get("name", ""))))
                else:
                    addresses.append((str(recipient), ""))
        return self.add_many(addresses)

    def initialize_from_domains_file(self, source_path: Path) -> int:
        """Initialisiert den Speicher nur mit vollständigen Adressen einer Markdown-Datei.

        Args:
            source_path: Pfad zu ``student_domains.md``.

        Returns:
            int: Anzahl gefundener vollständiger Adressen.
        """
        if not source_path.exists():
            logger.warning("Adress-Initialisierungsdatei fehlt: %s", source_path)
            return 0
        content = source_path.read_text(encoding="utf-8", errors="replace")
        return self.add_many((match.group(0), "") for match in EMAIL_PATTERN.finditer(content))

    def suggest(self, query: str, limit: int = 12) -> list[dict[str, str]]:
        """Liefert häufige Präfix- und Teiltreffer für die Autovervollständigung.

        Args:
            query: Bereits eingegebener Adressteil.
            limit: Maximale Trefferzahl.

        Returns:
            list[dict[str, str]]: Vorschläge mit Adresse, Name und Label.
        """
        cleaned = query.strip().casefold()
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT address, display_name FROM email_addresses
                WHERE address LIKE ? OR display_name LIKE ?
                ORDER BY CASE WHEN address LIKE ? THEN 0 ELSE 1 END, frequency DESC, address ASC
                LIMIT ?
                """,
                (f"%{cleaned}%", f"%{cleaned}%", f"{cleaned}%", limit),
            ).fetchall()
        return [
            {
                "address": row[0],
                "name": row[1],
                "label": f"{row[1]} <{row[0]}>" if row[1] else row[0],
            }
            for row in rows
        ]


def load_class_paths(path: Optional[Path] = None) -> dict[str, Path]:
    """Lädt konfigurierte E-Mailklassenpfade.

    Args:
        path: Optionaler YAML-Pfad.

    Returns:
        dict[str, Path]: Klassen-Pfad-Zuordnung.
    """
    config = get_config()
    config_path = path or config.config_dir / "classifier_paths.yaml"
    data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    return {name: Path(value) for name, value in data.get("class_paths", {}).items()}


def load_email_clusters(
    path: Optional[Path] = None,
    class_paths: Optional[dict[str, Path]] = None,
) -> list[dict[str, Any]]:
    """Lädt die Cluster unverändert in der Reihenfolge der Cachedatei.

    Args:
        path: Optionaler JSON-Pfad.
        class_paths: Aus Kompatibilitätsgründen akzeptierte, nicht verändernde
            Klassen-Pfad-Zuordnung.

    Returns:
        list[dict[str, Any]]: Normalisierte Clusterdefinitionen.
    """
    config = get_config()
    source = path or config.data_dir / "cache" / "email_class_clusters.json"
    payload = json.loads(source.read_text(encoding="utf-8"))
    raw_clusters = payload.get("clusters", [])
    clusters: list[dict[str, Any]] = []
    for raw_cluster in raw_clusters:
        clusters.append(
            {
            "name": str(raw_cluster.get("name", "Divers")),
            "description": str(raw_cluster.get("description", "")),
            "classes": list(dict.fromkeys(raw_cluster.get("classes", []))),
            }
        )
    logger.debug(
        "%d E-Mail-Cluster unverändert aus %s geladen (%d konfigurierte Klassenpfade).",
        len(clusters),
        source,
        len(class_paths or {}),
    )
    return clusters


def load_web_sources(path: Optional[Path] = None) -> dict[str, list[dict[str, str]]]:
    """Lädt benannte Webquellen pro E-Mail-Klasse aus der YAML-Konfiguration.

    Aufeinanderfolgende Klassen ohne eigenen Wert übernehmen wie beim Web-Crawler
    die unmittelbar nachfolgende Quelle. Zusätzlich werden Listen unterstützt,
    damit eine Klasse mehrere Links eindeutig konfigurieren kann.

    Args:
        path: Optionaler Pfad zu ``web_sources.yaml``.

    Returns:
        dict[str, list[dict[str, str]]]: Klassenweise Links mit ``name`` und ``url``.
    """
    config = get_config()
    source_path = path or config.config_dir / "web_sources.yaml"
    if not source_path.is_file():
        logger.warning("Webquellen-Konfiguration fehlt: %s", source_path)
        return {}
    try:
        raw_sources = yaml.safe_load(source_path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as error:
        logger.warning("Webquellen-Konfiguration konnte nicht gelesen werden: %s", error)
        return {}
    if not isinstance(raw_sources, dict):
        logger.warning("Webquellen-Konfiguration muss ein YAML-Mapping sein: %s", source_path)
        return {}

    sources_by_class: dict[str, list[dict[str, str]]] = {}
    pending_classes: list[str] = []
    for raw_class_name, raw_source in raw_sources.items():
        class_name = str(raw_class_name)
        if raw_source is None:
            pending_classes.append(class_name)
            continue
        source_items = raw_source if isinstance(raw_source, list) else [raw_source]
        normalized_sources = []
        for source_item in source_items:
            if not isinstance(source_item, dict):
                continue
            url = str(source_item.get("url", "")).strip()
            if not url:
                continue
            normalized_sources.append(
                {
                    "name": str(source_item.get("name", "")).strip() or url,
                    "url": url,
                }
            )
        for target_class in [*pending_classes, class_name]:
            sources_by_class.setdefault(target_class, []).extend(normalized_sources)
        pending_classes = []
    return sources_by_class


def web_sources_for_classes(
    email_classes: Iterable[str],
    sources_by_class: dict[str, list[dict[str, str]]],
) -> list[dict[str, str]]:
    """Fasst Webquellen mehrerer Klassen ohne doppelte URLs zusammen.

    Args:
        email_classes: Aktive E-Mail-Klassen eines Clusters oder einer Auswahl.
        sources_by_class: Ergebnis von :func:`load_web_sources`.

    Returns:
        list[dict[str, str]]: In Klassenreihenfolge deduplizierte Weblinks.
    """
    links: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    for email_class in email_classes:
        for source in sources_by_class.get(email_class, []):
            url_key = source["url"].casefold()
            if url_key in seen_urls:
                continue
            seen_urls.add(url_key)
            links.append(source)
    return links


def collect_dashboard_tasks(
    class_paths: dict[str, Path],
    reference_date: Optional[date] = None,
    days: int = 7,
) -> list[DashboardTask]:
    """Sammelt überfällige und in den kommenden Tagen fällige Aufgaben.

    Args:
        class_paths: Klassen-Pfad-Zuordnung.
        reference_date: Optionales Referenzdatum.
        days: Länge des Zukunftsfensters.

    Returns:
        list[DashboardTask]: Nach Deadline sortierte Aufgaben.
    """
    today = reference_date or date.today()
    end_date = today + timedelta(days=days)
    tasks: list[DashboardTask] = []
    for email_class, class_path in class_paths.items():
        todo_path = class_path / ".todos_overview.md"
        if not todo_path.exists():
            continue
        lines = todo_path.read_text(encoding="utf-8", errors="replace").splitlines()
        for line_number, line in enumerate(lines, start=1):
            match = LIST_ITEM_PATTERN.match(line)
            if not match:
                continue
            parsed_deadline, normalized_text = parse_leading_date(match.group("text"))
            if parsed_deadline is None or parsed_deadline >= end_date:
                continue
            completed = (match.group("checkbox") or "").casefold().startswith("[x]")
            if completed:
                continue
            tasks.append(
                DashboardTask(
                    task_id=f"{email_class}:{line_number}",
                    email_class=email_class,
                    deadline=parsed_deadline,
                    text=normalized_text,
                    path=todo_path,
                    line_number=line_number,
                )
            )
    return sorted(tasks, key=lambda task: (task.deadline, task.email_class.casefold(), task.text.casefold()))


def set_task_completed(task: DashboardTask, completed: bool = True) -> None:
    """Setzt den Checkboxstatus einer Aufgabe direkt in ihrer Markdown-Datei.

    Args:
        task: Zu ändernde Aufgabe.
        completed: Gewünschter Erledigtstatus.

    Returns:
        None.
    """
    lines = task.path.read_text(encoding="utf-8", errors="replace").splitlines()
    index = task.line_number - 1
    if index < 0 or index >= len(lines):
        raise IndexError(f"Aufgabenzeile existiert nicht mehr: {task.task_id}")
    match = LIST_ITEM_PATTERN.match(lines[index])
    if not match:
        raise ValueError(f"Aufgabenzeile hat sich geändert: {task.task_id}")
    checkbox = "[x] " if completed else "[ ] "
    lines[index] = f"{match.group('prefix')}{checkbox}{match.group('text')}"
    task.path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def count_student_mails(root: Path) -> dict[str, int]:
    """Zählt E-Mail-Dateien in StudentMails/Inbox und StudentMails/SentItems.

    Args:
        root: Wurzelverzeichnis ``StudentMails``.

    Returns:
        dict[str, int]: Einzel- und Gesamtzahlen.
    """
    result: dict[str, int] = {}
    for folder_name in ("Inbox", "SentItems"):
        folder = root / folder_name
        result[folder_name] = sum(
            1 for path in folder.rglob("*") if path.is_file() and path.suffix.casefold() in {".msg", ".eml"}
        ) if folder.exists() else 0
    result["total"] = result["Inbox"] + result["SentItems"]
    return result


def get_top_tags(
    tag_store: EmailTagStore,
    email_classes: Optional[set[str]] = None,
    months: int = 6,
    limit: int = 6,
) -> list[tuple[str, int]]:
    """Ermittelt die häufigsten Tags im gewünschten Zeitraum und Klassenbereich.

    Args:
        tag_store: Persistenter Tag-Speicher.
        email_classes: Optionaler Klassenfilter.
        months: Rückblick in Monaten.
        limit: Maximale Anzahl Tags.

    Returns:
        list[tuple[str, int]]: Tags und Häufigkeiten.
    """
    threshold = (datetime.now() - timedelta(days=months * 30)).date()
    counter: Counter[str] = Counter()
    classes = email_classes or set(load_class_paths())
    for email_class in classes:
        for item in tag_store.get_emails_for_class(email_class):
            raw_date = str(item.get("mail_date", ""))[:10]
            try:
                mail_date = date.fromisoformat(raw_date)
            except ValueError:
                continue
            if mail_date >= threshold:
                counter.update(item.get("tags", []))
    return counter.most_common(limit)


class SummaryContextRetriever:
    """Lokale BM25-Suche über Summary-Dateien eines Clusters oder einer Klasse."""

    def __init__(self, class_paths: dict[str, Path], llm: Optional[LLMClientWrapper] = None) -> None:
        """Initialisiert Retriever und lokalen LLM-Client.

        Args:
            class_paths: Klassen-Pfad-Zuordnung.
            llm: Optionaler bereits initialisierter Client.

        Returns:
            None.
        """
        self.class_paths = class_paths
        self.llm = llm or LLMClientWrapper(provider="ollama")
        self.web_crawler = WebCrawlerManager()

    @staticmethod
    def _tokens(text: str) -> list[str]:
        """Tokenisiert deutschen Suchtext robust.

        Args:
            text: Zu tokenisierender Text.

        Returns:
            list[str]: Normalisierte Tokens.
        """
        return re.findall(r"[\wäöüÄÖÜß-]{2,}", text.casefold())

    def suggest_queries(self, request: str) -> list[str]:
        """Lässt das lokale LLM zusätzliche kurze Suchanfragen erzeugen.

        Args:
            request: Nachrichtenskizze des Nutzers.

        Returns:
            list[str]: Ursprungsanfrage und bis zu vier Ergänzungen.
        """
        prompt = (
            "Erzeuge für die folgende Nachricht genau vier kurze deutsche Suchanfragen, "
            "mit denen relevante lokale E-Mail-Zusammenfassungen gefunden werden. "
            "Gib nur eine Anfrage pro Zeile aus, ohne Nummerierung.\n\n" + request
        )
        try:
            response = self.llm.chat([{"role": "user", "content": prompt}])
            content = str(response.get("message", {}).get("content", ""))
            generated = [re.sub(r"^[-*\d.)\s]+", "", line).strip() for line in content.splitlines()]
        except Exception:
            logger.warning("LLM-Suchanfragen konnten nicht erzeugt werden.", exc_info=True)
            generated = []
        return [request] + [query for query in generated if query][:4]

    def search(
        self,
        request: str,
        email_classes: Iterable[str],
        top_k: int = 5,
        email_items: Optional[Iterable[dict[str, Any]]] = None,
        recipients: Optional[Iterable[str]] = None,
    ) -> list[SummaryHit]:
        """Sucht die besten Summary- und E-Mail-Kontexte mittels BM25.

        Args:
            request: Nachrichtenskizze.
            email_classes: Zu durchsuchende Klassen.
            top_k: Anzahl zurückzugebender Kontexte.
            email_items: Optionaler lokaler E-Mail-Index mit Metadaten.
            recipients: Adressaten und CC-Empfänger; schränkt Gesprächs-Summaries
                auf deren Ordner ein.

        Returns:
            list[SummaryHit]: Absteigend sortierte Treffer.
        """
        selected_classes = set(email_classes)
        indexed_items = list(email_items or [])
        recipient_addresses = {
            match.group(0).casefold()
            for value in recipients or []
            for match in EMAIL_PATTERN.finditer(str(value))
        }
        documents: list[tuple[str, Path, str, str]] = []
        seen_paths: set[str] = set()
        for email_class in email_classes:
            class_path = self.class_paths.get(email_class)
            if not class_path or not class_path.exists():
                continue
            recipient_roots: set[Path] = set()
            if recipient_addresses:
                for item in indexed_items:
                    item_addresses = {str(item.get("from", "")).casefold()}
                    for field in ("to", "cc"):
                        item_addresses.update(
                            match.group(0).casefold()
                            for value in item.get(field, []) or []
                            for match in EMAIL_PATTERN.finditer(str(value))
                        )
                    if recipient_addresses.intersection(item_addresses):
                        item_path = Path(str(item.get("path", "")))
                        if item_path.exists() and class_path in item_path.parents:
                            recipient_roots.update(
                                parent for parent in item_path.parents if parent != class_path and class_path in parent.parents
                            )
            for summary_path in class_path.rglob("*.md"):
                if not summary_path.name.endswith(SUMMARY_SUFFIXES):
                    continue
                summary_name = summary_path.name.casefold()
                if summary_name in EMAIL_SUMMARY_NAMES:
                    if recipient_addresses and not any(root in summary_path.parents for root in recipient_roots):
                        continue
                elif recipient_addresses:
                    # Other folder summaries are only allowed for the current semester.
                    semester_parent = next(
                        (parent for parent in summary_path.parents if "semester" in parent.name.casefold()),
                        None,
                    )
                    if semester_parent is None or semester_parent.parent != class_path:
                        continue
                path_key = str(summary_path.resolve()).casefold()
                if path_key in seen_paths:
                    continue
                seen_paths.add(path_key)
                content = summary_path.read_text(encoding="utf-8", errors="replace").strip()
                if content:
                    documents.append(
                        (email_class, summary_path, content[:12000], "Zusammenfassung")
                    )
            if recipient_addresses:
                config = get_config()
                for recipient in recipient_addresses:
                    profile_path = config.profiles_dir / f"{recipient}.md"
                    if profile_path.exists():
                        content = profile_path.read_text(encoding="utf-8", errors="replace").strip()
                        if content:
                            documents.append((email_class, profile_path, content[:12000], "Steckbrief"))
            for context_directory, source_kind in (
                (class_path / "Memory", "Memory"),
                (class_path / "okf", "OKF"),
            ):
                if not context_directory.is_dir():
                    continue
                for context_path in context_directory.rglob("*.md"):
                    content = context_path.read_text(encoding="utf-8", errors="replace").strip()
                    if content:
                        documents.append((email_class, context_path, content[:12000], source_kind))
            try:
                web_content = self.web_crawler.get_relevant_context(
                    email_class,
                    request,
                    queries=[request],
                )
            except (OSError, ValueError, KeyError):
                logger.warning("Web-Kontext für %s konnte nicht geladen werden.", email_class, exc_info=True)
                web_content = ""
            if web_content:
                documents.append((email_class, class_path / ".web_context.md", web_content[:12000], "Webseite"))
        for email_item in indexed_items:
            email_class = str(email_item.get("email_class", ""))
            if email_class not in selected_classes:
                continue
            if recipient_addresses:
                item_addresses = {str(email_item.get("from", "")).casefold()}
                for field in ("to", "cc"):
                    item_addresses.update(
                        match.group(0).casefold()
                        for value in email_item.get(field, []) or []
                        for match in EMAIL_PATTERN.finditer(str(value))
                    )
                if not recipient_addresses.intersection(item_addresses):
                    continue
            raw_path = str(email_item.get("path", ""))
            if not raw_path:
                continue
            email_path = Path(raw_path)
            path_key = str(email_path.absolute()).casefold()
            if path_key in seen_paths:
                continue
            seen_paths.add(path_key)
            searchable_content = (
                f"Datum: {email_item.get('date', '')}\n"
                f"Betreff: {email_item.get('subject', '')}\n"
                f"Von: {email_item.get('from_name', '')} "
                f"<{email_item.get('from', '')}>\n"
                f"An: {email_item.get('to', [])}\n"
                f"Datei: {email_path.name}"
            )
            documents.append((email_class, email_path, searchable_content, "E-Mail"))
        if not documents:
            return []
        corpus = [self._tokens(content) for _, _, content, _ in documents]
        bm25 = BM25Okapi(corpus)
        queries = self.suggest_queries(request)
        scores = [0.0] * len(documents)
        for query in queries:
            query_tokens = self._tokens(query)
            query_scores = bm25.get_scores(query_tokens)
            query_token_set = set(query_tokens)
            for index, document_tokens in enumerate(corpus):
                bm25_score = float(query_scores[index]) if index < len(query_scores) else 0.0
                lexical_score = float(
                    sum(
                        1
                        for token in query_token_set
                        for document_token in document_tokens
                        if token in document_token
                    )
                )
                scores[index] += bm25_score + lexical_score
        ranked_indices = sorted(range(len(documents)), key=lambda index: scores[index], reverse=True)[:top_k]
        return [
            SummaryHit(
                documents[index][1],
                documents[index][0],
                scores[index],
                documents[index][2],
                documents[index][3],
            )
            for index in ranked_indices
            if scores[index] > 0
        ]

    def draft_message(
        self,
        request: str,
        channel: str,
        recipients_to: str,
        recipients_cc: str,
        contexts: list[SummaryHit],
    ) -> str:
        """Formuliert mit lokalem LLM einen editierbaren Nachrichtenentwurf.

        Args:
            request: Inhaltliche Nachrichtenskizze.
            channel: E-Mail, Discord oder ILU.
            recipients_to: To-Empfängertext.
            recipients_cc: CC-Empfängertext.
            contexts: Relevante lokale Summary-Treffer.

        Returns:
            str: Ausformulierter Entwurf, optional mit Betreff im Format
                ``Betreff: ...`` in der ersten Zeile.
        """
        context_text = "\n\n".join(
            f"Quelle {index} ({hit.source_kind}, {hit.email_class}, {hit.path.name}):\n"
            f"{hit.content[:4000]}"
            for index, hit in enumerate(contexts, start=1)
        )
        prompt = (
            f"Formuliere eine professionelle {channel}-Nachricht auf Deutsch im Namen von Daniel Gaida. "
            "Nutze relevante Fakten aus dem lokalen Kontext, erwähne aber weder Kontextsuche noch Quellen. "
            "Erfinde keine Angaben. Gib zuerst eine Zeile 'Betreff: <kurzer Betreff>' und danach "
            "den fertigen, editierbaren Nachrichtentext aus.\n\n"
            f"An: {recipients_to or 'nicht angegeben'}\nCC: {recipients_cc or '—'}\n"
            f"Skizze:\n{request}\n\nLokaler Kontext:\n{context_text or 'Kein passender Kontext gefunden.'}"
        )
        response = self.llm.chat([{"role": "user", "content": prompt}])
        return str(response.get("message", {}).get("content", "")).strip()


def _is_folder_summary(path: Path) -> bool:
    """Prüft, ob eine Markdown-Datei eine Ordnerzusammenfassung ist.

    Args:
        path: Zu prüfender Dateipfad.

    Returns:
        bool: ``True`` für Dateien, deren Name auf ``_summary.md`` endet.
    """
    return path.is_file() and path.name.casefold().endswith("_summary.md")


def _find_folder_summary(folder: Path) -> Optional[Path]:
    """Findet die zum Ordner gehörende interne oder parallele Summary-Datei.

    Args:
        folder: Ordner, für den eine Zusammenfassung gesucht wird.

    Returns:
        Optional[Path]: Bevorzugte Summary-Datei oder ``None``.
    """
    candidates = (
        folder / ".emails_summary.md",
        folder / f".{folder.name}_summary.md",
        folder / f"{folder.name}_summary.md",
        folder / "_summary.md",
        folder.parent / f".{folder.name}_summary.md",
        folder.parent / f"{folder.name}_summary.md",
    )
    return next(
        (candidate for candidate in candidates if candidate.is_file()),
        None,
    )


def _read_folder_summary(summary_path: Optional[Path]) -> str:
    """Liest eine Ordnerzusammenfassung fehlertolerant ein.

    Args:
        summary_path: Optionaler Pfad zur Summary-Datei.

    Returns:
        str: Vollständiger Inhalt oder ein leerer String.
    """
    if summary_path is None:
        return ""
    try:
        return summary_path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError as error:
        logger.warning("Ordnerzusammenfassung %s konnte nicht gelesen werden: %s", summary_path, error)
        return ""


def build_file_tree(
    roots: Iterable[Path],
    maximum_entries: int = 1200,
    query: str = "",
) -> list[dict[str, Any]]:
    """Erstellt NiceGUI-kompatible Knoten für eine Explorer-Baumansicht.

    Args:
        roots: Anzuzeigende Wurzelpfade.
        maximum_entries: Sicherheitsgrenze für Knoten.
        query: Optionaler Filter für Datei- und Ordnernamen.

    Returns:
        list[dict[str, Any]]: Verschachtelte Baumknoten.
    """
    count = 0

    normalized_query = query.strip().casefold()

    def make_node(path: Path) -> Optional[dict[str, Any]]:
        """Erstellt rekursiv einen einzelnen Baumknoten.

        Args:
            path: Datei oder Verzeichnis.

        Returns:
            Optional[dict[str, Any]]: Baumknoten oder ``None`` ohne Filtertreffer.
        """
        nonlocal count
        count += 1
        is_directory = path.is_dir()
        node: dict[str, Any] = {
            "id": str(path),
            "label": path.name or str(path),
            "icon": "folder" if is_directory else "description",
        }
        summary_text = ""
        if is_directory:
            summary_path = _find_folder_summary(path)
            summary_text = _read_folder_summary(summary_path)
            if summary_text:
                compact_summary = " ".join(summary_text.split())
                node["summary"] = summary_text
                node["summary_path"] = str(summary_path)
                node["summary_preview"] = compact_summary[:100]
        if is_directory and count < maximum_entries:
            try:
                children = sorted(
                    (item for item in path.iterdir() if not _is_folder_summary(item)),
                    key=lambda item: (not item.is_dir(), item.name.casefold()),
                )
            except OSError:
                children = []
            child_nodes = [make_node(child) for child in children if count < maximum_entries]
            node["children"] = [child for child in child_nodes if child is not None]
        matches_summary = normalized_query and normalized_query in summary_text.casefold()
        if (
            normalized_query
            and normalized_query not in path.name.casefold()
            and not matches_summary
            and not node.get("children")
        ):
            return None
        return node

    root_nodes = [make_node(root) for root in roots if root.exists()]
    return [node for node in root_nodes if node is not None]


def run_email_workflow(project_root: Path, student_mails_root: Path) -> list[tuple[str, int]]:
    """Führt Verarbeitung, Dataset-Auffüllung und Bereinigung sequenziell aus.

    Args:
        project_root: Repository-Wurzel.
        student_mails_root: Quellordner mit Inbox und SentItems.

    Returns:
        list[tuple[str, int]]: Skriptnamen und Rückgabecodes.
    """
    commands = [
        (
            "process_sorted_emails",
            [
                sys.executable,
                "scripts/process_sorted_emails.py",
                "--config",
                str(Path("config") / "classifier_paths.yaml"),
                "--age-months",
                "3",
                "--use-mcp",
                str(student_mails_root),
            ],
        ),
        ("replenish_datasets", [sys.executable, "scripts/replenish_datasets.py"]),
        ("suggest_temp_file_cleanup", [sys.executable, "scripts/suggest_temp_file_cleanup.py"]),
    ]
    results: list[tuple[str, int]] = []
    for name, command in commands:
        logger.info("Starte Workflow-Schritt %s: %s", name, command)
        kwargs: dict[str, Any] = {"cwd": project_root, "check": False}
        if sys.platform == "win32" and name == "suggest_temp_file_cleanup":
            kwargs["creationflags"] = subprocess.CREATE_NEW_CONSOLE
        completed = subprocess.run(command, **kwargs)
        results.append((name, completed.returncode))
        if completed.returncode != 0:
            logger.warning("Workflow-Schritt %s endete mit Code %s.", name, completed.returncode)
    return results
