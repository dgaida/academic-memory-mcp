"""Skript zum Anwenden der vom Nutzer freigegebenen E-Mail-Tags."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import Optional

from mcp_university.metadata.tag_store import EmailTagStore
from mcp_university.utils.email_tagger import (
    apply_approved_tags_for_class,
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
            "Liest die vom Nutzer in .tags_suggestions.md freigegebenen Tags ([x]) "
            "und überschreibt die temporären Tags der E-Mails in der SQLite-Datenbank "
            "anhand der Äquivalenzliste mit den finalen Tags."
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
    if email_classes:
        requested = {name.strip() for name in email_classes if name.strip()}
        class_paths = {
            name: path for name, path in class_paths.items() if name in requested
        }

    if not class_paths:
        logger.warning("Keine passenden E-Mailklassen gefunden.")
        return []

    resolved_db_path = db_path or default_email_tags_db_path()
    tag_store = EmailTagStore(resolved_db_path)

    results: list[dict] = []
    for email_class, class_dir in class_paths.items():
        if not class_dir.is_dir():
            logger.warning("Ordner für Klasse '%s' existiert nicht: %s", email_class, class_dir)
            continue
        result = apply_approved_tags_for_class(
            email_class=email_class,
            class_dir=class_dir,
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
