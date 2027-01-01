"""Skript zum Anwenden der vom Nutzer freigegebenen E-Mail-Tags."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import Optional

from mcp_university.config import get_config
from mcp_university.metadata.tag_store import EmailTagStore
from mcp_university.utils.email_tagger import (
    apply_approved_tags_for_cluster,
    cluster_tags_suggestions_path,
    default_email_tags_db_path,
    load_class_paths,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


def build_argument_parser() -> argparse.ArgumentParser:
    """Erstellt den CLI-Argumentparser für das Anwenden freigegebener Tags.

    Returns:
        argparse.ArgumentParser: Konfigurierter Argumentparser.
    """
    parser = argparse.ArgumentParser(
        description=(
            "Liest die vom Nutzer in den Cluster-.tags_suggestions.md freigegebenen "
            "Tags ([x]) und ersetzt damit die temporären E-Mail-Tags."
        )
    )
    parser.add_argument(
        "--class",
        dest="email_classes",
        action="append",
        help="Nur die angegebene E-Mailklasse verarbeiten (mehrfach nutzbar).",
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
        help="Zeigt nur an, welche Änderungen vorgenommen würden.",
    )
    return parser


def run_apply_approved_tags(
    email_classes: Optional[list[str]] = None,
    db_path: Optional[Path] = None,
    paths_config: Optional[Path] = None,
    dry_run: bool = False,
) -> list[dict]:
    """Wendet freigegebene Tags auf alle ausgewählten E-Mailklassen an.

    Args:
        email_classes: Optionale Liste einzuschränkender E-Mailklassen.
        db_path: Optionaler Datenbankpfad.
        paths_config: Optionaler Pfad zu ``classifier_paths.yaml``.
        dry_run: Wenn ``True``, keine Änderungen in der Datenbank.

    Returns:
        Liste der Ergebnis-Dictionaries je E-Mailklasse.
    """
    class_paths = load_class_paths(paths_config)

    resolved_db_path = db_path or default_email_tags_db_path()
    tag_store = EmailTagStore(resolved_db_path)

    clusters_path = get_config().data_dir / "cache" / "email_class_clusters.json"
    if not clusters_path.is_file():
        logger.warning("Clusterdefinition nicht gefunden: %s", clusters_path)
        return []
    requested = {name.strip() for name in email_classes or [] if name.strip()}
    clusters = json.loads(clusters_path.read_text(encoding="utf-8")).get("clusters", [])
    results: list[dict] = []
    for cluster in clusters:
        cluster_name = str(cluster.get("name", "Divers"))
        cluster_classes = [name for name in cluster.get("classes", []) if name in class_paths]
        if requested and not requested.intersection(cluster_classes):
            continue
        suggestions_path = cluster_tags_suggestions_path(
            cluster_name,
            clusters_path.parent,
        )
        result = apply_approved_tags_for_cluster(
            cluster_name=cluster_name,
            email_classes=cluster_classes,
            suggestions_path=suggestions_path,
            tag_store=tag_store,
            dry_run=dry_run,
        )
        results.append(result)

    return results


def main() -> None:
    """CLI-Einstiegspunkt für das finale Labeln von E-Mails."""
    args = build_argument_parser().parse_args()
    results = run_apply_approved_tags(
        email_classes=args.email_classes,
        db_path=args.db_path,
        paths_config=args.paths_config,
        dry_run=args.dry_run,
    )
    applied_classes = sum(1 for item in results if item.get("status") == "applied")
    updated_emails = sum(int(item.get("emails_updated", 0)) for item in results)
    logger.info(
        "Fertig: %d von %d Klassen angewendet, %d E-Mails final getaggt.",
        applied_classes,
        len(results),
        updated_emails,
    )


if __name__ == "__main__":
    main()
