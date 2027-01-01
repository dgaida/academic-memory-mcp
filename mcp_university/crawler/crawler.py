"""Crawler zur Überwachung von Ordnern und Indexierung von Dateien."""
import os
import logging
import hashlib
import json
import re
import subprocess
import yaml
from pathlib import Path
from datetime import datetime, timedelta, timezone
from typing import Tuple, Optional, List, Dict, Any
from ..config import Config
from ..metadata.store import MetadataStore
from academic_parser.factory import ParserFactory
from ..summarizer.engine import Summarizer
from ..retrieval.index import SearchIndex
from mcp_university.utils.email_tagger import TAGS_SUGGESTIONS_FILENAME

from .todos_overview import TODOS_OVERVIEW_FILENAME

logger = logging.getLogger(__name__)

class Crawler:
    """Überwacht konfigurierte Ordner und indexiert neue oder geänderte Dateien."""

    def __init__(self, config: Config, store: MetadataStore, academic_parser: ParserFactory, summarizer: Summarizer, index: SearchIndex) -> None:
        """Initialisiert den Crawler.

        Args:
            config (Config): Systemkonfiguration.
            store (MetadataStore): Metadaten-Speicher.
            academic_parser (ParserFactory): Parser-Fabrik.
            summarizer (Summarizer): Engine für Zusammenfassungen.
            index (SearchIndex): Suchindex.
        """
        self.config = config
        self.store = store
        self.academic_parser = academic_parser
        self.summarizer = summarizer
        self.index = index
        self.use_shell = os.name == 'nt'

    def crawl(self) -> None:
        """Startet einen vollständigen Scan aller konfigurierten Ordner."""
        logger.info("Starting full crawl...")
        for folder_path in self.config.folders.folders:
            path = Path(folder_path)
            if path.exists() and path.is_dir():
                logger.info(f"Processing root folder: {path}")
                # qmd integration (with Windows fix)
                coll_name = path.name
                exts = [ext.lstrip('.') for ext in self.config.folders.supported_extensions]
                mask = f"**/*.{{{','.join(exts)}}}"

                logger.debug(f"Syncing qmd collection '{coll_name}' for {path}")
                try:
                    subprocess.run([
                        "qmd", "collection", "add", str(path),
                        "--name", coll_name,
                        "--mask", mask
                    ], capture_output=True, shell=self.use_shell)
                except Exception as e:
                    logger.debug(f"qmd collection add skipped or failed: {e}")

                self._process_directory(path)
            else:
                logger.warning(f"Configured folder does not exist or is not a directory: {folder_path}")

        logger.info("Updating qmd index...")
        try:
            subprocess.run(["qmd", "update"], capture_output=True, shell=self.use_shell)
        except Exception as e:
            logger.debug(f"qmd update skipped or failed: {e}")

        logger.info("Crawl completed.")

    def _process_directory(self, dir_path: Path, parent_id: Optional[int] = None, relative_path: Optional[Path] = None) -> Tuple[Optional[str], bool]:
        """Verarbeitet einen Ordner rekursiv.

        Args:
            dir_path (Path): Pfad zum Ordner.
            parent_id (Optional[int]): ID des übergeordneten Ordners in der DB.
            relative_path (Optional[Path]): Relativer Pfad zum Wurzelverzeichnis.

        Returns:
            Tuple[Optional[str], bool]: (Zusammenfassung des Ordners, Wurde etwas geändert?)
        """
        if relative_path is None:
            relative_path = Path(dir_path.name)
        logger.info(f"Scanning directory: {dir_path} (relative: {relative_path})")
        folder_id = self.store.upsert_folder(str(dir_path), parent_id)

        db_files = self.store.get_folder_files(folder_id)
        current_files = set()
        any_changed = False
        item_summaries = []

        # Beide Mailrichtungen werden auf Studentenebene immer gemeinsam geprüft,
        # bevor über die Art der zu erzeugenden Summary entschieden wird.
        subdirs = [d.name for d in os.scandir(dir_path) if d.is_dir()]
        conv_summary = None
        conv_changed = False
        if self._is_student_email_directory(dir_path, subdirs):
            files_by_direction = self._collect_student_email_files_by_direction(dir_path)
            inbox_files = files_by_direction["Inbox"]
            sent_files = files_by_direction["SentItems"]
            logger.info(
                "Gemeinsame Mailprüfung für %s abgeschlossen: Inbox=%d, SentItems=%d.",
                dir_path,
                len(inbox_files),
                len(sent_files),
            )
            if inbox_files and sent_files:
                logger.info("Erzeuge kombinierte .emails_summary.md für %s.", dir_path)
                conv_summary, conv_changed = self._process_email_conversation(
                    dir_path,
                    folder_id,
                    relative_path,
                    inbox_files + sent_files,
                )
            elif inbox_files:
                logger.info("Keine realen oder virtuellen SentItems-Mails gefunden; erzeuge .Inbox_summary.md.")
                conv_summary, conv_changed = self._process_direction_summary(
                    dir_path, "Inbox", inbox_files, relative_path
                )
            elif sent_files:
                logger.info("Keine realen oder virtuellen Inbox-Mails gefunden; erzeuge .SentItems_summary.md.")
                conv_summary, conv_changed = self._process_direction_summary(
                    dir_path, "SentItems", sent_files, relative_path
                )
            if conv_summary:
                item_summaries.append(conv_summary)
            if conv_changed:
                any_changed = True

        for entry in os.scandir(dir_path):
            entry_path = Path(entry.path)
            if entry.is_dir():
                if entry.name in self.config.folders.exclude_patterns:
                    logger.debug(f"Skipping excluded directory: {entry.name}")
                    continue

                # Ein OKF-Bundle neben dem Memory-Ordner gehört zur E-Mailklasse,
                # wird aber nicht als eigener Ordner zusammengefasst.
                if self._is_email_class_okf_directory(dir_path, entry.name):
                    logger.info(
                        f"Skipping OKF directory in email class root: {entry_path}"
                    )
                    continue

                # Mail-Unterordner wurden bereits gemeinsam auf Studentenebene
                # einschließlich virtueller Train-/Testmails verarbeitet.
                if entry.name in {"Inbox", "SentItems"} and conv_summary is not None:
                    continue

                sub_summary, sub_changed = self._process_directory(entry_path, folder_id, relative_path / entry_path.name)
                if sub_summary:
                    item_summaries.append(sub_summary)
                if sub_changed:
                    any_changed = True
            elif entry.is_file():
                suffix = entry_path.suffix.lower()
                if suffix not in self.config.folders.supported_extensions:
                    continue
                if entry.name.casefold() == TODOS_OVERVIEW_FILENAME.casefold():
                    continue
                if entry.name.casefold() == TAGS_SUGGESTIONS_FILENAME.casefold():
                    continue
                if entry.name.startswith(".") and entry.name.endswith("_summary.md"):
                    continue

                current_files.add(str(entry_path))

                file_summary, file_changed = self._process_file(entry_path, folder_id)
                if file_summary:
                    item_summaries.append(file_summary)
                if file_changed:
                    any_changed = True

        # Inbox-/SentItems-Zusammenfassungen müssen dieselben aktuellen Mails
        # aus Train/Test berücksichtigen wie die Konversationszusammenfassung.
        if dir_path.name in {"Inbox", "SentItems"} and dir_path.parent.is_dir():
            external_summaries = self._collect_dataset_email_summaries(dir_path.parent, dir_path.name)
            if external_summaries:
                item_summaries.extend(external_summaries)
                any_changed = True

        # Handle deleted files
        for db_file in db_files:
            # db_file: (id, path, hash, mtime, type, last_indexed, folder_id)
            if db_file[1] not in current_files:
                logger.info(f"File {db_file[1]} deleted. Removing from database.")
                self.store.delete_file(db_file[0])
                any_changed = True

        existing_folder_summary = self.store.get_summary("folder", folder_id)
        summary_path = self._get_summary_path(dir_path, parent_id)

        # Leere E-Mail-Klassen-Wurzelordner über Train-/Testdaten zusammenfassen,
        # sofern noch keine parallele ._summary.md existiert.
        if (
            parent_id is None
            and not item_summaries
            and not self._find_existing_summary_file(dir_path, parent_id)
        ):
            dataset_summaries = self._collect_empty_class_dataset_summaries(dir_path)
            if dataset_summaries:
                item_summaries.extend(dataset_summaries)
                any_changed = True

        folder_summary = None
        if item_summaries:
            if any_changed or not existing_folder_summary or not summary_path.exists():
                logger.info(f"Generating folder summary for: {relative_path}")
                owner_name = self._get_owner_name()
                if owner_name:
                    folder_summary = self.summarizer.summarize_folder(
                        str(relative_path), item_summaries, owner_name=owner_name
                    )
                else:
                    folder_summary = self.summarizer.summarize_folder(str(relative_path), item_summaries)

                if not folder_summary:
                    logger.error(f"Failed to generate folder summary for: {relative_path}. Retrying with enhanced logging and debug files...")

                    # Enhanced debugging: Write items to debug files
                    items_debug_path = dir_path / ".folder_summary_items_debug.txt"
                    combined_debug_path = dir_path / ".folder_summary_combined_debug.txt"

                    combined_content = "\n-----ITEM-BOUNDARY-----\n".join(item_summaries)

                    try:
                        items_debug_path.write_text("\n\n".join(item_summaries), encoding="utf-8")
                        combined_debug_path.write_text(combined_content, encoding="utf-8")
                        logger.info(f"Debug files written to: {dir_path}")
                    except Exception as e:
                        logger.warning(f"Failed to write debug files: {e}")

                    logger.info(f"Folder summary debug info: {len(item_summaries)} items, total length: {len(combined_content)} chars")

                    # Retry
                    owner_name = self._get_owner_name()
                if owner_name:
                    folder_summary = self.summarizer.summarize_folder(
                        str(relative_path), item_summaries, owner_name=owner_name
                    )
                else:
                    folder_summary = self.summarizer.summarize_folder(str(relative_path), item_summaries)

                if folder_summary:
                    self.store.add_summary("folder", folder_id, folder_summary)
                    self.store.update_folder_summarized(folder_id)
                    self._save_summary_to_file(dir_path, folder_summary, parent_id)
                    any_changed = True # Folder summary itself changed
                else:
                    logger.error(f"Final failure to generate folder summary for: {relative_path} after retry.")
            else:
                logger.info(f"Folder {dir_path.name} unchanged. Skipping re-summarization.")
                folder_summary = existing_folder_summary

        return folder_summary, any_changed

    def _process_email_conversation(
        self,
        dir_path: Path,
        folder_id: int,
        relative_path: Path,
        email_files: Optional[List[Path]] = None,
    ) -> Tuple[Optional[str], bool]:
        """Verarbeitet eine E-Mail-Konversation aus Archiv-, Trainings- und Testdaten.

        Args:
            dir_path (Path): Studentenordner mit Inbox und SentItems.
            folder_id (int): Datenbank-ID des Studentenordners.
            relative_path (Path): Relativer Pfad für die LLM-Zusammenfassung.
            email_files (Optional[List[Path]]): Bereits gemeinsam ermittelte reale und virtuelle Mails.

        Returns:
            Tuple[Optional[str], bool]: Zusammenfassung und Änderungsstatus.
        """
        email_files = email_files or self._collect_conversation_files(dir_path)
        inbox_path = dir_path / "Inbox"
        sent_path = dir_path / "SentItems"

        if not email_files:
            return None, False

        # Calculate a combined hash of all emails to detect changes
        email_files.sort()
        combined_data = ""
        for f in email_files:
            path_marker = f.name if f.parent in {inbox_path, sent_path} else str(f.resolve())
            combined_data += f"{path_marker}:{f.stat().st_mtime}:{f.stat().st_size}|"
        combined_hash = hashlib.sha256(combined_data.encode()).hexdigest()

        summary_file_path = dir_path / ".emails_summary.md"

        db_folder = self.store._get_connection().execute("SELECT identity_json FROM folders WHERE id=?", (folder_id,)).fetchone()

        if db_folder and db_folder[0] == combined_hash and summary_file_path.exists():
            logger.info(f"Email conversation in {dir_path.name} unchanged.")
            return summary_file_path.read_text(encoding="utf-8"), False

        logger.info(f"Processing {len(email_files)} emails for grouped conversation summary in {dir_path.name}")

        user_email = self.config.user.email.lower()

        # Group emails by counterpart
        groups: Dict[str, List[Dict[str, Any]]] = {}

        for f in email_files:
            details = self.academic_parser.mail_parser.get_email_details(f)
            details["file_path"] = f

            counterparts = []
            if "Inbox" in str(f.parent):
                # Counterpart is the sender
                if details["from_email"] and details["from_email"] != user_email:
                    counterparts.append(details["from_email"])
                elif details["from_name"]:
                    counterparts.append(details["from_name"])
            else:
                # Counterpart is the recipient (To, Cc)
                for rec in details["to"] + details["cc"]:
                    if rec["email"] and rec["email"] != user_email:
                        counterparts.append(rec["email"])
                    elif rec["name"]:
                        counterparts.append(rec["name"])

            if not counterparts:
                counterparts = ["Unbekannt"]

            for cp in set(counterparts):
                if cp not in groups:
                    groups[cp] = []
                groups[cp].append(details)

        all_summaries = []
        for cp, mails in groups.items():
            # Sort mails newest to oldest
            mails.sort(key=lambda x: x['date'], reverse=True)

            # Log for testing/visibility
            logger.info(f'Order of emails for conversation with {cp}:')
            for m in mails:
                logger.info(f"  - {m['file_path'].name}")

            conversation_content = ''
            if self.config.folders.summarize_emails_individually:
                email_summaries = []
                for m in mails:
                    content_parsed = self.academic_parser.mail_parser.parse(m['file_path'])
                    if content_parsed:
                        summary = self.summarizer.summarize_file(m['file_path'].name, content_parsed)
                        if summary:
                            email_summaries.append(f"--- EMAIL VOM {m['date']} ({m['file_path'].name}) ---\n{summary}")
                conversation_content = '\n\n'.join(email_summaries)
            else:
                for m in mails:
                    parsed = self.academic_parser.mail_parser.parse(m['file_path'])
                    if parsed:
                        conversation_content += f"\n--- EMAIL VOM {m['date']} ({m['file_path'].name}) ---\n{parsed}\n"

            owner_name = self._get_owner_name()
            if owner_name:
                summary = self.summarizer.summarize_email_conversation(
                    f"{relative_path}: Konversation mit {cp}",
                    conversation_content,
                    owner_name=owner_name,
                )
            else:
                summary = self.summarizer.summarize_email_conversation(
                    f"{relative_path}: Konversation mit {cp}", conversation_content
                )
            if summary:
                all_summaries.append(summary)
        if all_summaries:
            combined_summary = "\n\n---\n\n".join(all_summaries)

            # Store hash in identity_json
            with self.store._get_connection() as conn:
                conn.execute("UPDATE folders SET identity_json = ? WHERE id = ?", (combined_hash, folder_id))
                conn.commit()

            # Save to file
            try:
                summary_file_path.write_text(combined_summary, encoding="utf-8")
                for obsolete_path in (
                    dir_path / ".Inbox_summary.md",
                    dir_path / ".SentItems_summary.md",
                ):
                    if obsolete_path.exists():
                        obsolete_path.unlink()
            except Exception as e:
                logger.error(f"Failed to save email summary for {dir_path.name}: {e}")

            # Index the summary
            self.index.add_document(str(summary_file_path), combined_summary, {
                "path": str(summary_file_path),
                "folder": str(dir_path),
                "filename": ".emails_summary.md",
                "type": ".md",
                "is_conversation_summary": "true"
            })

            return combined_summary, True

        return None, False

    def _process_direction_summary(
        self,
        student_dir: Path,
        folder_name: str,
        email_files: List[Path],
        relative_path: Path,
    ) -> Tuple[Optional[str], bool]:
        """Erzeugt eine Richtungssummary erst nach gemeinsamer Richtungsprüfung.

        Args:
            student_dir (Path): Studentenordner.
            folder_name (str): ``Inbox`` oder ``SentItems``.
            email_files (List[Path]): Reale und virtuelle Mails dieser Richtung.
            relative_path (Path): Relativer Studentenpfad.

        Returns:
            Tuple[Optional[str], bool]: Summary und Änderungsstatus.
        """
        contents: list[str] = []
        for file_path in email_files:
            parsed = self.academic_parser.mail_parser.parse(file_path)
            if parsed:
                mail_date = ""
                try:
                    details = self.academic_parser.mail_parser.get_email_details(file_path)
                    if isinstance(details, dict) and details.get("date"):
                        mail_date = str(details["date"])
                except (OSError, TypeError, ValueError) as exc:
                    logger.debug(
                        "Maildatum für Richtungssummary konnte nicht gelesen werden: %s (%s)",
                        file_path,
                        exc,
                    )
                if mail_date:
                    contents.append(f"--- EMAIL VOM {mail_date} ({file_path.name}) ---\n{parsed}")
                else:
                    contents.append(f"--- EMAIL ({file_path.name}) ---\n{parsed}")
        if not contents:
            return None, False
        owner_name = self._get_owner_name()
        if owner_name:
            summary = self.summarizer.summarize_email_conversation(
                f"{relative_path}: {folder_name}",
                "\n\n".join(contents),
                owner_name=owner_name,
            )
        else:
            summary = self.summarizer.summarize_email_conversation(
                f"{relative_path}: {folder_name}",
                "\n\n".join(contents),
            )
        if not summary:
            return None, False
        summary_path = student_dir / f".{folder_name}_summary.md"
        summary_path.write_text(summary, encoding="utf-8")
        other_paths = {
            student_dir / ".emails_summary.md",
            student_dir / (".SentItems_summary.md" if folder_name == "Inbox" else ".Inbox_summary.md"),
        }
        for obsolete_path in other_paths:
            if obsolete_path.exists():
                obsolete_path.unlink()
        self.index.add_document(
            str(summary_path),
            summary,
            {
                "path": str(summary_path),
                "folder": str(student_dir),
                "filename": summary_path.name,
                "type": ".md",
                "is_conversation_summary": "true",
            },
        )
        return summary, True

    def _collect_student_email_files_by_direction(self, student_dir: Path) -> dict[str, List[Path]]:
        """Sammelt reale und virtuelle Mails beider Richtungen gemeinsam.

        Args:
            student_dir (Path): Studentenordner.

        Returns:
            dict[str, List[Path]]: Mails für Inbox und SentItems.
        """
        result: dict[str, List[Path]] = {}
        for folder_name in ("Inbox", "SentItems"):
            files: dict[str, Path] = {}
            for file_path in self._recent_email_files(
                student_dir / folder_name,
                apply_age_limit=False,
            ):
                files[str(file_path.resolve()).lower()] = file_path
            for file_path in self._find_dataset_email_files_for_student(student_dir, folder_name):
                files[str(file_path.resolve()).lower()] = file_path
            result[folder_name] = sorted(files.values(), key=lambda item: str(item).lower())
        return result

    def _collect_conversation_files(self, student_dir: Path) -> List[Path]:
        """Sammelt Mails aus dem Studentenordner sowie passenden Train-/Testordnern.

        Args:
            student_dir (Path): Primärer Studentenordner.

        Returns:
            List[Path]: Eindeutige E-Mail-Dateien in stabiler Reihenfolge.
        """
        locations = [student_dir / "Inbox", student_dir / "SentItems"]
        dataset_files = self._find_dataset_email_files_for_student(student_dir)
        logger.info(
            "Suche nach passenden Mails in Train/Testordnern für %s: %d passende Mails gefunden und berücksichtigt.",
            student_dir,
            len(dataset_files),
        )

        result: dict[str, Path] = {}
        for location in locations:
            for file_path in self._recent_email_files(location, apply_age_limit=False):
                result[str(file_path.resolve()).lower()] = file_path
        for file_path in dataset_files:
            result[str(file_path.resolve()).lower()] = file_path
        return sorted(result.values(), key=lambda item: str(item).lower())

    def _collect_dataset_email_summaries(self, student_dir: Path, folder_name: str) -> List[str]:
        """Erzeugt Einzelsummaries aktueller Train-/Testmails für einen Mailordner.

        Args:
            student_dir (Path): Primärer Studentenordner.
            folder_name (str): ``Inbox`` oder ``SentItems``.

        Returns:
            List[str]: Zusammenfassungen der berücksichtigten Dataset-Mails.
        """
        dataset_files = self._find_dataset_email_files(student_dir, folder_name)
        summaries: list[str] = []
        for file_path in dataset_files:
            content = self.academic_parser.mail_parser.parse(file_path)
            if content:
                summary = self.summarizer.summarize_file(file_path.name, content)
                if summary:
                    summaries.append(f"--- DATASET-MAIL ({file_path.name}) ---\n{summary}")
        return summaries

    def _find_dataset_email_files(self, student_dir: Path, folder_name: str) -> List[Path]:
        """Findet höchstens ein Jahr alte passende Train-/Testmails.

        Args:
            student_dir (Path): Primärer Studentenordner.
            folder_name (str): ``Inbox`` oder ``SentItems``.

        Returns:
            List[Path]: Eindeutige, aktuelle Dataset-Mails.
        """
        files = {
            str(file_path.resolve()).lower(): file_path
            for file_path in self._find_dataset_email_files_for_student(student_dir, folder_name)
        }
        logger.info(
            "Suche nach passenden Mails in Train/Testordnern für %s/%s: %d passende Mails gefunden und berücksichtigt.",
            student_dir,
            folder_name,
            len(files),
        )
        return sorted(files.values(), key=lambda item: str(item).lower())

    def _find_dataset_email_files_for_student(
        self, student_dir: Path, only_folder: Optional[str] = None
    ) -> List[Path]:
        """Findet Dataset-Mails anhand der tatsächlichen Mailadressen.

        Args:
            student_dir (Path): Primärer Studentenordner.
            only_folder (Optional[str]): Optional nur ``Inbox`` oder ``SentItems``.

        Returns:
            List[Path]: Eindeutige, aktuelle passende Dataset-Mails.
        """
        class_name = self._find_class_name(student_dir)
        if not class_name:
            logger.warning("Keine Emailklasse für Studentenordner gefunden: %s", student_dir)
            return []
        counterpart_addresses = self._collect_student_addresses(student_dir)
        if not counterpart_addresses:
            logger.info("Keine Mailadressen im Archiv für %s gefunden.", student_dir)
            return []

        files: dict[str, Path] = {}
        for dataset_root in self._load_train_test_roots():
            class_root = dataset_root / class_name
            if not class_root.is_dir():
                continue
            folder_names = [only_folder] if only_folder else ["Inbox", "SentItems"]
            for folder_name in folder_names:
                index = self._load_or_build_dataset_address_index(class_root, folder_name)
                for address in counterpart_addresses:
                    matching_paths = index.get(address, [])
                    if not matching_paths and address in self._student_name_address_keys(student_dir.name):
                        matching_paths = self._index_paths_matching_name(index, address)
                    for raw_path in matching_paths:
                        file_path = Path(raw_path)
                        if file_path.exists():
                            files[str(file_path.resolve()).lower()] = file_path
        return sorted(files.values(), key=lambda item: str(item).lower())

    @staticmethod
    def _index_paths_matching_name(index: dict[str, list[str]], name_key: str) -> list[str]:
        """Findet Indexdateien, deren Adress-Lokalteil einen Namensschlüssel enthält.

        Args:
            index (dict[str, list[str]]): Adressindex.
            name_key (str): Normalisierter Namensbestandteil.

        Returns:
            list[str]: Eindeutige passende Dateipfade.
        """
        paths: set[str] = set()
        for address, address_paths in index.items():
            local_part = address.split("@", 1)[0]
            if name_key in re.split(r"[^a-z0-9]+", local_part):
                paths.update(address_paths)
        return sorted(paths)

    def _collect_student_addresses(self, student_dir: Path) -> set[str]:
        """Ermittelt Gegenüberadressen aus Inbox und SentItems des Studenten.

        Args:
            student_dir (Path): Primärer Studentenordner.

        Returns:
            set[str]: Normalisierte Mailadressen der Kommunikationspartner.
        """
        addresses: set[str] = set()
        user_email = str(getattr(getattr(self.config, "user", None), "email", "") or "").casefold()
        for folder_name in ("Inbox", "SentItems"):
            for file_path in self._recent_email_files(student_dir / folder_name, apply_age_limit=False):
                try:
                    details = self.academic_parser.mail_parser.get_email_details(file_path) or {}
                    if folder_name == "Inbox":
                        values = [details.get("from_email", "")]
                    else:
                        values = [item.get("email", "") for item in details.get("to", [])]
                        values.extend(item.get("email", "") for item in details.get("cc", []))
                    addresses.update(
                        value.casefold().strip()
                        for value in values
                        if isinstance(value, str) and value.strip() and value.casefold().strip() != user_email
                    )
                except (OSError, TypeError, ValueError) as exc:
                    logger.debug("Archivadresse konnte nicht gelesen werden: %s (%s)", file_path, exc)
        if not addresses:
            addresses.update(self._student_name_address_keys(student_dir.name))
        return addresses

    @staticmethod
    def _student_name_address_keys(student_name: str) -> set[str]:
        """Erzeugt Fallback-Suchschlüssel aus einem Studentenordnernamen.

        Args:
            student_name (str): Name des Studentenordners.

        Returns:
            set[str]: Normalisierte Namensbestandteile.
        """
        normalized = re.sub(r"[^a-z0-9]+", " ", student_name.casefold())
        return {part for part in normalized.split() if len(part) >= 3}

    @staticmethod
    def _is_student_email_directory(dir_path: Path, subdirs: list[str]) -> bool:
        """Prüft, ob ein Ordner als Studentenordner verarbeitet werden soll.

        Args:
            dir_path (Path): Zu prüfender Ordner.
            subdirs (list[str]): Unterordner des Ordners.

        Returns:
            bool: True, wenn der Ordner als E-Mail-Kontext geeignet ist.
        """
        if dir_path.name in {"Inbox", "SentItems", "Memory", "okf"}:
            return False
        if {"Inbox", "SentItems"}.intersection(subdirs):
            return True
        return bool(re.match(r"^\d{4}(?:_\d{2})?_(?:SoSe|WS)$", dir_path.parent.name, re.IGNORECASE))

    def _load_or_build_dataset_address_index(self, class_root: Path, folder_name: str) -> dict[str, list[str]]:
        """Baut den Adressindex einer Datasetklasse und eines Mailordners.

        Args:
            class_root (Path): Klassenordner im Train- oder Testdataset.
            folder_name (str): ``Inbox`` oder ``SentItems``.

        Returns:
            dict[str, list[str]]: Adresse zu den zugehörigen Maildateien.
        """
        folder = class_root / folder_name
        index_path = class_root / f".{folder_name}_email_address_index.json"
        index: dict[str, list[str]] = {}
        for file_path in self._recent_email_files(folder, apply_age_limit=True, recursive=True):
            try:
                details = self.academic_parser.mail_parser.get_email_details(file_path) or {}
                if folder_name == "Inbox":
                    addresses = [details.get("from_email", "")]
                else:
                    addresses = [item.get("email", "") for item in details.get("to", [])]
                    addresses.extend(item.get("email", "") for item in details.get("cc", []))
                for address in addresses:
                    if isinstance(address, str) and address.strip():
                        index.setdefault(address.casefold().strip(), []).append(str(file_path.resolve()))
            except (OSError, TypeError, ValueError) as exc:
                logger.debug("Dataset-Mailadresse konnte nicht gelesen werden: %s (%s)", file_path, exc)
        try:
            index_path.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as exc:
            logger.warning("Adressindex konnte nicht geschrieben werden: %s (%s)", index_path, exc)
        return index

    def _recent_email_files(
        self, folder: Path, apply_age_limit: bool = True, recursive: bool = False
    ) -> List[Path]:
        """Liefert höchstens ein Jahr alte E-Maildateien eines Ordners.

        Args:
            folder (Path): Zu durchsuchender Mailordner.
            apply_age_limit (bool): True für die Einjahresgrenze bei Dataset-Mails.
            recursive (bool): True für die rekursive Suche im Mailordner.

        Returns:
            List[Path]: Aktuelle E-Maildateien.
        """
        if not folder.is_dir():
            return []
        candidate_paths = folder.rglob("*") if recursive else folder.iterdir()
        return [
            path for path in candidate_paths
            if path.is_file()
            and path.suffix.lower() in {".eml", ".msg"}
            and (not apply_age_limit or self._is_recent_email(path))
        ]

    def _is_recent_email(self, file_path: Path) -> bool:
        """Prüft das Parserdatum einer Mail gegen die Einjahresgrenze.

        Args:
            file_path (Path): Zu prüfende Maildatei.

        Returns:
            bool: True, wenn die Mail nicht älter als 365 Tage ist.
        """
        try:
            details = self.academic_parser.mail_parser.get_email_details(file_path)
            value = details.get("date") if isinstance(details, dict) else None
            if isinstance(value, datetime):
                mail_date = value
            else:
                text = str(value or "").strip().replace("Z", "+00:00")
                mail_date = datetime.fromisoformat(text)
            if mail_date.tzinfo is None:
                mail_date = mail_date.replace(tzinfo=timezone.utc)
            cutoff = datetime.now(timezone.utc) - timedelta(days=365)
            return mail_date >= cutoff
        except (OSError, TypeError, ValueError):
            logger.warning("Datum der Dataset-Mail konnte nicht gelesen werden; Mail wird ausgeschlossen: %s", file_path)
            return False

    def _find_class_names_for_root(self, dir_path: Path) -> List[str]:
        """Ermittelt alle E-Mail-Klassennamen für einen konfigurierten Wurzelordner.

        Args:
            dir_path (Path): Pfad zum Wurzelordner einer E-Mail-Klasse.

        Returns:
            List[str]: Alle Klassennamen, deren konfigurierter Pfad diesem Ordner entspricht.
        """
        target_key = str(dir_path.resolve()).casefold() if os.name == "nt" else str(dir_path.resolve())
        matched_classes: List[str] = []
        for class_name, raw_folder in self._load_classifier_paths().items():
            if not raw_folder:
                continue
            candidate_path = Path(str(raw_folder)).expanduser()
            try:
                candidate_resolved = candidate_path.resolve()
            except OSError:
                candidate_resolved = candidate_path.absolute()
            candidate_key = str(candidate_resolved).casefold() if os.name == "nt" else str(candidate_resolved)
            if candidate_key == target_key:
                matched_classes.append(class_name)
        return matched_classes

    def _get_email_sort_timestamp(self, file_path: Path) -> float:
        """Bestimmt einen Zeitstempel zum Sortieren einer E-Mail (neueste zuerst).

        Nutzt bevorzugt das geparste E-Mail-Datum und fällt sonst auf die
        Änderungszeit der Datei zurück.

        Args:
            file_path (Path): Pfad zur E-Mail-Datei.

        Returns:
            float: Unix-Zeitstempel für die chronologische Sortierung.
        """
        try:
            details = self.academic_parser.mail_parser.get_email_details(file_path)
            date_value = details.get("date") if isinstance(details, dict) else None
            if isinstance(date_value, datetime):
                mail_date = date_value
            elif date_value:
                text = str(date_value).strip().replace("Z", "+00:00")
                mail_date = datetime.fromisoformat(text)
            else:
                mail_date = None
            if mail_date is not None:
                if mail_date.tzinfo is None:
                    mail_date = mail_date.replace(tzinfo=timezone.utc)
                return mail_date.timestamp()
        except (OSError, TypeError, ValueError, AttributeError) as exc:
            logger.debug("E-Mail-Datum konnte für Sortierung nicht gelesen werden: %s (%s)", file_path, exc)
        try:
            return file_path.stat().st_mtime
        except OSError as exc:
            logger.debug("Dateizeitstempel konnte nicht gelesen werden: %s (%s)", file_path, exc)
            return 0.0

    def _collect_empty_class_dataset_summaries(
        self,
        dir_path: Path,
        max_per_direction: int = 10,
    ) -> List[str]:
        """Sammelt und fasst die neuesten Train-/Test-Mails für eine leere E-Mail-Klasse zusammen.

        Args:
            dir_path (Path): Leerer Wurzelordner der E-Mail-Klasse.
            max_per_direction (int): Maximale Anzahl neuester Mails je Richtung
                (``Inbox`` und ``SentItems``). Defaults to 10.

        Returns:
            List[str]: Zusammenfassungen der gefundenen E-Mails für die Ordner-Summary.
        """
        class_names = self._find_class_names_for_root(dir_path)
        if not class_names:
            logger.debug("Kein Klassenname in classifier_paths.yaml für leeren Ordner: %s", dir_path)
            return []

        dataset_roots = [root for root in self._load_train_test_roots() if root.is_dir()]
        if not dataset_roots:
            logger.warning(
                "Keine erreichbaren Trainings-/Testdatenordner für leere Klasse %s gefunden.",
                class_names,
            )
            return []

        summaries: List[str] = []
        for folder_name in ("Inbox", "SentItems"):
            candidate_files: List[Path] = []
            seen_paths: set[str] = set()
            for dataset_root in dataset_roots:
                for class_name in class_names:
                    direction_dir = dataset_root / class_name / folder_name
                    if not direction_dir.is_dir():
                        continue
                    for mail_path in direction_dir.rglob("*"):
                        if not mail_path.is_file() or mail_path.suffix.lower() not in {".eml", ".msg"}:
                            continue
                        resolved_key = str(mail_path.resolve()).casefold() if os.name == "nt" else str(mail_path.resolve())
                        if resolved_key not in seen_paths:
                            seen_paths.add(resolved_key)
                            candidate_files.append(mail_path)

            if not candidate_files:
                continue

            candidate_files.sort(key=self._get_email_sort_timestamp, reverse=True)
            selected_files = candidate_files[:max_per_direction]
            logger.info(
                "Leerer Klassenordner %s (%s): fasse die %d neuesten %s-Mails aus Train/Test zusammen.",
                dir_path,
                ", ".join(class_names),
                len(selected_files),
                folder_name,
            )
            for mail_path in selected_files:
                content = self.academic_parser.parse(mail_path)
                if not content:
                    logger.warning("Inhalt der Dataset-Mail konnte nicht gelesen werden: %s", mail_path)
                    continue
                summary = self.summarizer.summarize_file(mail_path.name, content)
                if summary:
                    summaries.append(f"[{folder_name}] {summary}")

        return summaries

    def _find_existing_summary_file(self, dir_path: Path, parent_id: Optional[int]) -> Optional[Path]:
        """Prüft case-insensitive, ob bereits eine parallele ``._summary.md`` existiert.

        Args:
            dir_path (Path): Pfad zum zusammengefassten Ordner.
            parent_id (Optional[int]): Optionale Eltern-Ordner-ID.

        Returns:
            Optional[Path]: Gefundener Pfad zur bestehenden Summary-Datei oder ``None``.
        """
        expected_path = self._get_summary_path(dir_path, parent_id)
        if expected_path.exists():
            return expected_path
        parent_dir = expected_path.parent
        if not parent_dir.is_dir():
            return None
        expected_lower = expected_path.name.casefold()
        for entry in parent_dir.iterdir():
            if entry.is_file() and entry.name.casefold() == expected_lower:
                return entry
        return None

    def _find_class_name(self, student_dir: Path) -> Optional[str]:
        """Ermittelt den Klassennamen aus dem konfigurierten Archivpfad.

        Args:
            student_dir (Path): Studentenordner im Klassenarchiv.

        Returns:
            Optional[str]: Name der E-Mailklasse oder None.
        """
        for class_name, raw_folder in self._load_classifier_paths().items():
            try:
                relative = student_dir.resolve().relative_to(Path(raw_folder).expanduser().resolve())
            except ValueError:
                continue
            if len(relative.parts) >= 2:
                return class_name
        return None

    def _load_classifier_paths(self) -> dict[str, str]:
        """Lädt die Klassenpfade aus classifier_paths.yaml.

        Returns:
            dict[str, str]: Klassenname zu Archivpfad.
        """
        path = self.config.config_dir / "classifier_paths.yaml"
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError):
            return {}
        return raw.get("class_paths", {}) if isinstance(raw.get("class_paths", {}), dict) else {}

    def _load_train_test_roots(self) -> list[Path]:
        """Lädt die konfigurierten Trainings- und Testwurzeln.

        Returns:
            list[Path]: Existierende Dataset-Wurzeln.
        """
        path = self.config.config_dir / "train_test_folders.yaml"
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError):
            return []
        return [Path(value).expanduser() for key, value in raw.items() if key in {"train_path", "test_path"} and value]

    def _process_file(self, file_path: Path, folder_id: int) -> Tuple[Optional[str], bool]:
        """Verarbeitet eine einzelne Datei (Parsing -> Summarization -> Indexierung).

        Args:
            file_path (Path): Pfad zur Datei.
            folder_id (int): ID des zugehörigen Ordners.

        Returns:
            Tuple[Optional[str], bool]: (Zusammenfassung der Datei, Wurde sie neu/geändert indexiert?)
        """
        logger.debug(f"Processing file: {file_path}")
        mtime = file_path.stat().st_mtime
        file_hash = self._calculate_hash(file_path)

        existing_file = self.store.get_file(str(file_path))
        if existing_file:
            if existing_file[2] == file_hash:
                logger.debug(f"File {file_path} unchanged. Skipping.")
                return self.store.get_summary("file", existing_file[0]), False

        logger.info(f"Indexing new or changed file: {file_path}")
        content = self.academic_parser.parse(file_path)
        if not content:
            logger.warning(f"Failed to parse content for {file_path}")
            return None, False

        summary = self.summarizer.summarize_file(file_path.name, content)
        if not summary:
            logger.warning(f"Failed to generate summary for {file_path}")
            return None, False

        file_id = self.store.upsert_file(str(file_path), file_hash, mtime, file_path.suffix.lower(), folder_id)
        self.store.add_summary("file", file_id, summary)

        # Wir indexieren die Zusammenfassung statt des vollen Inhalts
        self.index.add_document(str(file_path), summary, {
            "path": str(file_path),
            "folder": str(file_path.parent),
            "filename": file_path.name,
            "type": file_path.suffix.lower()
        })

        return summary, True

    def _get_owner_name(self) -> Optional[str]:
        """Liefert den konfigurierten Namen des Tool-Besitzers, falls gesetzt.

        Returns:
            Optional[str]: Name des Besitzers oder None.
        """
        raw_name = getattr(getattr(self.config, "user", None), "name", None)
        if isinstance(raw_name, str) and raw_name.strip():
            return raw_name.strip()
        return None

    def _calculate_hash(self, file_path: Path) -> str:
        """Berechnet den SHA-256 Hash einer Datei.

        Args:
            file_path (Path): Pfad zur Datei.

        Returns:
            str: Der berechnete Hash.
        """
        sha256_hash = hashlib.sha256()
        with open(file_path, "rb") as f:
            for byte_block in iter(lambda: f.read(4096), b""):
                sha256_hash.update(byte_block)
        return sha256_hash.hexdigest()

    def _get_summary_path(self, dir_path: Path, parent_id: Optional[int]) -> Path:
        """Bestimmt den Pfad für die Ordner-Zusammenfassungsdatei.

        Speichert die Zusammenfassung im Elternverzeichnis als .{name}_summary.md.
        """
        return dir_path.parent / f".{dir_path.name}_summary.md"

    @staticmethod
    def _is_email_class_okf_directory(dir_path: Path, directory_name: str) -> bool:
        """Prüft, ob ein OKF-Ordner im Hauptverzeichnis einer E-Mailklasse liegt.

        Args:
            dir_path (Path): Aktuell verarbeiteter übergeordneter Ordner.
            directory_name (str): Name des zu prüfenden Unterordners.

        Returns:
            bool: True, wenn neben dem Unterordner ein ``Memory``-Ordner liegt.
        """
        return (
            directory_name.casefold() == "okf"
            and (dir_path / "Memory").is_dir()
        )

    def _save_summary_to_file(self, dir_path: Path, summary: str, parent_id: Optional[int] = None) -> None:
        """Speichert die Ordner-Zusammenfassung als versteckte Markdown-Datei im Elternverzeichnis.

        Args:
            dir_path (Path): Pfad zum zusammengefassten Ordner.
            summary (str): Der Inhalt der Zusammenfassung.
            parent_id (Optional[int]): ID des Ordners in der DB.
        """
        summary_path = self._get_summary_path(dir_path, parent_id)

        try:
            logger.info(f"Saving folder summary to: {summary_path}")
            summary_path.write_text(summary, encoding="utf-8")
            if summary_path.exists():
                logger.info(f"Successfully verified existence of summary file: {summary_path}")
            else:
                logger.error(f"Summary file missing after write attempt: {summary_path}")
        except Exception as e:
            logger.error(f"Failed to save folder summary for {dir_path.name}: {e}")


def run_index_or_profile(profile: Optional[str], cfg: Any) -> None:
    """Startet den vollständigen Indexierungsprozess aller konfigurierten Ordner oder erstellt einen Personen-Steckbrief.

    Args:
        profile (Optional[str]): Falls angegeben, E-Mail-Adresse der Person, für die ein Steckbrief erstellt wird.
        cfg: Die Konfiguration des Systems.
    """
    from ..summarizer.profiler import PersonProfiler
    from ..metadata.store import MetadataStore
    from academic_parser.factory import ParserFactory
    from ..summarizer.engine import Summarizer
    from ..retrieval.index import SearchIndex

    if profile:
        logger.info(f"Erstelle Personen-Steckbrief für {profile}...")
        profiler = PersonProfiler()
        result = profiler.generate_profile(profile)
        if result:
            print(f"\nSteckbrief für {profile} erfolgreich erstellt.")
            print(f"Gespeichert unter: {profiler.storage_path / f'{profile}.md'}")
        else:
            print(f"\nFehler: Steckbrief für {profile} konnte nicht erstellt werden (keine E-Mails gefunden?).")
        return

    store = MetadataStore(cfg.sqlite_path)
    academic_parser = ParserFactory(cfg.data_dir / "cache")
    summarizer = Summarizer(cfg.llm.model, cfg.llm.base_url)
    idx = SearchIndex(str(cfg.qdrant_path), cfg.embeddings.model, store=store)

    crawler = Crawler(cfg, store, academic_parser, summarizer, idx)
    crawler.crawl()
