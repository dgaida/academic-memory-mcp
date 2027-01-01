"""Skript zum Erzeugen von E-Mail-Tag-Vorschlägen (.tags_suggestions.md) je Klasse."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import Optional

from academic_parser.mail_parser import MailParser

from mcp_university.config import get_config
from mcp_university.metadata.tag_store import EmailTagStore
from mcp_university.utils.email_tagger import (
    DEFAULT_MIN_KEEP_COUNT,
    DEFAULT_MONTHS_BACK,
    DEFAULT_TAGS_PER_EMAIL,
    DEFAULT_TARGET_TAG_COUNT,
    default_email_tags_db_path,
    generate_cluster_tag_suggestions,
    generate_tag_suggestions_for_class,
    load_class_paths,
)
from mcp_university.utils.llm_client_wrapper import LLMClientWrapper

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


def build_argument_parser() -> argparse.ArgumentParser:
    """Erstellt den CLI-Argumentparser für das Tag-Vorschlags-Skript.

    Returns:
        argparse.ArgumentParser: Konfigurierter Argumentparser.
    """
    parser = argparse.ArgumentParser(
        description=(
            "Analysiert E-Mails der letzten Monate je E-Mailklasse, speichert "
            "temporäre Tags in SQLite und erzeugt .tags_suggestions.md mit "
            "konsolidierten Tag-Vorschlägen samt Äquivalenzliste."
        )
    )
    parser.add_argument(
        "--class",
        dest="email_classes",
        action="append",
        help="Nur die angegebene E-Mailklasse verarbeiten (mehrfach nutzbar).",
    )
    parser.add_argument(
        "--months",
        type=int,
        default=DEFAULT_MONTHS_BACK,
        help=f"Rückwirkender Zeitraum in Monaten (Standard: {DEFAULT_MONTHS_BACK}).",
    )
    parser.add_argument(
        "--target-tags",
        type=int,
        default=DEFAULT_TARGET_TAG_COUNT,
        help=f"Anzahl der finalen Tag-Vorschläge je Klasse (Standard: {DEFAULT_TARGET_TAG_COUNT}).",
    )
    parser.add_argument(
        "--min-keep-count",
        type=int,
        default=DEFAULT_MIN_KEEP_COUNT,
        help=(
            "Häufigkeitsschwelle, ab der ein Tag zwingend erhalten bleibt "
            f"(Standard: {DEFAULT_MIN_KEEP_COUNT})."
        ),
    )
    parser.add_argument(
        "--tags-per-email",
        type=int,
        default=DEFAULT_TAGS_PER_EMAIL,
        help=f"Anzahl vorgeschlagener temporärer Tags pro Mail (Standard: {DEFAULT_TAGS_PER_EMAIL}).",
    )
    parser.add_argument(
        "--db-path",
        type=Path,
        default=None,
        help="Optionaler Pfad zur SQLite-Datenbank (Standard: data/metadata/email_tags.db).",
    )
    parser.add_argument(
        "--paths-config",
        type=Path,
        default=None,
        help="Optionaler Pfad zu classifier_paths.yaml.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simuliert den Durchlauf ohne Änderungen in Datenbank oder Dateien.",
    )
    parser.add_argument(
        "--skip-clusters",
        action="store_true",
        help="Erzeugt nur Klassen-Vorschläge und überspringt Cluster-Tags.",
    )
    parser.add_argument(
        "--clusters-only",
        action="store_true",
        help="Erzeugt nur Cluster-Tags aus vorhandenen Klassen-Vorschlägen.",
    )
    return parser


def run_tag_suggestions(
    email_classes: Optional[list[str]] = None,
    months: int = DEFAULT_MONTHS_BACK,
    target_tags: int = DEFAULT_TARGET_TAG_COUNT,
    min_keep_count: int = DEFAULT_MIN_KEEP_COUNT,
    tags_per_email: int = DEFAULT_TAGS_PER_EMAIL,
    db_path: Optional[Path] = None,
    paths_config: Optional[Path] = None,
    dry_run: bool = False,
    skip_clusters: bool = False,
    clusters_only: bool = False,
) -> list[dict]:
    """Führt die Tag-Vorschlagserstellung für alle ausgewählten E-Mailklassen aus.

    Args:
        email_classes: Optionale Liste einzuschränkender E-Mailklassen.
        months: Zeitraum in Monaten rückwirkend.
        target_tags: Gewünschte Anzahl konsolidierter finaler Tags.
        min_keep_count: Schwellwert für Pflicht-Tags.
        tags_per_email: Anzahl temporärer Tags pro E-Mail.
        db_path: Optionaler Datenbankpfad.
        paths_config: Optionaler Pfad zu ``classifier_paths.yaml``.
        dry_run: Wenn ``True``, keine Schreibzugriffe.
        skip_clusters: Überspringt die Cluster-Konsolidierung.
        clusters_only: Überspringt die Erzeugung der Klassen-Vorschläge.

    Returns:
        Liste der Ergebnis-Dictionaries je verarbeiteter E-Mailklasse.
    """
    config = get_config()
    class_paths = load_class_paths(paths_config)
    requested: set[str] = set()
    if email_classes:
        requested = {name.strip() for name in email_classes if name.strip()}
    selected_class_paths = {
        name: path for name, path in class_paths.items() if not requested or name in requested
    }

    if not selected_class_paths and not clusters_only:
        logger.warning("Keine passenden E-Mailklassen gefunden.")
        return []

    resolved_db_path = db_path or default_email_tags_db_path()
    tag_store = EmailTagStore(resolved_db_path)
    mail_parser = MailParser()
    llm_client = LLMClientWrapper(
        provider="ollama",
        model=config.llm.model,
        base_url=config.llm.base_url,
    )

    results: list[dict] = []
    for email_class, class_dir in selected_class_paths.items() if not clusters_only else []:
        if not class_dir.is_dir():
            logger.warning("Ordner für Klasse '%s' existiert nicht: %s", email_class, class_dir)
            continue
        logger.info("Starte Tag-Vorschläge für E-Mailklasse '%s' (%s)...", email_class, class_dir)
        result = generate_tag_suggestions_for_class(
            email_class=email_class,
            class_dir=class_dir,
            mail_parser=mail_parser,
            llm_client=llm_client,
            tag_store=tag_store,
            months=months,
            target_tag_count=target_tags,
            min_keep_count=min_keep_count,
            tags_per_email=tags_per_email,
            dry_run=dry_run,
        )
        results.append(result)

    if not skip_clusters and not dry_run:
        clusters_path = config.data_dir / "cache" / "email_class_clusters.json"
        if clusters_path.is_file():
            cluster_payload = json.loads(clusters_path.read_text(encoding="utf-8"))
            for cluster in cluster_payload.get("clusters", []):
                cluster_name = str(cluster.get("name", "")).strip()
                cluster_classes = [str(item) for item in cluster.get("classes", [])]
                if not cluster_name or (requested and not requested.intersection(cluster_classes)):
                    continue
                results.append(
                    generate_cluster_tag_suggestions(
                        cluster_name=cluster_name,
                        email_classes=cluster_classes,
                        class_paths=class_paths,
                        llm_client=llm_client,
                        tag_store=tag_store,
                        cache_dir=config.data_dir / "cache",
                        target_tag_count=target_tags,
                    )
                )
        else:
            logger.warning("Clusterdefinition nicht gefunden: %s", clusters_path)

    return results


def main() -> None:
    """CLI-Einstiegspunkt für die Erstellung von E-Mail-Tag-Vorschlägen."""
    args = build_argument_parser().parse_args()
    results = run_tag_suggestions(
        email_classes=args.email_classes,
        months=args.months,
        target_tags=args.target_tags,
        min_keep_count=args.min_keep_count,
        tags_per_email=args.tags_per_email,
        db_path=args.db_path,
        paths_config=args.paths_config,
        dry_run=args.dry_run,
        skip_clusters=args.skip_clusters,
        clusters_only=args.clusters_only,
    )
    logger.info("Tag-Vorschlags-Lauf abgeschlossen (%d Klassen verarbeitet).", len(results))


if __name__ == "__main__":
    main()
