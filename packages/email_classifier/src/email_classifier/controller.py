"""Controller für die Verarbeitung und Beantwortung von E-Mails."""

import logging
import numpy as np
from sklearn.metrics.pairwise import cosine_similarity
from rank_bm25 import BM25Okapi
import re
import shutil
import yaml
import extract_msg
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Any, Dict, List, Tuple, Optional

from mcp_university.config import get_config
from mcp_university.summarizer.engine import Summarizer
from academic_parser.mail_parser import MailParser
from mcp_university.summarizer.profiler import PersonProfiler
from mcp_university.agent.engine import Agent
from mcp_university.agent.mcp_agent import MCPAgent
from email_classifier.engine import resolve_model_path
from mcp_university.utils.semester import get_semester
from email_classifier.scripts.sort_emails import (


    process_emails,
    write_report,
    extract_firstname,

    find_student_folder,
)
from mcp_university.retrieval.index import SearchIndex, get_model
from mcp_university.utils.memory import normalize_memory_class_paths, resolve_memory_index_names
from mcp_university.utils.outlook import create_outlook_draft
from email_classifier.report_mixin import ReportMixin
from mcp_university.utils.process_trace import ProcessTrace

# Globale Pfad-Konstante für Tests patchbar machen
MEMORY_CONFIG_PATH = Path("config/classifier_memory_paths.yaml")

logger = logging.getLogger(__name__)


class EmailController(ReportMixin):
    """Steuert den Prozess der E-Mail-Verarbeitung, Klassifizierungskorrektur und Antwortgenerierung."""

    ACTION_OPTIONS = [
        "1) Antwort schreiben.",
        "2) E-Mail nur archivieren.",
        "3) Aufgabe im Kalender anlegen zum Lesen des Anhangs.",
        "4) Termin für Kolloquium in Kalender anlegen.",
    ]

    def __init__(
        self,
        config_path: str = "config/classifier_paths.yaml",
        use_mcp: bool = False,
        use_cloud: bool = False,
        cloud_provider: str = "openai",
        cloud_model: str = "gpt-4o",
        api_key: str = None,
        debug: bool = False,
        use_action_classifier: bool = True,
    ) -> None:
        """Initialisiert den EmailController.

        Args:
            config_path (str): Pfad zur Konfigurationsdatei.
            use_mcp (bool): Nutzt den MCP Server für Tools.
            use_cloud (bool): Nutzt ein Cloud-LLM.
            cloud_provider (str): Cloud-LLM Provider.
            cloud_model (str): Cloud-LLM Modell.
            api_key (str): Cloud-LLM API-Key.
            debug (bool): Speichert LLM Prompts als Markdown.
            use_action_classifier (bool): Ob der Klassifizierer für Folgeaktionen genutzt werden soll.
        """
        self.config = get_config()
        self.config_path = config_path
        self.debug = debug
        self.use_action_classifier = use_action_classifier
        self.processed_results = []
        self.process_trace: Optional[ProcessTrace] = None
        self.mail_parser = MailParser()
        self.summarizer = Summarizer(
            model=self.config.llm.model, base_url=self.config.llm.base_url
        )
        self.profiler = PersonProfiler()

        agent_args = {
            "model": self.config.llm.model,
            "base_url": self.config.llm.base_url,
            "use_cloud": use_cloud,
            "cloud_provider": cloud_provider,
            "cloud_model": cloud_model,
            "api_key": api_key,
        }

        if use_mcp:
            logger.info("Nutze MCP Agent.")
            self.agent = MCPAgent(**agent_args)
        else:
            self.agent = Agent(**agent_args)

        if Path(config_path).exists():
            with open(config_path, "r", encoding="utf-8") as f:
                full_config = yaml.safe_load(f)
            self.class_paths = full_config.get("class_paths", full_config)
        else:
            logger.warning(f"Config {config_path} not found. Using empty class_paths.")

            self.class_paths = {}

        # Load memory paths
        memory_config_path = MEMORY_CONFIG_PATH
        self.memory_paths = {}
        self.class_to_memory_index = {}
        if memory_config_path.exists():
            with open(memory_config_path, "r", encoding="utf-8") as f:
                memory_config = yaml.safe_load(f)
                self.memory_paths = normalize_memory_class_paths(
                    memory_config.get("class_paths", {})
                )
                self.class_to_memory_index = resolve_memory_index_names(
                    self.memory_paths
                )

        # Initialize WebCrawlerManager for automated website crawling & caching
        from mcp_university.crawler.web_crawler import WebCrawlerManager
        self.web_crawler_manager = WebCrawlerManager()

    def set_process_trace(self, process_trace: Optional[ProcessTrace]) -> None:
        """Aktiviert einen Laufzeit-Trace für den nächsten Antwortprozess.

        Args:
            process_trace: Trace-Instanz oder ``None`` zum Deaktivieren.

        Returns:
            None
        """
        self.process_trace = process_trace
        setattr(self.agent, "process_trace", process_trace)

    def _generate_retrieval_queries(self, mail_content: str, email_class: str) -> List[str]:
        """Erzeugt gemeinsame Suchfragen für alle Wissensquellen.

        Args:
            mail_content: Inhalt der eingehenden E-Mail.
            email_class: Klassifizierte Themenklasse.

        Returns:
            List[str]: Bis zu drei Suchfragen; bei einem Fehler der Mailtext als Fallback.
        """
        logger.info(f"Generiere gemeinsame Suchanfragen für Klasse {email_class}...")
        if self.process_trace:
            self.process_trace.node(
                "questions",
                "Suchfragen erzeugen",
                "running",
                {"email_class": email_class, "input": mail_content},
                "retrieval",
            )
        prompt = f"""Basierend auf der folgenden E-Mail, erstelle 3 präzise Fragen, die helfen würden, die Anfrage zu beantworten.
Nutze dabei Informationen aus der Mail. Die Fragen werden an alle konfigurierten Wissensquellen gestellt.

E-MAIL:
{mail_content}

ANTWORTE NUR MIT DEN 3 FRAGEN, EINE PRO ZEILE, OHNE NUMMERIERUNG."""
        try:
            response = self.summarizer.client.chat(
                system_prompt="Du erstellst präzise Suchanfragen für lokale Wissensquellen.",
                messages=[{"role": "user", "content": prompt}],
            )
            questions_text = response.get("message", {}).get("content", "")
            questions = [
                question.strip()
                for question in questions_text.strip().split("\n")
                if question.strip()
            ][:3]
            if questions:
                logger.info(f"Gemeinsame Suchanfragen: {questions}")
                if self.process_trace:
                    self.process_trace.node(
                        "questions", "Suchfragen erzeugen", "completed", questions, "retrieval"
                    )
                    self.process_trace.edge(
                        "input_mail", "questions", "Mailinhalt", mail_content
                    )
                return questions
            logger.warning("Keine Suchanfragen generiert; verwende den E-Mail-Inhalt als Suchanfrage.")
        except Exception as exc:
            logger.error(f"Fehler bei der Suchanfragen-Generierung: {exc}")
        fallback_questions = [mail_content]
        if self.process_trace:
            self.process_trace.node(
                "questions", "Suchfragen erzeugen", "completed", fallback_questions, "retrieval"
            )
        return fallback_questions

    @staticmethod
    def _query_text(mail_content: str, queries: Optional[List[str]]) -> str:
        """Verbindet Suchfragen zu einem Retrieval-Text.

        Args:
            mail_content: E-Mail-Inhalt als Fallback.
            queries: Optional bereits erzeugte Suchfragen.

        Returns:
            str: Zusammengeführter Suchtext.
        """
        return "\n".join(queries) if queries else mail_content

    def _resolve_okf_path(self, email_class: str) -> Optional[Path]:
        """Ermittelt das einer E-Mail-Klasse zugeordnete OKF-Bundle.

        Args:
            email_class: Klassifizierte Themenklasse.

        Returns:
            Optional[Path]: Konfigurierter oder benachbarter OKF-Pfad.
        """
        configured_path = self.memory_paths.get(email_class)
        if not configured_path:
            return None
        knowledge_path = Path(configured_path)
        return (
            knowledge_path
            if knowledge_path.name.lower() == "okf"
            else knowledge_path.parent / "okf"
        )

    @staticmethod
    def _parse_okf_artifact(content: str) -> Tuple[Dict[str, Any], str]:
        """Liest YAML-Frontmatter und Inhalt eines OKF-Artefakts.

        Args:
            content: Vollständiger Markdown-Inhalt.

        Returns:
            Tuple[Dict[str, Any], str]: Metadaten und Markdown-Body.
        """
        if not content.startswith("---"):
            return {}, content
        parts = content.split("---", 2)
        if len(parts) != 3:
            return {}, content
        try:
            metadata = yaml.safe_load(parts[1]) or {}
        except yaml.YAMLError as exc:
            logger.warning(f"Ungültiges OKF-Frontmatter: {exc}")
            return {}, content
        return metadata if isinstance(metadata, dict) else {}, parts[2].strip()

    @staticmethod
    def _okf_trust_tier(metadata: Dict[str, Any]) -> str:
        """Leitet die Vertrauensstufe aus den OKF-Metadaten ab.

        Args:
            metadata: YAML-Frontmatter eines OKF-Artefakts.

        Returns:
            str: ``human-reviewed``, ``machine-confirmed`` oder ``unverified``.
        """
        verified = metadata.get("verified")
        if not verified:
            return "unverified"
        serialized_verified = str(verified).lower()
        if "human:" in serialized_verified:
            return "human-reviewed"
        return "machine-confirmed"

    @staticmethod
    def _okf_freshness(metadata: Dict[str, Any]) -> Tuple[str, bool]:
        """Prüft das optionale Ablaufdatum eines OKF-Artefakts.

        Args:
            metadata: YAML-Frontmatter eines OKF-Artefakts.

        Returns:
            Tuple[str, bool]: Lesbarer Aktualitätsstatus und Verwendbarkeitsflag.
        """
        stale_after = metadata.get("stale_after")
        if not stale_after:
            return "kein stale_after", True
        try:
            stale_date = datetime.fromisoformat(str(stale_after).replace("Z", "+00:00")).date()
        except ValueError:
            logger.warning(f"Ungültiges stale_after in OKF-Artefakt: {stale_after}")
            return f"ungültiges stale_after={stale_after}", False
        today = datetime.now(ZoneInfo("Europe/Berlin")).date()
        if today >= stale_date:
            return f"veraltet seit {stale_date.isoformat()}", False
        return f"gültig bis {stale_date.isoformat()}", True

    def _get_memory_context(
        self,
        mail_content: str,
        email_class: str,
        queries: Optional[List[str]] = None,
    ) -> str:
        """Holt relevante Chunks aus der hybriden lokalen Vektordatenbank.

        Args:
            mail_content: Inhalt der eingehenden E-Mail.
            email_class: Klassifizierte Themenklasse.
            queries: Gemeinsame Suchfragen; werden bei direktem Aufruf selbst erzeugt.

        Returns:
            str: Formatierter Retrieval-Kontext oder eine leere Zeichenkette.
        """
        if self.process_trace:
            self.process_trace.node(
                "memory",
                "Vektordatenbank",
                "running",
                {"email_class": email_class, "queries": queries or [], "searches": [], "selected_chunks": []},
                "source",
            )
        if email_class not in self.class_to_memory_index:
            logger.debug(
                f"Keine Vektordatenbank für Klasse {email_class} konfiguriert."
            )
            if self.process_trace:
                self.process_trace.node(
                    "memory",
                    "Vektordatenbank",
                    "skipped",
                    {
                        "email_class": email_class,
                        "queries": queries or [],
                        "searches": [],
                        "selected_chunks": [],
                        "reason": "Für diese E-Mail-Klasse ist kein Memory-Index konfiguriert.",
                    },
                    "source",
                )
            return ""

        index_name = self.class_to_memory_index[email_class]
        index_dir = self.config.data_dir / "memory" / index_name
        if not index_dir.exists():
            logger.info(f"Vektordatenbank für Klasse {email_class} nicht gefunden: {index_dir}")
            if self.process_trace:
                self.process_trace.node(
                    "memory",
                    "Vektordatenbank",
                    "skipped",
                    {
                        "email_class": email_class,
                        "index": index_name,
                        "index_path": str(index_dir),
                        "queries": queries or [],
                        "searches": [],
                        "selected_chunks": [],
                        "reason": "Das konfigurierte Indexverzeichnis existiert nicht.",
                    },
                    "source",
                )
            return ""

        try:
            retrieval_queries = queries or self._generate_retrieval_queries(mail_content, email_class)
            logger.info(
                f"Durchsuche Vektordatenbank für Klasse {email_class}: "
                f"Index={index_name}, Pfad={index_dir}, Anfragen={len(retrieval_queries)}"
            )
            index = SearchIndex(
                location=index_dir,
                embedding_model_name=self.config.embeddings.model,
                use_qmd=False,
            )
            all_results = []
            search_reports = []
            for query in retrieval_queries:
                results = index.search(query, top_k=3)
                logger.info(
                    f"Vektordatenbank-Anfrage lieferte {len(results)} Treffer: {query!r}"
                )
                for result_number, result in enumerate(results, start=1):
                    result_path = result.get("path") or result.get("filename") or "unbekannte Quelle"
                    preview = re.sub(r"\s+", " ", result.get("content", "")).strip()[:300]
                    logger.info(
                        f"Vektortreffer {result_number}/{len(results)}: "
                        f"Score={float(result.get('score', 0)):.4f}, Quelle={result_path}, Text={preview}"
                    )
                search_reports.append(
                    {
                        "query": query,
                        "top_k": 3,
                        "hit_count": len(results),
                        "hits": [
                            {
                                "score": float(result.get("score", 0)),
                                "path": str(
                                    result.get("path")
                                    or result.get("filename")
                                    or "unbekannte Quelle"
                                ),
                                "content": result.get("content", ""),
                            }
                            for result in results
                        ],
                    }
                )
                all_results.extend(results)

            # Top 3 eindeutige Chunks basierend auf Score
            all_results.sort(key=lambda x: x.get("score", 0), reverse=True)
            unique_chunks = []
            seen_content = set()
            for res in all_results:
                if res["content"] not in seen_content:
                    unique_chunks.append(res["content"])
                    seen_content.add(res["content"])
                if len(unique_chunks) >= 3:
                    break

            if not unique_chunks:
                logger.info(f"Keine verwertbaren Vektortreffer für Klasse {email_class}.")
                if self.process_trace:
                    retrieval_report = {
                        "email_class": email_class,
                        "index": index_name,
                        "index_path": str(index_dir),
                        "queries": retrieval_queries,
                        "searches": search_reports,
                        "total_hits": sum(report["hit_count"] for report in search_reports),
                        "selected_chunks": [],
                        "summary": "Die Suche wurde ausgeführt, lieferte aber keine verwertbaren Chunks.",
                    }
                    self.process_trace.node(
                        "memory", "Vektordatenbank", "completed", retrieval_report, "source"
                    )
                    self.process_trace.edge(
                        "questions", "memory", "Suchanfragen", retrieval_queries
                    )
                return ""

            logger.info(
                f"Vektordatenbank-Kontext für Klasse {email_class}: "
                f"{len(unique_chunks)} eindeutige Chunks ausgewählt."
            )

            context = "\n\n--- RELEVANTE INFORMATIONEN AUS DER DATENBANK ---\n"
            context += "\n\n".join(unique_chunks)
            context += "\n-------------------------------------------------\n"
            if self.process_trace:
                retrieval_report = {
                    "email_class": email_class,
                    "index": index_name,
                    "index_path": str(index_dir),
                    "queries": retrieval_queries,
                    "searches": search_reports,
                    "total_hits": sum(report["hit_count"] for report in search_reports),
                    "selected_chunks": unique_chunks,
                    "summary": f"{len(unique_chunks)} eindeutige Chunks wurden für den LLM-Kontext ausgewählt.",
                }
                self.process_trace.node(
                    "memory",
                    "Vektordatenbank",
                    "completed",
                    retrieval_report,
                    "source",
                )
                self.process_trace.edge("questions", "memory", "Suchfragen", retrieval_queries)
            return context

        except Exception as e:
            logger.error(f"Fehler bei der Retrieval-Context-Generierung: {e}")
            if self.process_trace:
                self.process_trace.node(
                    "memory",
                    "Vektordatenbank",
                    "failed",
                    {
                        "email_class": email_class,
                        "queries": queries or [],
                        "selected_chunks": [],
                        "error": str(e),
                    },
                    "source",
                )
            return ""

    def _get_okf_context(
        self,
        mail_content: str,
        email_class: str,
        max_results: int = 5,
        queries: Optional[List[str]] = None,
    ) -> str:
        """Liest relevante Artefakte aus dem OKF-Bundle einer E-Mail-Klasse.

        Args:
            mail_content: Inhalt der eingehenden E-Mail.
            email_class: Klassifizierte Themenklasse.
            max_results: Maximale Zahl zurückgegebener OKF-Artefakte.
            queries: Gemeinsame Suchfragen für das OKF-Ranking.

        Returns:
            str: Formatierter OKF-Kontext oder eine leere Zeichenkette.
        """
        if self.process_trace:
            self.process_trace.node("okf", "OKF", "running", {"email_class": email_class}, "source")
        okf_path = self._resolve_okf_path(email_class)
        if okf_path is None:
            if self.process_trace:
                self.process_trace.node("okf", "OKF", "skipped", "Nicht konfiguriert", "source")
            return ""
        if not (okf_path / "index.md").exists():
            logger.info(f"Kein OKF-Bundle für Klasse {email_class} gefunden: {okf_path}")
            if self.process_trace:
                self.process_trace.node("okf", "OKF", "skipped", str(okf_path), "source")
            return ""

        logger.info(f"Durchsuche OKF-Bundle für Klasse {email_class}: Pfad={okf_path}")
        index_content = (okf_path / "index.md").read_text(encoding="utf-8")
        indexed_paths = [
            okf_path / relative_path
            for relative_path in re.findall(r"\]\(([^)]+\.md)\)", index_content)
        ]
        indexed_paths = [path for path in indexed_paths if path.exists()]
        used_directory_fallback = not indexed_paths
        if not indexed_paths:
            logger.warning(
                f"OKF-Index {okf_path / 'index.md'} enthält keine auflösbaren Links; "
                "verwende Verzeichnisscan als Fallback."
            )
            for directory_name in ("concepts", "definitions", "tables", "entities", "documents"):
                indexed_paths.extend(sorted((okf_path / directory_name).rglob("*.md")))

        catalog_entries = []
        for artifact_file in indexed_paths:
            relative_path = artifact_file.relative_to(okf_path).as_posix()
            artifact_type = relative_path.split("/", 1)[0]
            index_line = next(
                (line for line in index_content.splitlines() if f"({relative_path})" in line),
                artifact_file.stem,
            )
            if used_directory_fallback:
                try:
                    index_line += " " + artifact_file.read_text(encoding="utf-8")
                except OSError as exc:
                    logger.warning(
                        f"OKF-Artefakt für Fallback-Katalog nicht lesbar: {artifact_file}: {exc}"
                    )
            catalog_entries.append((artifact_file, artifact_type, index_line))

        type_counts = {
            artifact_type: sum(1 for _, entry_type, _ in catalog_entries if entry_type == artifact_type)
            for artifact_type in ("concepts", "definitions", "tables", "entities", "documents")
        }
        logger.info(
            f"OKF-Katalog aus index.md: {type_counts}. "
            "Strategie=strukturierte Artefakte zuerst; documents nur als Fallback."
        )

        stopwords = {
            "aber", "als", "am", "auch", "auf", "aus", "bei", "dass", "das", "der", "die",
            "ein", "eine", "einer", "es", "für", "ich", "im", "in", "ist", "kann", "können",
            "meine", "mit", "müssen", "nicht", "oder", "sich", "sind", "und", "von", "was",
            "welche", "welcher", "welches", "werden", "wird", "wie", "zu", "zwischen",
        }

        def tokenize(text: str) -> List[str]:
            """Zerlegt Text in normalisierte, informative Suchbegriffe.

            Args:
                text: Zu zerlegender Text.

            Returns:
                List[str]: Normalisierte Begriffe ohne häufige Stoppwörter.
            """
            return [
                word.lower()
                for word in re.findall(r"\b\w+\b", text)
                if len(word) > 1 and word.lower() not in stopwords
            ]

        query_tokens = tokenize(self._query_text(mail_content, queries))

        def rank_catalog(allowed_types: Tuple[str, ...], limit: int) -> List[Tuple[Path, float]]:
            """Rangiert Einträge eines OKF-Katalogbereichs.

            Args:
                allowed_types: Zugelassene OKF-Verzeichnistypen.
                limit: Maximale Zahl vorselektierter Dateien.

            Returns:
                List[Tuple[Path, float]]: Dateipfade mit Katalogscore.
            """
            candidates = [entry for entry in catalog_entries if entry[1] in allowed_types]
            if not candidates:
                return []
            if not query_tokens:
                return [(path, 0.0) for path, _, _ in candidates[:limit]]
            tokenized_candidates = [
                tokenize(catalog_text)
                for _, _, catalog_text in candidates
            ]
            scores = BM25Okapi(tokenized_candidates).get_scores(query_tokens)
            query_token_set = set(query_tokens)
            overlap_scores = [
                len(query_token_set.intersection(candidate_tokens))
                for candidate_tokens in tokenized_candidates
            ]
            combined_scores = [
                max(float(scores[index]), 0.0) + float(overlap_scores[index])
                for index in range(len(candidates))
            ]
            ranked = sorted(
                range(len(combined_scores)),
                key=lambda index: combined_scores[index],
                reverse=True,
            )
            positive = [index for index in ranked if combined_scores[index] > 0]
            return [
                (candidates[index][0], combined_scores[index])
                for index in positive[:limit]
            ]

        structured_candidates = rank_catalog(
            ("concepts", "definitions", "tables", "entities"),
            max(max_results * 3, 10),
        )
        candidate_origin = "strukturierte OKF-Artefakte"
        if not structured_candidates:
            structured_candidates = rank_catalog(("documents",), max_results)
            candidate_origin = "Originaldokument-Fallback"
        logger.info(
            f"OKF Progressive Disclosure: index.md geprüft, "
            f"{len(structured_candidates)} Kandidaten aus '{candidate_origin}' werden gezielt geladen."
        )

        artifacts = []
        for artifact_file, catalog_score in structured_candidates:
            try:
                content = artifact_file.read_text(encoding="utf-8").strip()
            except OSError as exc:
                logger.warning(f"OKF-Artefakt konnte nicht gelesen werden: {artifact_file}: {exc}")
                continue
            if content:
                metadata, body = self._parse_okf_artifact(content)
                status = str(metadata.get("status", "stable")).lower()
                freshness, is_fresh = self._okf_freshness(metadata)
                trust_tier = self._okf_trust_tier(metadata)
                usable = status not in {"deprecated", "draft"} and is_fresh
                relative_path = artifact_file.relative_to(okf_path).as_posix()
                logger.info(
                    f"OKF-Prüfkette: Quelle={relative_path}, Typ={metadata.get('type', artifact_file.parent.name)}, "
                    f"Status={status}, Aktualität={freshness}, Trust={trust_tier}, "
                    f"Provenienz={'vorhanden' if metadata.get('sources') else 'fehlt'}, "
                    f"Verwendbar={'ja' if usable else 'nein'}"
                )
                if usable:
                    artifacts.append((artifact_file, content, body, metadata, catalog_score, freshness, trust_tier))
        if not artifacts:
            logger.info(f"OKF-Bundle enthält keine verwendbaren relevanten Artefakte: {okf_path}")
            if self.process_trace:
                self.process_trace.node("okf", "OKF", "skipped", "Keine verwendbaren Artefakte", "source")
            return ""

        selected_scores: Dict[int, float] = {}
        if query_tokens:
            scores = BM25Okapi([tokenize(body) for _, _, body, _, _, _, _ in artifacts]).get_scores(
                query_tokens
            )
            combined_scores = {
                index: float(scores[index]) + artifacts[index][4]
                for index in range(len(scores))
            }
            ranked_indices = sorted(
                range(len(scores)),
                key=lambda index: combined_scores[index],
                reverse=True,
            )
            selected_indices = [
                index
                for index in ranked_indices
                if scores[index] > 0 or artifacts[index][4] > 0
            ][:max_results]
            if not selected_indices:
                selected_indices = ranked_indices[:1]
            selected_scores = {index: combined_scores[index] for index in selected_indices}
        else:
            selected_indices = list(range(min(max_results, len(artifacts))))

        logger.info(
            f"OKF-Suche für Klasse {email_class}: {len(artifacts)} Artefakte geprüft, "
            f"{len(selected_indices)} Treffer ausgewählt."
        )
        context = f"\n\n--- STRUKTURIERTES WISSEN AUS OKF: {okf_path} ---\n"
        for result_number, index in enumerate(selected_indices, start=1):
            artifact_file, content, _, metadata, _, freshness, trust_tier = artifacts[index]
            relative_path = artifact_file.relative_to(okf_path).as_posix()
            preview = re.sub(r"\s+", " ", content).strip()[:300]
            sources = metadata.get("sources") or []
            source_resources = [
                str(source.get("resource"))
                for source in sources
                if isinstance(source, dict) and source.get("resource")
            ]
            logger.info(
                f"OKF-Treffer {result_number}/{len(selected_indices)}: "
                f"Score={selected_scores.get(index, artifacts[index][4]):.4f}, "
                f"Typ={metadata.get('type', artifact_file.parent.name)}, Quelle={relative_path}, "
                f"Status={metadata.get('status', 'stable')}, Aktualität={freshness}, "
                f"Trust={trust_tier}, Provenienz={source_resources or 'fehlt'}, Text={preview}"
            )
            context += (
                f"\n**OKF-Quelle:** `{relative_path}`\n"
                f"**OKF-Prüfung:** Status={metadata.get('status', 'stable')}; "
                f"Aktualität={freshness}; Trust={trust_tier}; "
                f"Provenienz={', '.join(source_resources) if source_resources else 'nicht angegeben'}\n"
                f"{content}\n"
            )
        context += "-------------------------------------------------\n"
        if self.process_trace:
            selected_artifacts = [
                {
                    "path": str(artifacts[index][0]),
                    "metadata": artifacts[index][3],
                    "content": artifacts[index][1],
                }
                for index in selected_indices
            ]
            self.process_trace.node("okf", "OKF", "completed", selected_artifacts, "source")
            self.process_trace.edge("questions", "okf", "Suchfragen", queries or [mail_content])
        return context

    def classify_action(
        self, mail_path: Path, additional_context: str = "", email_class: str = None
    ) -> int:
        """Klassifiziert die E-Mail in eine der Aktions-Optionen."""
        mail_content = self.mail_parser.parse(mail_path)
        mail_content = self.mail_parser.extract_latest_message(mail_content)
        options_str = "\n".join(self.ACTION_OPTIONS)

        system_prompt = "Du bist ein erfahrener Assistent an der TH Köln, der E-Mails effizient verarbeitet."
        user_prompt = f"""Analysiere die folgende E-Mail und wähle GENAU EINE der folgenden Optionen für die weitere Bearbeitung aus:

{options_str}

E-MAIL INHALT:
{mail_content}

ZUSÄTZLICHER KONTEXT:
{additional_context}

WICHTIGE ANWEISUNG:
Antworte NUR mit der Ziffer (1-4) der gewählten Option. Keine weitere Erklärung.
"""

        try:
            response = self.agent.chat(
                messages=[{"role": "user", "content": user_prompt}],
                system_prompt=system_prompt,
            )
            match = re.search(r"([1-4])", response)
            if match:
                return int(match.group(1)) - 1
        except Exception as e:
            logger.error(f"Fehler bei Aktions-Klassifizierung: {e}")

        return 0  # Default: Antwort schreiben

    def execute_mail_skill(
        self,
        skill_name: str,
        mail_path: Path,
        email_data: dict,
    ) -> str:
        """Führt einen Mail-Skill aus und erstellt einen Outlook-Entwurf.

        Args:
            skill_name (str): Anzeigename des auszuführenden Skills.
            mail_path (Path): Pfad zur E-Mail.
            email_data (dict): Metadaten der E-Mail.

        Returns:
            str: Statusmeldung über das Ergebnis der Skill-Ausführung.
        """
        skill_paths = {
            "Labor-Schließberechtigung": Path(
                "skills/mails/SKILL_Labor_Schliessberechtigung.md"
            ),
        }
        skill_path = skill_paths.get(skill_name)
        if not skill_path or not skill_path.exists():
            return f"Skill nicht gefunden: {skill_name}"

        skill_content = skill_path.read_text(encoding="utf-8")
        mail_text = self.mail_parser.parse(Path(mail_path)) or ""
        latest_mail_text = self.mail_parser.extract_latest_message(mail_text) or mail_text
        details = self.mail_parser.get_email_details(Path(mail_path))

        sender_email = details.get("from_email", "")
        sender_name = details.get("from_name", "") or email_data.get("lastname", "")
        subject = details.get("subject", "")
        cc_candidates = []
        if sender_email:
            cc_candidates.append(sender_email)
        for field_name in ("to", "cc"):
            for recipient in details.get(field_name, []):
                recipient_email = recipient.get("email", "")
                if recipient_email:
                    cc_candidates.append(recipient_email)
        cc_candidates.extend(
            re.findall(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", latest_mail_text)
        )
        user_emails_lower = {email.lower() for email in self.config.user.emails}
        unique_cc_candidates = []
        for candidate in cc_candidates:
            normalized_candidate = candidate.strip().lower()
            if not normalized_candidate or normalized_candidate in user_emails_lower:
                continue
            if normalized_candidate not in unique_cc_candidates:
                unique_cc_candidates.append(normalized_candidate)

        system_prompt = (
            "Du bist ein hilfreicher Assistent an der TH Köln. "
            "Du erstellst ausschließlich maschinenlesbare E-Mail-Entwürfe gemäß Skill."
        )
        user_prompt = f"""Nutze den folgenden Mail-Skill, um aus der eingegangenen E-Mail einen neuen E-Mail-Entwurf zu erstellen.

SKILL:
{skill_content}

METADATEN DER EINGANGSMAIL:
Absendername: {sender_name}
Absenderadresse: {sender_email}
Betreff: {subject}
Bekannte CC-Kandidaten: {'; '.join(unique_cc_candidates)}

EINGANGSMAIL:
{latest_mail_text}

Gib ausschließlich das im Skill geforderte Format mit TO, CC, BETREFF und TEXT aus.
"""
        try:
            content = self.agent.chat(
                messages=[{"role": "user", "content": user_prompt}],
                system_prompt=system_prompt,
                sender_name=sender_name,
                sender_email=sender_email,
            )
        except Exception as e:
            logger.error(f"Fehler bei Skill-Ausführung {skill_name}: {e}")
            return f"Fehler bei Skill-Ausführung: {e}"

        to_match = re.search(r"^TO:\s*(.*)$", content, re.MULTILINE)
        cc_match = re.search(r"^CC:\s*(.*)$", content, re.MULTILINE)
        subject_match = re.search(r"^BETREFF:\s*(.*)$", content, re.MULTILINE)
        body_match = re.search(r"TEXT:\s*\n?(.*)", content, re.DOTALL)

        recipient = to_match.group(1).strip() if to_match else ""
        if recipient.startswith("TODO_"):
            recipient = ""
        cc_text = cc_match.group(1).strip() if cc_match else ""
        cc_list = [entry.strip() for entry in cc_text.split(";") if entry.strip()]
        if not cc_list:
            cc_list = unique_cc_candidates
        reply_subject = (
            subject_match.group(1).strip()
            if subject_match
            else "Schließberechtigung Raum 1.242"
        )
        reply_body = body_match.group(1).strip() if body_match else content.strip()

        success = create_outlook_draft(
            reply_subject,
            reply_body,
            recipient=recipient,
            cc=cc_list,
            attachments=[],
        )
        if success:
            if recipient:
                return "Outlook Entwurf per Skill erstellt; Eingangsmail archiviert."
            return (
                "Outlook Entwurf per Skill erstellt; "
                "Empfängeradresse bitte ergänzen; Eingangsmail archiviert."
            )

        identifier_path = (
            email_data.get("new_identifier_path")
            or email_data.get("identifier_path")
            or Path(mail_path).parent
        )
        fallback_path = (
            Path(identifier_path) / f"{Path(mail_path).stem}_{skill_name}_draft.md"
        )
        fallback_content = (
            f"TO: {recipient}\n"
            f"CC: {'; '.join(cc_list)}\n"
            f"BETREFF: {reply_subject}\n\n"
            f"{reply_body}\n"
        )
        fallback_path.write_text(fallback_content, encoding="utf-8")
        return f"Skill-Entwurf als Datei erstellt: {fallback_path.name}; Eingangsmail archiviert."

    def execute_action(
        self,
        action_idx: int,
        mail_path: Path,
        email_data: dict,
        instructions: Optional[str] = None,
    ) -> str:
        """Führt die gewählte Aktion für eine E-Mail aus.

        Args:
            action_idx (int): Index der auszuführenden Aktion.
            mail_path (Path): Pfad zur E-Mail.
            email_data (dict): Metadaten der E-Mail.
            instructions (Optional[str]): Zusätzliche Hinweise oder Regieanweisungen für die Antwort.

        Returns:
            str: Statusmeldung über das Ergebnis der Aktion.
        """
        latest_mail = mail_path
        if self.process_trace:
            self.process_trace.node(
                "input_mail",
                "Eingangsmail",
                "completed",
                {"path": str(mail_path), "metadata": email_data},
                "input",
            )
            self.process_trace.node("profile", "Lebenslauf / Steckbrief", "running", category="context")
        if action_idx == 1:  # 2) Nur archivieren
            if self.process_trace:
                self.process_trace.node("profile", "Lebenslauf / Steckbrief", "skipped", "Nur archivieren", "context")
                self.process_trace.node("archive", "E-Mail archivieren", "completed", str(latest_mail), "output")
                self.process_trace.edge("input_mail", "archive", "Archivpfad", str(latest_mail))
            return "E-Mail archiviert."

        student_email = ""
        sender_name = ""
        try:
            with extract_msg.openMsg(str(latest_mail)) as msg:
                student_email = msg.sender
                sender_name = msg.senderName or email_data.get("lastname", "Unbekannt")
        except Exception:
            logger.warning(f"Absender konnte nicht aus {latest_mail} gelesen werden.", exc_info=True)

        person_profile = (
            self.profiler.get_profile(student_email) if student_email else None
        )
        user_profile = self.profiler.get_profile(self.config.user.emails[0])
        if self.process_trace:
            profile_data = {"person": person_profile, "tool_user": user_profile}
            self.process_trace.node("profile", "Lebenslauf / Steckbrief", "completed", profile_data, "context")
            self.process_trace.edge("input_mail", "profile", "Absender", student_email)

        first_name = "Unknown"
        try:
            with extract_msg.openMsg(str(latest_mail)) as msg:
                from email_classifier.scripts.sort_emails import extract_firstname

                first_name = extract_firstname(msg.sender)
        except Exception:
            logger.warning(f"Vorname konnte nicht aus {latest_mail} gelesen werden.", exc_info=True)

        # Spracherkennung und Anrede-Präferenz
        mail_text = self.mail_parser.parse(latest_mail)
        detected_language = self._detect_language(mail_text)
        honorific = self._extract_honorific_preference(person_profile)

        user_full_name = self.config.user.name
        user_first_name = user_full_name.split()[0] if user_full_name else "Daniel"

        gender = self.profiler.get_gender(student_email, first_name) if student_email else self.summarizer.determine_gender(first_name)

        if honorific == "Du":
            salutation = f"Hallo {first_name}" if first_name != "Unknown" else "Hallo"
            signature = f"Viele Grüße,\n{user_first_name}"
        else:
            salutation = f"Guten Tag {gender} {email_data.get('lastname', '')}"
            signature = f"Viele Grüße,\n{user_full_name}"
        
        if detected_language == "English":
            if honorific == "Du":
                salutation = f"Hi {first_name}" if first_name != "Unknown" else "Hi"
                signature = f"Best regards,\n{user_first_name}"
            else:
                salutation = f"Dear {gender} {email_data.get('lastname', '')}"
                # Map Herr/Frau to Mr./Ms.
                salutation = salutation.replace("Herr", "Mr.").replace("Frau", "Ms.")
                signature = f"Best regards,\n{user_full_name}"
        add_ctx = f"Anrede: {salutation}\nAbschluss: {signature}\n"
        if user_profile:
            add_ctx += (
                f"\nDein eigener Steckbrief (Nutzer des Tools):\n{user_profile}\n"
            )
        if person_profile:
            add_ctx += f"\nPersonen-Steckbrief (Student):\n{person_profile}\n"
        add_ctx += f"Studenten-E-Mail: {student_email}\n"

        persona_path = Path("skills/SKILL_persona.md")
        apt_skill_path = Path("skills/SKILL_Appointment.md")
        skill_path = Path(f"skills/SKILL_{email_data.get('new_class', email_data.get('class', 'Other'))}.md")
        if not skill_path.exists():
            skill_path = (
                Path(__file__).parent.parent
                / "skills"
                / f"SKILL_{email_data.get('new_class', email_data.get('class', 'Other'))}.md"
            )

        # Action Logic Mapping
        reply_subject = ""
        reply = ""
        should_attach = False

        # Delayed summary generation
        summary_content = ""
        if action_idx in [0, 2, 3]:  # Reply-related actions
            identifier_path = email_data.get("new_identifier_path") or email_data.get(
                "identifier_path"
            )
            if identifier_path:
                summary_file = identifier_path / ".emails_summary.md"
                # For simplicity, we always re-generate or check freshness here
                # Or just load if exists, and generate if not.
                # Since we want it to be current:
                email_files = list(identifier_path.rglob("*.msg")) + list(
                    identifier_path.rglob("*.eml")
                )
                dated_emails = []
                for f in email_files:
                    try:
                        dated_emails.append((self.mail_parser.get_email_date(f), f))
                    except Exception:
                        logger.debug(f"Datum konnte nicht gelesen werden: {f}", exc_info=True)
                        dated_emails.append((datetime.min, f))
                dated_emails.sort(key=lambda x: x[0])

                latest_date = dated_emails[-1][0] if dated_emails else datetime.min

                if not summary_file.exists() or latest_date > datetime.fromtimestamp(
                    summary_file.stat().st_mtime
                ):
                    c_content = ""
                    for d, f in dated_emails:
                        p = self.mail_parser.parse(f)
                        if p:
                            c_content += f"\n--- EMAIL VOM {d} ---\n{p}\n"
                    summary_content = self.summarizer.summarize_email_conversation(
                        identifier_path.name, c_content
                    )
                    if summary_content:
                        summary_file.write_text(summary_content, encoding="utf-8")
                else:
                    summary_content = summary_file.read_text(encoding="utf-8")

        reply_instructions = instructions or email_data.get("instructions")
        reply_subject, reply, should_attach = self.generate_reply(
            latest_mail,
            summary_content,
            skill_path,
            "",
            persona_path,
            add_ctx,
            apt_skill_path,
            sender_name,
            student_email,
            action_idx=action_idx,
            detected_language=detected_language,
            honorific=honorific,
            email_class=email_data.get("new_class", email_data.get("class")),
            instructions=reply_instructions,
        )
        if self.process_trace:
            self.process_trace.node(
                "mail_draft",
                "Mailentwurf",
                "completed",
                {"subject": reply_subject, "body": reply, "attach": should_attach},
                "output",
            )
            self.process_trace.edge("llm", "mail_draft", "LLM-Ausgabe", reply)

        if reply_subject == "NO_REPLY_NEEDED":
            return f"Keine Antwort erforderlich ({reply})"

        if reply.startswith("APPOINTMENT_BOOKED"):
            apt_info = self.agent.last_appointment_info
            if apt_info and "start_time" in apt_info:
                return f"Termin gebucht ({apt_info['start_time']})"

            # If we are here, something went wrong although LLM said APPOINTMENT_BOOKED
            err = getattr(self.agent, "last_tool_error", None)
            if err and "Vergangenheit" in str(err):
                return "Keine Antwort erforderlich (Archiviert (Termin in Vergangenheit))"
            return f"Fehler bei Terminbuchung: {err}" if err else "Fehler bei Terminbuchung (Tool wurde nicht erfolgreich aufgerufen)."

        # Entwurf erstellen
        cc_list = []
        try:
            with extract_msg.openMsg(str(latest_mail)) as msg:
                if msg.recipients:
                    for rec in msg.recipients:
                        rec_email = rec.email or rec.name
                        if (
                            rec_email
                            and all(
                                e.lower() not in rec_email.lower()
                                for e in self.config.user.emails
                            )
                            and rec_email.lower() != student_email.lower()
                        ):
                            cc_list.append(rec_email)
        except Exception:
            logger.debug("CC-Empfänger konnten nicht gelesen werden.", exc_info=True)

        attachments = [latest_mail]
        if should_attach and email_data.get("new_class", email_data.get("class")) == "PO-Wechsel":
            pdf = self.config.po_wechsel_pdf
            if pdf.exists():
                attachments.append(pdf)

        from mcp_university.utils.outlook import create_outlook_draft

        success = create_outlook_draft(
            reply_subject or latest_mail.stem,
            reply,
            recipient=student_email,
            cc=cc_list,
            attachments=attachments,
        )
        if success:
            if self.process_trace:
                self.process_trace.node(
                    "final_mail",
                    "Finale Mail in Outlook",
                    "completed",
                    {"subject": reply_subject, "body": reply, "recipient": student_email, "cc": cc_list},
                    "output",
                )
                self.process_trace.edge("mail_draft", "final_mail", "Geprüfter Entwurf", reply)
            return "Outlook Entwurf erstellt"
        else:
            identifier_path = (
                email_data.get("new_identifier_path")
                or email_data.get("identifier_path")
                or latest_mail.parent
            )
            r_path = identifier_path / f"{latest_mail.stem}_reply.md"
            r_path.write_text(reply, encoding="utf-8")
            if self.process_trace:
                self.process_trace.node("final_mail", "Finale Mail als Datei", "completed", str(r_path), "output")
                self.process_trace.edge("mail_draft", "final_mail", "Fallback", reply)
            return f"Datei erstellt: {r_path.name}"

    def run_sort(
        self, source_dir: str, method: str = "transformer", mode: str = "combined", dry_run: bool = False
    ) -> List[Dict]:
        """Sortiert E-Mails basierend auf Klassifizierung.

        Args:
            source_dir: Quellverzeichnis.
            method: Klassifizierungsmethode.
            mode: Merkmalsextraktion.
            dry_run: Falls True, werden die Dateien nicht verschoben.

        Returns:
            List[Dict]: Liste der (verschobenen) E-Mails.
        """
        logger.info(f"Sortiere E-Mails in {source_dir} (dry_run={dry_run})...")
        source_root = Path(source_dir)
        model_path = resolve_model_path("data/email_classifier.pkl", method, mode)

        if not model_path.exists():
            raise FileNotFoundError(f"Modell-Datei nicht gefunden: {model_path}")

        results = process_emails(source_root, model_path, self.class_paths, dry_run=dry_run)
        if not dry_run:
            write_report(source_root, results)
        return results

    def relocate_emails(self, email_changes: List[Dict]) -> List[str]:
        """Verschiebt E-Mails in neue Ordner basierend auf Benutzerkorrektur.

        Gibt eine Liste von Fehlermeldungen zurück, falls Probleme aufgetreten sind.
        """
        errors = []
        for change in email_changes:
            try:
                old_path = Path(change["path"])

                # Fallback: Falls die Datei am ursprünglichen Ort nicht existiert,
                # prüfen wir den 'latest_mail' Pfad, da dieser in der GUI primär genutzt wird.
                if not old_path.exists() and "latest_mail" in change:
                    candidate = Path(change["latest_mail"])
                    if candidate.exists():
                        logger.info(
                            f"E-Mail an {old_path} nicht gefunden, nutze fallback {candidate}"
                        )
                        old_path = candidate

                if not old_path.exists():
                    err = f"E-Mail {old_path} konnte nicht gefunden werden."
                    logger.error(err)
                    errors.append(f"{change.get('lastname', 'Unbekannt')}: {err}")
                    continue

                new_class = change["new_class"]
                old_class = change["class"]
                lastname = change["lastname"]

                try:
                    date = self.mail_parser.get_email_date(old_path)
                except Exception:
                    logger.debug(f"Datum konnte nicht gelesen werden: {old_path}", exc_info=True)
                    date = datetime.now()
                semester = get_semester(date)

                if new_class == "Others":
                    if change["folder"] == "Inbox":
                        target_dir = self.config.manual_reply_inbox_dir
                    elif change["folder"] == "SentItems":
                        target_dir = self.config.manual_reply_sent_dir
                    else:
                        target_dir = self.config.future_others_dir
                else:
                    if new_class not in self.class_paths:
                        err = f"Klasse {new_class} nicht in Konfiguration gefunden."
                        logger.error(err)
                        errors.append(f"{lastname}: {err}")
                        continue
                    class_base_path = Path(self.class_paths[new_class])

                    student_dir = find_student_folder(class_base_path, lastname)
                    if not student_dir:
                        student_dir = class_base_path / semester / lastname
                    target_dir = student_dir / change["folder"]

                target_dir.mkdir(parents=True, exist_ok=True)

                # 1. Save attachments if requested
                if change.get("save_attachments"):
                    attachment_target = target_dir.parent
                    logger.info(
                        f"Speichere Anhänge von {old_path.name} in {attachment_target}"
                    )
                    try:
                        self.mail_parser.save_attachments(old_path, attachment_target)
                    except Exception as e:
                        err = f"Fehler beim Speichern der Anhänge: {e}"
                        logger.error(err)
                        errors.append(f"{lastname}: {err}")

                # Prüfen, ob Quell- und Zielpfad identisch sind
                dest_path = target_dir / old_path.name
                is_same_file = False
                try:
                    if old_path.resolve() == dest_path.resolve():
                        is_same_file = True
                except OSError:
                    pass

                if is_same_file:
                    logger.info(
                        f"Verschieben übersprungen: Quelle und Ziel sind identisch ({old_path})"
                    )
                    change["new_path"] = old_path
                    change["new_identifier_path"] = target_dir.parent
                else:
                    logger.info(
                        f"Relocating {old_path.name} from {old_class} to {new_class}"
                    )
                    match = re.match(r"(\d{8}_\d{6})", old_path.name)
                    files_to_process = [old_path]
                    if match:
                        date_prefix = match.group(1)
                        for md_file in old_path.parent.glob(f"{date_prefix}*.md"):
                            if md_file != old_path:
                                files_to_process.append(md_file)

                    for f in files_to_process:
                        dest = target_dir / f.name
                        logger.info(f"Verschiebe {f.name} nach {dest}")
                        if dest.exists() and dest.resolve() != f.resolve():
                            dest.unlink()

                        if f.resolve() != dest.resolve():
                            shutil.move(str(f), str(dest))

                        if f == old_path:
                            change["new_path"] = dest
                            change["new_identifier_path"] = target_dir.parent

                # Ordner aufräumen
                old_folder = old_path.parent
                old_student_folder = old_folder.parent
                target_student_folder = target_dir.parent

                def has_emails(student_folder: Path):
                    """Prüft, ob der Student-Ordner noch E-Mails enthält."""
                    for sub in ["Inbox", "SentItems"]:
                        p = student_folder / sub
                        if p.exists() and p.is_dir():
                            if any(p.glob("*.msg")) or any(p.glob("*.eml")):
                                return True
                    return False

                if not has_emails(old_student_folder):
                    summary_file = old_student_folder / ".emails_summary.md"
                    if not summary_file.exists():
                        summary_file = old_folder / ".emails_summary.md"

                    if summary_file.exists():
                        dest_summary = target_student_folder / ".emails_summary.md"
                        if not dest_summary.exists():
                            logger.info(
                                f"Verschiebe Zusammenfassung nach {dest_summary}"
                            )
                            shutil.move(str(summary_file), str(dest_summary))
                        else:
                            logger.info(
                                f"Zusammenfassung im Ziel existiert bereits. Lösche {summary_file}"
                            )
                            summary_file.unlink()

                def delete_if_empty(folder: Path):
                    """Löscht einen Ordner, wenn er leer ist."""
                    if folder.exists() and folder.is_dir():
                        items = list(folder.iterdir())
                        if not items:
                            logger.info(f"Lösche leeren Ordner {folder}")
                            folder.rmdir()
                            return True
                    return False

                if delete_if_empty(old_folder):
                    parent_folder = old_folder.parent
                    if parent_folder.name == lastname:
                        delete_if_empty(parent_folder)

            except Exception as e:
                err = f"Unerwarteter Fehler bei Verarbeitung von {change.get('lastname', 'unbekannt')}: {e}"
                logger.exception(err)
                errors.append(err)

        return errors

    @staticmethod
    def _contains_internal_source_disclosure(reply_text: str) -> bool:
        """Erkennt technische Hinweise auf interne Grundlagen eines Entwurfs.

        Args:
            reply_text (str): Zu prüfender E-Mail-Text.

        Returns:
            bool: ``True``, wenn der Text interne Wissens- oder Retrievaltechnik erwähnt.
        """
        disclosure_patterns = (
            r"\bwissensquell(?:e|en)\b",
            r"\bknowledge sources?\b",
            r"\b(?:rag|retrieval)\b",
            r"\bmemory[- ]chunks?\b",
            r"\b(?:bereitgestellte[nmrs]?|obige[nmrs]?) kontext\b",
            r"\b(?:datenbank|database)\b.{0,50}\b(?:hinterlegt|gespeichert|available|stored)\b",
        )
        return any(
            re.search(pattern, reply_text, flags=re.IGNORECASE | re.DOTALL)
            for pattern in disclosure_patterns
        )

    def _ensure_external_reply_text(
        self,
        reply_text: str,
        detected_language: str,
        sender_name: Optional[str],
        sender_email: Optional[str],
    ) -> str:
        """Entfernt technische Hinweise auf die interne Antworterstellung.

        Args:
            reply_text (str): Vom Modell erzeugter E-Mail-Text.
            detected_language (str): Sprache des E-Mail-Entwurfs.
            sender_name (Optional[str]): Name des ursprünglichen Absenders.
            sender_email (Optional[str]): Adresse des ursprünglichen Absenders.

        Returns:
            str: Extern geeigneter E-Mail-Text ohne interne Quellenhinweise.
        """
        if not self._contains_internal_source_disclosure(reply_text):
            return reply_text
        logger.warning(
            "E-Mail-Entwurf enthält einen internen Quellenhinweis und wird neu formuliert."
        )
        rewrite_prompt = f"""Formuliere den folgenden E-Mail-Text auf {detected_language} neu.
Bewahre Anrede, Inhalt, Ton und Verabschiedung. Entferne ausnahmslos jeden Hinweis auf
Wissensquellen, Datenbanken, Retrieval, RAG, Memory-Chunks, bereitgestellten Kontext oder
die technische Erstellung des Textes. Formuliere fehlende Gewissheit natürlich aus Sicht
des Absenders. Gib ausschließlich den fertigen E-Mail-Text zurück.

E-MAIL-TEXT:
{reply_text}
"""
        try:
            rewritten_text = self.agent.chat(
                messages=[{"role": "user", "content": rewrite_prompt}],
                system_prompt="Du überarbeitest einen E-Mail-Entwurf für externe Empfänger.",
                sender_name=sender_name,
                sender_email=sender_email,
            ).strip()
        except Exception:
            logger.exception("Interner Quellenhinweis konnte nicht neu formuliert werden.")
            rewritten_text = ""
        if rewritten_text and not self._contains_internal_source_disclosure(rewritten_text):
            return rewritten_text
        logger.error(
            "Neu formulierter E-Mail-Entwurf enthält weiterhin interne Quellenhinweise."
        )
        if detected_language.lower().startswith("german"):
            return "Dazu kann ich Ihnen derzeit leider keine verlässliche Auskunft geben."
        return "Unfortunately, I cannot currently provide reliable information on this matter."

    def generate_reply(
        self,
        mail_path: Path,
        summary_content: str = "",
        skill_path: Path = None,
        conversation_content: str = "",
        persona_path: Path = None,
        additional_context: str = "",
        appointment_skill_path: Path = None,
        sender_name: str = None,
        sender_email: str = None,
        action_idx: int = None,
        email_class: str = None,
        detected_language: str = "German",
        honorific: str = "Sie",
        instructions: Optional[str] = None,
    ) -> Tuple[str, str, bool]:
        """Generiert eine Antwortmail mit dem LLM in mehreren Schritten.

        Args:
            mail_path (Path): Pfad zur E-Mail-Datei.
            summary_content (str): Zusammenfassung des bisherigen Schriftverkehrs.
            skill_path (Path): Pfad zur Skill-Datei.
            conversation_content (str): Inhalt des bisherigen Schriftverkehrs.
            persona_path (Path): Pfad zur Persona-Datei.
            additional_context (str): Zusätzlicher Kontext für das LLM.
            appointment_skill_path (Path): Pfad zur Terminverwaltungs-Skill-Datei.
            sender_name (str): Name des Absenders.
            sender_email (str): E-Mail-Adresse des Absenders.
            action_idx (int): Index der gewählten Aktion.
            email_class (str): E-Mail-Klasse.
            detected_language (str): Die erkannte Sprache der E-Mail.
            honorific (str): Die bevorzugte Anrede ('Du' oder 'Sie').
            instructions (Optional[str]): Zusätzliche Hinweise oder Regieanweisungen für die E-Mail-Antwort.

        Returns:
            Tuple[str, str, bool]: Betreff, Antworttext und ob ein Anhang beigefügt werden soll.
        """
        mail_content = self.mail_parser.parse(mail_path)
        mail_content = self.mail_parser.extract_latest_message(mail_content)
        if self.process_trace:
            self.process_trace.node(
                "input_mail",
                "Eingangsmail",
                "completed",
                {"path": str(mail_path), "content": mail_content},
                "input",
            )
            self.process_trace.node(
                "conversation",
                "Bisherige Konversation",
                "completed" if summary_content else "skipped",
                summary_content,
                "context",
            )
        if action_idx == 1:  # 2) Nur archivieren
            return "NO_REPLY_NEEDED", "Archivieren", False

        okf_bundle_path = self._resolve_okf_path(email_class) if email_class else None
        if email_class == "PAV_PO-Wechsel" and okf_bundle_path is None:
            okf_bundle_path = self.config.okf_bundle_dir
        if okf_bundle_path:
            additional_context += f"\n\nOKF_BUNDLE_PATH: {okf_bundle_path}\n"

        if self.debug:
            extracted_file = mail_path.parent / f"{mail_path.stem}_extracted.md"
            extracted_file.write_text(mail_content, encoding="utf-8")


        appointment_skill_content = ""
        if appointment_skill_path and appointment_skill_path.exists():
            appointment_skill_content = appointment_skill_path.read_text(
                encoding="utf-8"
            )

        persona_content = ""
        if persona_path and persona_path.exists():
            persona_content = persona_path.read_text(encoding="utf-8")

        system_prompt = f"Du bist ein hilfreicher Assistent an der TH Köln. Verfasse eine Antwort-E-Mail auf {detected_language}."

        # Action-specific flags
        skip_step1 = False
        force_appointment_slots = False
        force_calendar_booking = False
        force_colloquium = False
        skip_step12 = False
        force_final_submission = False

        if action_idx is not None:
            if action_idx == 0:  # 1) Antwort schreiben
                skip_step1 = False
                skip_step12 = True
            elif action_idx == 2:  # 3) Aufgabe im Kalender / Finale Abgabe
                skip_step1 = True
                force_final_submission = True
            elif action_idx == 3:  # 4) Termin für Kolloquium
                force_colloquium = True
                skip_step12 = True

        # STEP 1: APPOINTMENT
        if not skip_step1:
            logger.info("Schritt 1: Prüfe Terminrelevanz...")
            if self.process_trace:
                self.process_trace.node("llm", "LLM", "running", {"model": self.config.llm.model}, "model")
                self.process_trace.node("appointment", "Terminprüfung", "running", category="decision")
                self.process_trace.node("appointments", "appointments.md", "pending", category="source")
                self.process_trace.node("free_slots", "free_slots.md", "pending", category="source")

            forced_instr = ""
            if force_appointment_slots:
                forced_instr = "\nERZWUNGENE AKTION: Diese E-Mail ist eine Terminanfrage. Du MUSST ZWINGEND get_appointment_slots aufrufen."
            elif force_calendar_booking:
                forced_instr = "\nERZWUNGENE AKTION: Diese E-Mail bestätigt einen Termin. Du MUSST ZWINGEND manage_calendar_appointment aufrufen."
            elif force_colloquium:
                forced_instr = "\nERZWUNGENE AKTION: Diese E-Mail bestätigt ein Kolloquium. Du MUSST ZWINGEND manage_calendar_appointment mit is_colloquium=True aufrufen."

            summary_part = ""
            if summary_content:
                summary_part = f"\nZUSAMMENFASSUNG DER BISHERIGEN KONVERSATION (ORDNER-ZUSAMMENFASSUNG):\n{summary_content}\n"

            instructions_part = ""
            if instructions and instructions.strip():
                instructions_part = (
                    f"\nBESONDERE HINWEISE / REGIEANWEISUNGEN DES NUTZERS:\n{instructions.strip()}\n"
                )

            appointment_user_prompt = f"""Du bist ein Tool-Calling-Agent. Deine EINZIGE Aufgabe ist es, basierend auf der E-Mail und dem TERMINVERWALTUNG SKILL die korrekte Aktion auf {detected_language} auszuführen. Nutze die Anrede '{honorific}'.

HEUTE IST: {datetime.now(ZoneInfo("Europe/Berlin")).strftime("%A, den %d.%m.%Y %H:%M")}

PERSONA:
{persona_content}

TERMINVERWALTUNG SKILL:
{appointment_skill_content}

ZUSÄTZLICHER KONTEXT:
{additional_context}
{summary_part}{instructions_part}
AKTUELLE E-MAIL:
{mail_content}{forced_instr}

WICHTIGE ANWEISUNGEN:
- Wenn eine Zusage (Terminbestätigung) oder ein konkreter Terminvorschlag vorliegt:
  1. Wende das Chain-of-Thought (Schritt-für-Schritt-Denken) laut Skill an, um den gewünschten Termin zu bestimmen.
  2. Rufe das Tool `read_file` mit dem Pfad `data/appointments.md` auf, um die bestehenden Termine und Blocker zu lesen.
  3. Prüfe intelligent, ob zu dieser Zeit bereits ein anderer Termin vorliegt oder nur ein Blocker für genau diesen Termin.
  4. Falls belegt (ein ganz anderer Termin steht im Wege): Rufe `get_appointment_slots` auf, um freie Alternativen aus `data/free_slots.md` zu laden, wende die Wochentags- und Präsenz-/Online-Filterung laut Skill an, und schlage diese in deiner Antwort vor (beachte dabei zwingend die Formatierungsregeln mit Bindestrichen `-` statt Sternchen `*` und ohne Fettformatierung `**`).
  5. Falls frei (kein Termin oder nur der passende Blocker für diesen Termin): Rufe das Tool `manage_calendar_appointment` auf. Falls es ein Kolloquium ist, setze is_colloquium=True.
  6. Antworte EXAKT mit 'APPOINTMENT_BOOKED' erst NACHDEM das Tool 'manage_calendar_appointment' erfolgreich aufgerufen wurde.
- Wenn eine Terminanfrage vorliegt:
  1. Rufe das Tool `read_file` mit `data/appointments.md` auf, um Kalendereinträge/Orte für die Präsenzanalyse zu lesen.
  2. Rufe das Tool `get_appointment_slots` auf, um freie Terminslots aus `data/free_slots.md` zu laden.
  3. Wende zwingend die Wochentags-Filterung (falls in der E-Mail konkrete Wochentage wie z.B. Mittwoch oder Freitag genannt wurden, **ausschließlich** Slots an diesen Wochentagen vorschlagen) und die Standort-Filterung (Präsenz an Campus-Tagen für In-Person/Kolloquium, Online bevorzugt an Nicht-Campus-Tagen) gemäß dem SKILL an.
  4. Formatiere alle vorgeschlagenen Terminslots in der Antwortmail zwingend mit Bindestrichen (`-`) als Aufzählungszeichen und verwende NIEMALS Fettformatierung (`**...**`).
- Wenn KEIN Bezug zu Terminen vorliegt: Antworte EXAKT mit 'NO_APPOINTMENT_RELEVANCE'.

VERBOTE:
- Antworte NIEMALS mit einer Analyse des Skills ohne konkrete Tool-Aktion.
- Verwende NIEMALS das Sendedatum der vorherigen E-Mail im Mail-Header (z.B. 16.07.2026) als Terminzeitpunkt, sondern nutze den Wochentagsabgleich gemäß des Skills.
- Formatiere Terminvorschläge NIEMALS mit `**...**` oder mit Sternchen (`*`) als Aufzählung, sondern nutze immer Bindestriche (`-`).
"""
            try:
                content = self.agent.chat(
                    messages=[{"role": "user", "content": appointment_user_prompt}],
                    system_prompt=system_prompt,
                    sender_name=sender_name,
                    sender_email=sender_email,
                )
                if self.process_trace:
                    self.process_trace.node("appointment", "Terminprüfung", "completed", content, "decision")
                    self.process_trace.edge("input_mail", "appointment", "Mail + Terminkontext", appointment_user_prompt)
                    self.process_trace.node("llm", "LLM", "completed", content, "model")
                    self.process_trace.skip_if_pending(
                        "appointments", "appointments.md", "Vom LLM nicht benötigt", "source"
                    )
                    self.process_trace.skip_if_pending(
                        "free_slots", "free_slots.md", "Vom LLM nicht benötigt", "source"
                    )
                if "APPOINTMENT_BOOKED" in content:
                    apt_info = self.agent.last_appointment_info
                    if apt_info and "start_time" in apt_info:
                        apt_text = f"APPOINTMENT_BOOKED|{apt_info['start_time']}"
                        return "APPOINTMENT_BOOKED", apt_text, False

                    # Tool call failed or was not made
                    err = getattr(self.agent, "last_tool_error", None)
                    if err and "Vergangenheit" in str(err):
                        return "NO_REPLY_NEEDED", "Archiviert (Termin in Vergangenheit)", False
                    err_msg = f"FEHLER: Termin konnte nicht gebucht werden. {err}" if err else "FEHLER: Terminbuchungs-Tool wurde nicht aufgerufen."
                    return "APPOINTMENT_BOOKING_FAILED", err_msg, False
                if "NO_APPOINTMENT_RELEVANCE" not in content:
                    should_attach = "ANHANG: JA" in content
                    reply_subject = (
                        content.split("BETREFF:", 1)[1].split("TEXT:", 1)[0].strip()
                        if "BETREFF:" in content
                        else ""
                    )
                    reply_text = (
                        content.split("TEXT:", 1)[1].strip()
                        if "TEXT:" in content
                        else content
                    )
                    reply_text = self._ensure_external_reply_text(
                        reply_text,
                        detected_language,
                        sender_name,
                        sender_email,
                    )
                    return reply_subject, reply_text, should_attach
            except Exception as e:
                logger.error(f"Fehler in Schritt 1 (Appointment): {e}")

        # STEP 1.2: FINAL SUBMISSION
        fs_skill_path = Path("skills/SKILL_FinalSubmission.md")
        if not fs_skill_path.exists():
            fs_skill_path = (
                Path(__file__).parent.parent / "skills" / "SKILL_FinalSubmission.md"
            )

        if not skip_step12 and fs_skill_path.exists():
            logger.info("Schritt 1.2: Prüfe auf finale Abgabe...")
            if self.process_trace:
                self.process_trace.node("final_submission", "Finale Abgabe prüfen", "running", category="decision")
            fs_content = fs_skill_path.read_text(encoding="utf-8")

            forced_instr = ""
            if force_final_submission:
                forced_instr = "\nERZWUNGENE AKTION: Dies ist eine finale Abgabe. Du MUSST ZWINGEND manage_calendar_appointment, save_email_attachments und create_colloquium_config aufrufen."

            fs_prompt = f"""Prüfe die folgende E-Mail auf eine finale Abgabe basierend auf dem FINALE ABGABE SKILL. Antworte auf {detected_language} und nutze die Anrede '{honorific}'.

HEUTE IST: {datetime.now(ZoneInfo("Europe/Berlin")).strftime("%A, den %d.%m.%Y %H:%M")}

FINALE ABGABE SKILL:
{fs_content}

AKTUELLE E-MAIL:
{mail_content}
PFAD ZUR E-MAIL: {mail_path}{forced_instr}

WICHTIGE ANWEISUNG:
1. Falls es eine finale Abgabe ist: Rufe ZUERST die Tools `manage_calendar_appointment`, `save_email_attachments` und `create_colloquium_config` (mit dem Dateinamen der PDF aus dem Anhang) auf.
2. Falls es KEINE finale Abgabe ist, antworte EXAKT mit: NO_FINAL_SUBMISSION_RELEVANCE
"""
            try:
                content = self.agent.chat(
                    messages=[{"role": "user", "content": fs_prompt}],
                    system_prompt=system_prompt,
                    sender_name=sender_name,
                    sender_email=sender_email,
                )
                if self.process_trace:
                    self.process_trace.node("final_submission", "Finale Abgabe prüfen", "completed", content, "decision")
                    self.process_trace.edge("input_mail", "final_submission", "Mail + Skill", fs_prompt)
                    self.process_trace.node("llm", "LLM", "completed", content, "model")
                if "NO_FINAL_SUBMISSION_RELEVANCE" not in content:
                    should_attach = "ANHANG: JA" in content
                    reply_subject = (
                        content.split("BETREFF:", 1)[1].split("TEXT:", 1)[0].strip()
                        if "BETREFF:" in content
                        else ""
                    )
                    reply_text = (
                        content.split("TEXT:", 1)[1].strip()
                        if "TEXT:" in content
                        else content
                    )
                    reply_text = self._ensure_external_reply_text(
                        reply_text,
                        detected_language,
                        sender_name,
                        sender_email,
                    )
                    return reply_subject, reply_text, should_attach
            except Exception as e:
                logger.error(f"Fehler in Schritt 1.2 (FinalSubmission): {e}")

        # STEP 1.5: NECESSITY (only if not forced)
        if action_idx is None:
            logger.info("Schritt 1.5: Prüfe Notwendigkeit...")
            nec_prompt = f"""Prüfe, ob die E-Mail eine Antwort erfordert. Antworte auf {detected_language}.
PERSONA: {persona_content}
KONTEXT: {additional_context}
E-MAIL: {mail_content}
- Falls KEINE Antwort nötig, antworte EXAKT: NO_REPLY_NEEDED|BEGRÜNDUNG
- Sonst: REPLY_NEEDED
"""
            try:
                content = self.agent.chat(
                    messages=[{"role": "user", "content": nec_prompt}],
                    system_prompt=system_prompt,
                    sender_name=sender_name,
                    sender_email=sender_email,
                )
                if content.startswith("NO_REPLY_NEEDED"):
                    return (
                        "NO_REPLY_NEEDED",
                        content.split("|", 1)[1]
                        if "|" in content
                        else "Keine Begründung",
                        False,
                    )
            except Exception:
                logger.debug("NO_REPLY-Prüfung fehlgeschlagen.", exc_info=True)

        # Source order: structured OKF, semantic Memory index, official web cache.
        # All available contexts are combined; the prompt below defines authority on conflicts.
        retrieval_queries = None
        if email_class:
            has_memory_source = email_class in self.class_to_memory_index
            has_okf_source = bool(self.memory_paths.get(email_class))
            has_web_source = self.web_crawler_manager.is_configured(email_class)
            if has_memory_source or has_okf_source or has_web_source:
                retrieval_queries = self._generate_retrieval_queries(mail_content, email_class)

            okf_context = self._get_okf_context(
                mail_content,
                email_class,
                queries=retrieval_queries,
            )
            if okf_context:
                additional_context += okf_context
            retrieved_context = self._get_memory_context(
                mail_content,
                email_class,
                queries=retrieval_queries,
            )
            if retrieved_context:
                additional_context += retrieved_context

        # Web crawler source logic (crawled pages and PDFs)
        if email_class and self.web_crawler_manager.is_configured(email_class):
            if self.process_trace:
                self.process_trace.node("web", "Webseiten", "running", {"email_class": email_class}, "source")
            logger.info(f"Klasse {email_class} hat eine konfigurierte Web-Quelle. Rufe relevante Abschnitte ab...")
            web_context = self.web_crawler_manager.get_relevant_context(
                email_class,
                mail_content,
                queries=retrieval_queries,
            )
            if web_context:
                additional_context += web_context
            if self.process_trace:
                self.process_trace.node("web", "Webseiten", "completed" if web_context else "skipped", web_context, "source")
                self.process_trace.edge("questions", "web", "Suchfragen", retrieval_queries)
        elif self.process_trace:
            self.process_trace.node("web", "Webseiten", "skipped", "Nicht konfiguriert", "source")

        # STEP 2: REGULAR REPLY
        logger.info("Schritt 2: Generiere reguläre Antwort...")
        if self.process_trace:
            self.process_trace.node(
                "llm",
                "LLM",
                "running",
                {"model": self.config.llm.model},
                "model",
            )
            for source_node in ("profile", "conversation", "okf", "memory", "web"):
                self.process_trace.edge(source_node, "llm", "Kontext", additional_context)
        skill_content = (
            skill_path.read_text(encoding="utf-8")
            if skill_path and skill_path.exists()
            else ""
        )
        if okf_bundle_path:
            okf_skill_path = Path("skills/SKILL_okfv02.md")
            if not okf_skill_path.exists():
                okf_skill_path = (
                    Path(__file__).parent.parent
                    / "skills"
                    / "SKILL_okfv02.md"
                )
            if okf_skill_path.exists():
                skill_content += "\n\n" + okf_skill_path.read_text(encoding="utf-8")
                logger.info(
                    f"OKF-E-Mail-Prüfskill für Klasse {email_class} geladen: {okf_skill_path}"
                )

        instructions_text = ""
        instructions_instruction = ""
        if instructions and instructions.strip():
            instructions_text = (
                f"\nBESONDERE HINWEISE / REGIEANWEISUNGEN DES NUTZERS:\n{instructions.strip()}\n"
            )
            instructions_instruction = (
                f"- Beachte unbedingt die folgenden Regieanweisungen/Hinweise des Nutzers bei der Formulierung der E-Mail:\n"
                f"  {instructions.strip()}\n"
            )

        reg_prompt = f"""Verfasse eine Antwort auf die folgende E-Mail auf {detected_language} basierend auf der PERSONA, dem SKILL und dem bisherigen Konversationskontext. Nutze die Anrede '{honorific}'.

PERSONA:
{persona_content}

SKILL:
{skill_content}

ZUSÄTZLICHER KONTEXT:
{additional_context}
{instructions_text}
ZUSAMMENFASSUNG DER BISHERIGEN KONVERSATION (ORDNER-ZUSAMMENFASSUNG):
{summary_content}

AKTUELLE E-MAIL:
{mail_content}

WICHTIGE ANWEISUNGEN:
- Beziehe dich bei der Formulierung der Antwort zwingend auf den bisherigen Konversationskontext aus der obigen Ordner-Zusammenfassung, um den roten Faden der Kommunikation beizubehalten.
- Nutze alle verfügbaren Wissensquellen. Bei Widersprüchen gilt: aktuelle amtliche Web-Quelle vor OKF-Artefakt vor ursprünglichem Memory-Chunk. Weise auf verbleibende Unsicherheiten hin und erfinde keine Regelungen.
- Der fertige E-Mail-Text darf weder Wissensquellen, Datenbanken, Retrieval, RAG, Memory-Chunks, interne Kontexte noch die technische Erstellung der Antwort erwähnen. Diese Informationen sind ausschließlich interne Arbeitsgrundlagen.
- Formuliere Unsicherheiten ausschließlich natürlich aus Sicht des Absenders, zum Beispiel: "Dazu liegen mir derzeit keine verlässlichen Informationen vor." Schreibe niemals, dass Angaben in Wissensquellen, im bereitgestellten Kontext oder in einer Datenbasis fehlen beziehungsweise nicht hinterlegt seien.
{instructions_instruction}- Formatiere die Antwort im folgenden Format:
ANHANG: [JA/NEIN]
BETREFF: [Passender Betreff]
TEXT:
[Der Antworttext]
"""
        try:
            content = self.agent.chat(
                messages=[{"role": "user", "content": reg_prompt}],
                system_prompt=system_prompt,
                sender_name=sender_name,
                sender_email=sender_email,
            )
            if self.process_trace:
                self.process_trace.node("llm", "LLM", "completed", {"prompt": reg_prompt, "response": content}, "model")
            should_attach = "ANHANG: JA" in content
            reply_subject = (
                content.split("BETREFF:", 1)[1].split("TEXT:", 1)[0].strip()
                if "BETREFF:" in content
                else ""
            )
            reply_text = (
                content.split("TEXT:", 1)[1].strip() if "TEXT:" in content else content
            )
            reply_text = self._ensure_external_reply_text(
                reply_text,
                detected_language,
                sender_name,
                sender_email,
            )
            return reply_subject, reply_text, should_attach
        except Exception as e:
            logger.error(f"Fehler in Schritt 2: {e}")
            return "", "Fehler bei der Generierung.", False


    def get_suggested_action(
        self, mail_path: Path, email_data: Dict, age_months: Optional[int] = None
    ) -> int:
        """Bestimmt die empfohlene Aktion für eine E-Mail.

        Args:
            mail_path (Path): Pfad zur E-Mail.
            email_data (Dict): Metadaten der E-Mail (muss "folder" und "needs_answer" enthalten).
            age_months (Optional[int]): Altersschwellenwert in Monaten.

        Returns:
            int: Index der empfohlenen Aktion (0-3).
        """
        # Bestimme das Datum der Mail
        try:
            mail_date = self.mail_parser.get_email_date(mail_path)
        except Exception:
            logger.debug(f"Datum konnte nicht gelesen werden: {mail_path}", exc_info=True)
            mail_date = datetime.min

        # Check if email is old
        is_old = False
        if age_months:
            cutoff = (datetime.now() - timedelta(days=age_months * 30)).replace(
                tzinfo=None
            )
            if mail_date.replace(tzinfo=None) < cutoff:
                is_old = True

        is_sent = email_data.get("folder") == "SentItems"
        needs_answer = email_data.get("needs_answer", True)

        if is_old or is_sent or not needs_answer:
            if is_old:
                reason = f"alt (> {age_months} Monate)"
            elif is_sent:
                reason = "im SentItems Ordner"
            else:
                reason = "bereits beantwortet"
            logger.info(
                f"E-Mail von {email_data.get('lastname', 'Unbekannt')} ist {reason}. Automatische Aktion: Archivieren."
            )
            return 1  # Index für "2) E-Mail nur archivieren."

        if self.use_action_classifier:
            return self.classify_action(
                mail_path, email_class=email_data.get("new_class", email_data.get("class"))
            )

        return 0  # Default: Antwort schreiben

    def process_all_emails(
        self, source_dir: Path, age_months: Optional[int] = None
    ) -> List[Dict]:
        """Verarbeitet alle sortierten E-Mails im Quellverzeichnis."""
        report_path = source_dir / "sorted_emails.md"
        emails = self.parse_report(report_path)
        logger.info(f"{len(emails)} sortierte E-Mails gefunden.")

        emails_to_process = []

        for email in emails:
            mail_path = Path(email["path"])
            identifier = mail_path.parent.parent
            email_files = list(identifier.rglob("*.msg")) + list(
                identifier.rglob("*.eml")
            )
            if not email_files:
                continue
            dated_emails = []
            for f in email_files:
                try:
                    dated_emails.append((self.mail_parser.get_email_date(f), f))
                except Exception:
                    logger.debug(f"Datum konnte nicht gelesen werden: {f}", exc_info=True)
                    dated_emails.append((datetime.min, f))
            dated_emails.sort(key=lambda x: x[0])
            latest_date, latest_mail = dated_emails[-1]
            # Individual email in SentItems never needs an answer
            if email.get("folder") == "SentItems":
                needs_answer = False
            else:
                needs_answer = (
                    "Inbox" in latest_mail.parts and "SentItems" not in latest_mail.parts
                )
            email.update(
                {
                    "latest_date": latest_date,
                    "latest_mail": latest_mail,
                    "dated_emails": dated_emails,
                    "identifier_path": identifier,
                    "needs_answer": needs_answer,
                }
            )
            emails_to_process.append(email)

        emails_to_process_path = source_dir / "emails_to_process.md"
        with open(emails_to_process_path, "w", encoding="utf-8") as f:
            f.write("# Zu beantwortende E-Mails\n\n| Student | Klasse | Semester |\n| :--- | :--- | :--- |\n")
            for email in emails_to_process:
                f.write(f"| {email['lastname']} | {email['class']} | {email['semester']} |\n")

        persona_path = Path("skills/SKILL_persona.md")
        apt_skill_path = Path("skills/SKILL_Appointment.md")

        for email in emails_to_process:
            latest_mail = email["latest_mail"]
            latest_date = email["latest_date"]

            # Calculate suggested action
            email["suggested_action"] = self.get_suggested_action(
                latest_mail, email, age_months=age_months
            )

            # Check if email is old for legacy report status
            is_old = False
            if age_months:
                cutoff = (datetime.now() - timedelta(days=age_months * 30)).replace(
                    tzinfo=None
                )
                if latest_date.replace(tzinfo=None) < cutoff:
                    is_old = True

            # Standard suggested action logic (already handled by get_suggested_action)
            # but we need to keep the background processing logic functional.

            if is_old:
                self.processed_results.append(
                    {
                        "lastname": email['lastname'],
                        "subject": latest_mail.stem,
                        "status": f"Übersprungen (> {age_months} Monate)",
                    }
                )
                continue

            if not email.get("needs_answer", True):
                self.processed_results.append(
                    {
                        "lastname": email['lastname'],
                        "subject": latest_mail.stem,
                        "status": "Bereits beantwortet (Übersprungen)",
                    }
                )
                continue

            # The drafting logic should ONLY run if use_action_classifier is False
            # or if it was intended to always run. Based on the user feedback, it seems
            # they want it back. But typically GUI mode shouldn't auto-draft everything.
            # However, I will restore it exactly as requested.

            if self.use_action_classifier:
                continue

            student_email = ""
            sender_name = ""
            try:
                with extract_msg.openMsg(str(latest_mail)) as msg:
                    student_email = msg.sender
                    sender_name = msg.senderName or email['lastname']
            except Exception:
                logger.warning(f"Absender konnte nicht aus {latest_mail} gelesen werden.", exc_info=True)

            person_profile = (
                self.profiler.get_profile(student_email) if student_email else None
            )
            user_profile = self.profiler.get_profile(self.config.user.emails[0])
            cc_list = []
            try:
                with extract_msg.openMsg(str(latest_mail)) as msg:
                    if msg.recipients:
                        for rec in msg.recipients:
                            rec_email = rec.email or rec.name
                            if (
                                rec_email
                                and all(
                                    e.lower() not in rec_email.lower()
                                    for e in self.config.user.emails
                                )
                                and rec_email.lower() != student_email.lower()
                            ):
                                cc_list.append(rec_email)
            except Exception:
                logger.debug("CC-Empfänger konnten nicht gelesen werden.", exc_info=True)

            skill_path = Path(f"skills/SKILL_{email['class']}.md")
            if not skill_path.exists():
                skill_path = (
                    Path(__file__).parent.parent
                    / "skills"
                    / f"SKILL_{email['class']}.md"
                )

            first_name = "Unknown"
            try:
                with extract_msg.openMsg(str(latest_mail)) as msg:
                    first_name = extract_firstname(msg.sender)
            except Exception:
                logger.warning(f"Vorname konnte nicht aus {latest_mail} gelesen werden.", exc_info=True)

            # Spracherkennung und Anrede-Präferenz
            mail_text = self.mail_parser.parse(latest_mail)
            detected_language = self._detect_language(mail_text)
            honorific = self._extract_honorific_preference(person_profile)

            user_full_name = self.config.user.name
            user_first_name = user_full_name.split()[0] if user_full_name else "Daniel"

            gender = self.profiler.get_gender(student_email, first_name) if student_email else self.summarizer.determine_gender(first_name)

            if honorific == "Du":
                salutation = f"Hallo {first_name}" if first_name != "Unknown" else "Hallo"
                signature = f"Viele Grüße,\n{user_first_name}"
            else:
                salutation = f"Guten Tag {gender} {email['lastname']}"
                signature = f"Viele Grüße,\n{user_full_name}"
            
            if detected_language == "English":
                if honorific == "Du":
                    salutation = f"Hi {first_name}" if first_name != "Unknown" else "Hi"
                    signature = f"Best regards,\n{user_first_name}"
                else:
                    salutation = f"Dear {gender} {email['lastname']}"
                    salutation = salutation.replace("Herr", "Mr.").replace("Frau", "Ms.")
                    signature = f"Best regards,\n{user_full_name}"
            add_ctx = f"Anrede: {salutation}\nAbschluss: {signature}\n"
            if user_profile:
                add_ctx += (
                    f"\nDein eigener Steckbrief (Nutzer des Tools):\n{user_profile}\n"
                )
            if person_profile:
                add_ctx += f"\nPersonen-Steckbrief (Student):\n{person_profile}\n"
            add_ctx += f"Studenten-E-Mail: {student_email}\n"

            if email["class"] == "PO-Wechsel":
                pdf_path = self.config.po_wechsel_pdf
                if pdf_path.exists():
                    add_ctx += f"\nDu kannst bei Bedarf Details aus der Datei '{pdf_path}' mittels des read_file Tools auslesen.\n"

            # Conversation summary is now delayed until execute_action/generate_reply
            summary_content = ""
            conv_content = ""

            reply_subject, reply, should_attach = self.generate_reply(
                latest_mail,
                summary_content,
                skill_path,
                conv_content,
                persona_path,
                add_ctx,
                apt_skill_path,
                sender_name,
                student_email,
                email_class=email["class"],
            )

            if reply_subject == "NO_REPLY_NEEDED":
                self.processed_results.append(
                    {
                        "lastname": email['lastname'],
                        "subject": latest_mail.stem,
                        "status": f"Keine Antwort erforderlich ({reply})",
                    }
                )
                continue

            if reply.startswith("APPOINTMENT_BOOKED"):
                apt_info = self.agent.last_appointment_info
                status = f"Termin gebucht ({apt_info['start_time']})"
                self.processed_results.append(
                    {
                        "lastname": email['lastname'],
                        "subject": latest_mail.stem,
                        "status": status,
                    }
                )
                continue

            if reply.startswith("APPOINTMENT_BOOKING_FAILED"):
                self.processed_results.append(
                    {
                        "lastname": email['lastname'],
                        "subject": latest_mail.stem,
                        "status": reply,
                    }
                )
                continue

            attachments = [latest_mail]
            if should_attach and email["class"] == "PO-Wechsel":
                pdf = self.config.po_wechsel_pdf
                if pdf.exists():
                    attachments.append(pdf)

            success = create_outlook_draft(
                reply_subject or latest_mail.stem,
                reply,
                recipient=student_email,
                cc=cc_list,
                attachments=attachments,
            )
            if success:
                res_status = "Outlook Entwurf (Work in Progress)"
            else:
                r_path = email["identifier_path"] / f"{latest_mail.stem}_reply.md"
                r_path.write_text(reply, encoding="utf-8")
                res_status = f"Datei: {r_path}"

            self.processed_results.append(
                {
                    "lastname": email['lastname'],
                    "subject": latest_mail.stem,
                    "status": res_status,
                }
            )

        if self.processed_results:
            self.write_processed_report(source_dir, self.processed_results)

        return emails_to_process

    def get_similarity_info(self, mail_path: Path, lastname: str) -> str:
        """Findet die ähnlichsten E-Mails desselben Studenten in den konfigurierten Pfaden.

        Args:
            mail_path: Pfad zur aktuellen E-Mail.
            lastname: Nachname des Studenten.

        Returns:
            str: Markdown-formatierte Information über die ähnlichste E-Mails.
        """
        try:
            # 1. Details der aktuellen Mail
            current_details = self.mail_parser.get_email_details(mail_path)
            current_subject = current_details.get("subject", "")
            if not current_subject:
                return "Kein Betreff in aktueller Mail gefunden."

            # 2. Alle relevanten Mails des Studenten in allen Klassen-Pfaden suchen
            all_mails = []
            seen_paths = set()

            for class_name, base_path_str in self.class_paths.items():
                base_path = Path(base_path_str)
                student_dir = find_student_folder(base_path, lastname)
                if student_dir:
                    for ext in ["*.msg", "*.eml"]:
                        for f in student_dir.rglob(ext):
                            resolved_f = f.resolve()
                            if (
                                resolved_f == mail_path.resolve()
                                or resolved_f in seen_paths
                            ):
                                continue
                            try:
                                date = self.mail_parser.get_email_date(f)
                                details = self.mail_parser.get_email_details(f)
                                if details.get("subject"):
                                    all_mails.append(
                                        {
                                            "path": f,
                                            "date": date,
                                            "subject": details.get("subject"),
                                        }
                                    )
                                    seen_paths.add(resolved_f)
                            except Exception:
                                logger.debug("Gesprächsdatei übersprungen.", exc_info=True)
                                continue

            if not all_mails:
                return "Keine anderen E-Mails des Studenten in den Archiv-Ordnern gefunden."

            # 3. Die 3 neuesten nehmen
            all_mails.sort(key=lambda x: x["date"], reverse=True)
            newest_mails = all_mails[:3]

            # 4. Embeddings und Similarity

            model_name = self.config.embeddings.model

            # Lazy load similarity model on controller using shared cache
            if not hasattr(self, "_similarity_model"):
                self._similarity_model = get_model(
                    model_name, offline=self.config.offline
                )

            subjects = [m["subject"] for m in newest_mails]

            curr_emb = self._similarity_model.encode([current_subject])
            other_embs = self._similarity_model.encode(subjects)
            
                        
            similarities = cosine_similarity(curr_emb, other_embs)[0]
            best_idx = int(np.argmax(similarities))
            best_score = float(similarities[best_idx])
            best_mail = newest_mails[best_idx]

            return (
                f"**Ähnlichste Mail (Top 3 neuere):** {best_mail['subject']}\n\n"
                f"**Pfad:** `{best_mail['path']}`\n\n"
                f"**Cosine Similarity:** {best_score:.4f}"
            )

        except Exception as e:
            logger.error(f"Fehler bei Similarity-Suche für {lastname}: {e}")
            return f"*Fehler bei Similarity-Suche: {str(e)}*"
