"""Modul für die schnelle Suche nach E-Mails in konfigurierten Pfaden."""

import json
import logging
import yaml
import re
import functools
from pathlib import Path
from typing import List, Dict, Any, Optional, Set, Tuple
from datetime import datetime

from mcp_university.config import get_config
from mcp_university.gui.dashboard_services import EmailAddressStore
from academic_parser.mail_parser import MailParser
from mcp_university.utils.email_label_manifest import EmailLabelManifest, email_filename_id

logger = logging.getLogger(__name__)
RECENT_EMAIL_CACHE_LIMIT = 50

class EmailSearchEngine:
    """Engine für die schnelle Suche nach E-Mails mit Caching."""

    @staticmethod
    def _normalize(text: str) -> str:
        """Normalisiert einen String für die fuzzy/fehlertolerante Suche.

        Entfernt alle Sonderzeichen, Leerzeichen, Bindestriche etc. und
        wandelt den String in Kleinbuchstaben um.

        Args:
            text (str): Der zu normalisierende Text.

        Returns:
            str: Der normalisierte, rein alphanumerische String in Kleinbuchstaben.
        """
        if not text:
            return ""
        return re.sub(r'[\W_]+', '', text.lower())

    def __init__(self, cache_file: Optional[Path] = None) -> None:
        """Initialisiert die Search Engine und den Vorschlags-Cache.

        Args:
            cache_file (Path, optional): Pfad zur Cache-Datei.
        """
        self.config = get_config()
        if cache_file is None:
            self.cache_file = self.config.data_dir / "cache" / "email_search_cache.json"
        else:
            self.cache_file = cache_file

        self.cache_file.parent.mkdir(parents=True, exist_ok=True)
        self.mail_parser = MailParser()
        self.label_manifest = EmailLabelManifest()
        self.address_store = EmailAddressStore()
        self.index: List[Dict[str, Any]] = []
        self._class_paths_cache: Optional[Dict[str, Path]] = None
        self._train_test_paths_cache: Optional[List[Path]] = None
        self._load_cache()

        # Vorschlags-Cache initialisieren
        self.suggestions_cache_file = self.cache_file.parent / "suggestions_cache.json"
        self._load_suggestions_cache()

        # Recent-Emails-Cache (vorberechnete letzte Mails pro Klasse)
        # Der Dateiname enthält die Kapazität, damit ältere 10er-Caches nicht weiterverwendet werden.
        self._recent_emails_cache_file = (
            self.cache_file.parent / f"recent_emails_cache_{RECENT_EMAIL_CACHE_LIMIT}.json"
        )
        self._load_recent_emails_cache()

        # Falls der Cache noch leer ist (z. B. erster Start), sofort aus dem Index befüllen
        if not self._recent_emails_cache and self.index:
            self._build_recent_emails_cache()

    def _load_cache(self) -> None:
        """Lädt den Index aus dem Cache.

        Returns:
            None
        """
        if self.cache_file.exists():
            try:
                with open(self.cache_file, "r", encoding="utf-8") as f:
                    self.index = json.load(f)
                logger.info(f"Cache geladen: {len(self.index)} E-Mails.")
            except Exception as e:
                logger.error(f"Fehler beim Laden des Caches: {e}")
                self.index = []

    def _save_cache(self) -> None:
        """Speichert den Index im Cache atomar über eine temporäre Datei.

        Returns:
            None
        """
        try:
            temp_cache_file = self.cache_file.with_suffix(".tmp")
            with open(temp_cache_file, "w", encoding="utf-8") as file_handle:
                json.dump(self.index, file_handle, ensure_ascii=False, indent=2)
            temp_cache_file.replace(self.cache_file)
            logger.info("Cache gespeichert.")
        except Exception as error:
            logger.error(f"Fehler beim Speichern des Caches: {error}")

    def _load_suggestions_cache(self) -> None:
        """Lädt den Vorschlags-Cache aus der JSON-Datei oder initialisiert ihn mit Defaults.

        Returns:
            None
        """
        self.suggestions_cache: Set[str] = set()

        # Standardbegriffe im Hochschulkontext
        default_university_terms = {
            "Informatik", "Bachelor", "Master", "Thesis", "Bachelorarbeit", "Masterarbeit",
            "Projektarbeit", "Prüfung", "Klausur", "Kolloquium", "Forschung", "Vorlesung",
            "Seminar", "Übung", "Professor", "Prüfungsordnung", "Studiengang",
            "Nachteilsausgleich", "Sprechstunde", "Zulassung", "Anmeldung", "Abgabe",
            "Note", "Zweitprüfer", "Erstprüfer", "Praxissemester", "Modul", "Hochschule",
            "Studierende", "Mitarbeiter", "Dekanat", "Präsidium", "Lehrveranstaltung"
        }

        if self.suggestions_cache_file.exists():
            try:
                with open(self.suggestions_cache_file, "r", encoding="utf-8") as f:
                    cached_list = json.load(f)
                    self.suggestions_cache = set(cached_list)
                logger.info(f"Vorschlags-Cache geladen: {len(self.suggestions_cache)} Begriffe.")
            except Exception as e:
                logger.error(f"Fehler beim Laden des Vorschlags-Caches: {e}")
                self.suggestions_cache = set()

        if not self.suggestions_cache:
            self.suggestions_cache.update(default_university_terms)
            self._add_index_elements_to_suggestions()
            self._save_suggestions_cache()

    def _add_index_elements_to_suggestions(self) -> None:
        """Fügt alle Namen und E-Mail-Adressen aus dem Index zum Vorschlags-Cache hinzu.

        Returns:
            None
        """
        for item in self.index:
            if item.get("from_name"):
                self.suggestions_cache.add(item["from_name"])
            if item.get("from"):
                self.suggestions_cache.add(item["from"])

            # Empfänger ebenfalls hinzufügen (to)
            to_list = item.get("to", [])
            for rec in to_list:
                if isinstance(rec, dict):
                    if rec.get("name"):
                        self.suggestions_cache.add(rec["name"])
                    if rec.get("email"):
                        self.suggestions_cache.add(rec["email"])
                elif isinstance(rec, str):
                    self.suggestions_cache.add(rec)

    def _save_suggestions_cache(self) -> None:
        """Speichert den Vorschlags-Cache in der JSON-Datei atomar und leert den LRU-Cache.

        Returns:
            None
        """
        try:
            self.suggestions_cache_file.parent.mkdir(parents=True, exist_ok=True)
            temp_suggestions_file = self.suggestions_cache_file.with_suffix(".tmp")
            with open(temp_suggestions_file, "w", encoding="utf-8") as file_handle:
                json.dump(sorted(list(self.suggestions_cache)), file_handle, ensure_ascii=False, indent=2)
            temp_suggestions_file.replace(self.suggestions_cache_file)
            logger.info("Vorschlags-Cache gespeichert.")
            try:
                self.get_suggestions.cache_clear()
            except AttributeError:
                pass
        except Exception as error:
            logger.error(f"Fehler beim Speichern des Vorschlags-Caches: {error}")

    def get_search_paths(self) -> List[Path]:
        """Ermittelt alle zu durchsuchenden Pfade aus der Konfiguration.

        Returns:
            List[Path]: Liste der Pfade.
        """
        paths = []

        # 1. classifier_paths.yaml
        cp_path = self.config.config_dir / "classifier_paths.yaml"
        if not cp_path.exists():
            cp_path = self.config.config_dir / "classifier_paths.yaml.example"

        if cp_path.exists():
            try:
                with open(cp_path, "r", encoding="utf-8") as f:
                    cp_data = yaml.safe_load(f)
                    if cp_data and "class_paths" in cp_data:
                        for p in cp_data["class_paths"].values():
                            path = Path(p)
                            if path.exists():
                                paths.append(path)
            except Exception as e:
                logger.error(f"Fehler beim Lesen von {cp_path}: {e}")

        # 2. train_test_folders.yaml
        ttf_path = self.config.config_dir / "train_test_folders.yaml"
        if ttf_path.exists():
            try:
                with open(ttf_path, "r", encoding="utf-8") as f:
                    ttf_data = yaml.safe_load(f)
                    if ttf_data:
                        for key in ["train_path", "test_path"]:
                            if key in ttf_data:
                                path = self.config.config_dir.parent / ttf_data[key]
                                if path.exists():
                                    paths.append(path)
            except Exception as e:
                logger.error(f"Fehler beim Lesen von {ttf_path}: {e}")

        return list(set(paths))

    def update_index(self, force: bool = False) -> None:
        """Gleicht den Index mit den konfigurierten E-Mail-Pfaden ab.

        Neben neuen Dateien erkennt der Abgleich verschobene E-Mails anhand
        ihres unveränderten Dateinamens. Vorhandene Metadaten bleiben dabei
        erhalten; Pfad, Klasse und Richtung werden aktualisiert. Bei mehreren
        gleichnamigen Fundstellen wird nur ein eindeutiger Manifestpfad
        übernommen und andernfalls keine mehrdeutige Zuordnung geraten.

        Args:
            force (bool): Wenn True, wird der Index komplett neu aufgebaut.

        Returns:
            None
        """
        search_paths = self.get_search_paths()
        logger.info(f"Aktualisiere Index für Pfade: {search_paths}")

        discovered_paths: dict[str, Path] = {}
        discovered_by_filename: dict[str, list[Path]] = {}
        for base_path in search_paths:
            for file_path in base_path.rglob("*"):
                if file_path.suffix.lower() not in {".msg", ".eml"}:
                    continue
                absolute_path = file_path.absolute()
                path_key = str(absolute_path).casefold()
                discovered_paths[path_key] = absolute_path
                discovered_by_filename.setdefault(file_path.name, []).append(
                    absolute_path
                )

        new_index: List[Dict[str, Any]] = []
        indexed_paths: Set[str] = set()
        index_changed = force

        if not force:
            for item in self.index:
                old_path = Path(item["path"])
                old_path_key = str(old_path.absolute()).casefold()
                resolved_path = discovered_paths.get(old_path_key)
                if resolved_path is None:
                    manifest_entry = self.label_manifest.get_entry(old_path)
                    manifest_path_value = (
                        manifest_entry.get("last_known_path")
                        if manifest_entry
                        else None
                    )
                    manifest_path = (
                        Path(manifest_path_value).absolute()
                        if isinstance(manifest_path_value, str)
                        and manifest_path_value
                        else None
                    )
                    candidates = discovered_by_filename.get(old_path.name, [])
                    if manifest_path is not None and any(
                        str(candidate).casefold() == str(manifest_path).casefold()
                        for candidate in candidates
                    ):
                        resolved_path = manifest_path
                    elif len(candidates) == 1:
                        resolved_path = candidates[0]
                    elif len(candidates) > 1:
                        logger.warning(
                            "Mehrdeutige neue Pfade für Indexeintrag %s: %s",
                            old_path,
                            candidates,
                        )

                if resolved_path is None:
                    logger.warning(
                        "Indexierter E-Mail-Pfad ist nicht mehr auffindbar: %s",
                        old_path,
                    )
                    new_index.append(item)
                    indexed_paths.add(old_path_key)
                    continue

                resolved_path_str = str(resolved_path)
                resolved_path_key = resolved_path_str.casefold()
                if resolved_path_key in indexed_paths:
                    index_changed = True
                    logger.info(
                        "Doppelten Indexeintrag nach Pfadreparatur entfernt: %s",
                        old_path,
                    )
                    continue
                indexed_paths.add(resolved_path_key)
                updated_class = self.determine_email_class(resolved_path)
                updated_folder = self._determine_folder_type(resolved_path)
                if (
                    item.get("path") != resolved_path_str
                    or item.get("email_class") != updated_class
                    or item.get("folder") != updated_folder
                ):
                    logger.info(
                        "E-Mail-Indexpfad aktualisiert: %s -> %s (%s)",
                        old_path,
                        resolved_path,
                        updated_class,
                    )
                    item = {
                        **item,
                        "path": resolved_path_str,
                        "filename": resolved_path.name,
                        "folder": updated_folder,
                        "email_class": updated_class,
                    }
                    index_changed = True
                new_index.append(item)

        for file_path in discovered_paths.values():
            path_str = str(file_path)
            path_key = path_str.casefold()
            if path_key in indexed_paths:
                continue

            try:
                details = self.mail_parser.get_email_details(file_path)
                self.address_store.add_mail_details(details)
                # Sicherstellen, dass das Datum ein String ist für JSON
                date_val = details.get("date")
                if isinstance(date_val, datetime):
                    date_str = date_val.isoformat()
                else:
                    date_str = str(date_val)

                email_class = self.determine_email_class(file_path)
                new_index.append({
                    "subject": details.get("subject", ""),
                    "from": details.get("from_email", ""),
                    "from_name": details.get("from_name", ""),
                    "to": details.get("to", []),
                    "date": date_str,
                    "path": path_str,
                    "filename": file_path.name,
                    "folder": self._determine_folder_type(file_path),
                    "email_class": email_class
                })
                indexed_paths.add(path_key)
                index_changed = True
            except Exception as e:
                logger.error(f"Fehler beim Indizieren von {file_path}: {e}")

        self.index = new_index
        if index_changed:
            self._save_cache()
            # Aktualisiere Vorschlags-Cache mit den neuen Elementen
            self._add_index_elements_to_suggestions()
            self._save_suggestions_cache()
            # Neuaufbau des Recent-Emails-Caches nach Index-Update
            self._build_recent_emails_cache()
        elif not self._recent_emails_cache and self.index:
            self._build_recent_emails_cache()
        else:
            logger.debug("Index unverändert; Cache-Dateien bleiben bestehen.")

    @staticmethod
    def _determine_folder_type(file_path: Path) -> str:
        """Bestimmt die Mailrichtung aus den Verzeichnisnamen eines Pfads.

        Args:
            file_path: Physischer Pfad einer E-Mail.

        Returns:
            ``SentItems`` für bekannte Gesendet-Ordner, sonst ``Inbox``.
        """
        parts_lower = {part.lower() for part in file_path.parts}
        sent_folder_names = {
            "sentitems",
            "sent items",
            "gesendete elemente",
            "gesendete objekte",
            "sent",
        }
        return "SentItems" if parts_lower & sent_folder_names else "Inbox"

    def relocate_indexed_email(
        self,
        old_file_path: str | Path,
        new_file_path: str | Path,
        email_class: Optional[str] = None,
    ) -> bool:
        """Aktualisiert einen bekannten Indexeintrag unmittelbar nach Verschiebung.

        Args:
            old_file_path: Bisheriger physischer Pfad.
            new_file_path: Neuer physischer Pfad.
            email_class: Optional bereits bekannte neue Hauptklasse.

        Returns:
            ``True``, wenn mindestens ein Eintrag aktualisiert wurde.
        """
        old_path_key = str(Path(old_file_path).absolute()).casefold()
        new_path = Path(new_file_path).absolute()
        changed = False
        for item in self.index:
            if str(Path(item["path"]).absolute()).casefold() != old_path_key:
                continue
            item["path"] = str(new_path)
            item["filename"] = new_path.name
            item["folder"] = self._determine_folder_type(new_path)
            item["email_class"] = email_class or self.determine_email_class(new_path)
            changed = True
        if changed:
            self._save_cache()
            self._build_recent_emails_cache()
            logger.info("E-Mail-Index unmittelbar aktualisiert: %s -> %s", old_file_path, new_path)
        return changed

    def _ensure_index_current(self) -> None:
        """Aktualisiert den Index inkrementell vor interaktiven Lesezugriffen.

        Die NiceGUI-Ansichten lesen aus dem In-Memory-Index und den daraus
        vorberechneten Recent-Caches. Ohne diese Aktualisierung werden neu
        hinzugekommene ``.msg``- oder ``.eml``-Dateien erst nach einem externen
        Indexlauf sichtbar.

        Returns:
            None
        """
        try:
            self.update_index(force=False)
        except Exception as error:
            logger.warning(f"Automatische Index-Aktualisierung übersprungen: {error}")

    def search(self, query: str) -> List[Dict[str, Any]]:
        """Sucht nach E-Mails im Index.

        Args:
            query (str): Der Suchbegriff.

        Returns:
            List[Dict[str, Any]]: Liste der Treffer.
        """
        if not query:
            return []

        self._ensure_index_current()

        # Neuen Suchbegriff zum Cache hinzufügen
        stripped_query = query.strip()
        if len(stripped_query) >= 2:
            if stripped_query not in self.suggestions_cache:
                self.suggestions_cache.add(stripped_query)
                self._save_suggestions_cache()

        query_lower = query.lower()
        query_norm = self._normalize(query)
        results = []
        for item in self.index:
            # Standardmäßiger case-insensitiver Abgleich
            subject_val = item.get("subject", "")
            from_val = item.get("from", "")
            from_name_val = item.get("from_name", "")
            filename_val = item.get("filename", "")
            path_val = item.get("path", "")

            found = (query_lower in subject_val.lower() or
                     query_lower in from_val.lower() or
                     query_lower in from_name_val.lower() or
                     query_lower in filename_val.lower() or
                     query_lower in path_val.lower())

            # Wenn nicht standardmäßig gefunden, fuzzy (normalisiert) abgleichen
            if not found and query_norm:
                found = (query_norm in self._normalize(subject_val) or
                         query_norm in self._normalize(from_val) or
                         query_norm in self._normalize(from_name_val) or
                         query_norm in self._normalize(filename_val) or
                         query_norm in self._normalize(path_val))

            if not found and "to" in item:
                to_list = item["to"]
                for rec in to_list:
                    if isinstance(rec, dict):
                        rec_name = rec.get("name", "")
                        rec_email = rec.get("email", "")
                        # Standard-Abgleich
                        if query_lower in rec_name.lower() or query_lower in rec_email.lower():
                            found = True
                            break
                        # Fuzzy-Abgleich
                        if query_norm and (query_norm in self._normalize(rec_name) or query_norm in self._normalize(rec_email)):
                            found = True
                            break
                    elif isinstance(rec, str):
                        # Standard-Abgleich
                        if query_lower in rec.lower():
                            found = True
                            break
                        # Fuzzy-Abgleich
                        if query_norm and query_norm in self._normalize(rec):
                            found = True
                            break

            if found:
                results.append(item)

        # Sortiere nach Datum absteigend (neueste zuerst)
        results.sort(key=lambda x: x.get("date", ""), reverse=True)
        return results

    def _get_cached_class_paths(self) -> Dict[str, Path]:
        """Liest und cacht die Klassensegmente aus classifier_paths.yaml.

        Returns:
            Dict[str, Path]: Map von Klassenname auf Pfad.
        """
        if self._class_paths_cache is not None:
            return self._class_paths_cache

        class_paths: Dict[str, Path] = {}
        cp_path = self.config.config_dir / "classifier_paths.yaml"
        if not cp_path.exists():
            cp_path = self.config.config_dir / "classifier_paths.yaml.example"

        if cp_path.exists():
            try:
                with open(cp_path, "r", encoding="utf-8") as f:
                    cp_data = yaml.safe_load(f)
                    if cp_data and "class_paths" in cp_data:
                        for c_name, c_p in cp_data["class_paths"].items():
                            class_paths[c_name] = Path(c_p).absolute()
            except Exception as e:
                logger.error(f"Fehler beim Lesen von {cp_path}: {e}")

        self._class_paths_cache = class_paths
        return self._class_paths_cache

    def _canonicalize_email_class(self, email_class: str) -> str:
        """Gleicht einen Klassennamen ohne Beachtung der Großschreibung ab.

        Die Schreibweise der Schlüssel aus ``classifier_paths.yaml`` ist
        maßgeblich. Dadurch werden beispielsweise veraltete Cache-Einträge mit
        ``Reakkreditierung`` auf ``ReAkkreditierung`` abgebildet.

        Args:
            email_class (str): Klassenname aus Index, Cache oder Benutzeroberfläche.

        Returns:
            str: Kanonische konfigurierte Schreibweise oder der unveränderte Name.
        """
        if not email_class:
            return email_class
        canonical_names = {
            class_name.casefold(): class_name
            for class_name in self._get_cached_class_paths()
        }
        return canonical_names.get(email_class.casefold(), email_class)

    def _item_matches_class(self, item: Dict[str, Any], email_class: str) -> bool:
        """Prüft primäre physische Klasse und manuelles Zweitlabel.

        Args:
            item: Indizierter E-Mail-Datensatz.
            email_class: Gesuchte kanonische Klasse.

        Returns:
            ``True``, wenn Primär- oder Zweitlabel übereinstimmt.
        """
        requested_class = self._canonicalize_email_class(email_class)
        indexed_path = item["path"]
        manifest_entry = self.label_manifest.get_entry(indexed_path)
        if manifest_entry:
            manifest_path_value = manifest_entry.get("last_known_path")
            if isinstance(manifest_path_value, str) and manifest_path_value:
                manifest_path = Path(manifest_path_value)
                if manifest_path.exists():
                    if str(manifest_path) != indexed_path:
                        item.setdefault("indexed_path", indexed_path)
                        logger.info(
                            "Ersetze veralteten E-Mail-Indexpfad durch Manifestpfad: %s -> %s",
                            indexed_path,
                            manifest_path,
                        )
                    item["path"] = str(manifest_path)
                elif not Path(indexed_path).exists():
                    logger.warning(
                        "Weder Index- noch Manifestpfad der E-Mail existiert: %s | %s",
                        indexed_path,
                        manifest_path,
                    )
            manifest_direction = manifest_entry.get("direction")
            if manifest_direction in {"Inbox", "SentItems"}:
                item["folder"] = manifest_direction

        item_class = manifest_entry.get("primary_label") if manifest_entry else None
        if not item_class:
            item_class = item.get("email_class")
        if not item_class:
            item_class = self.determine_email_class(Path(item["path"]))
        item_class = self._canonicalize_email_class(item_class)
        item["email_class"] = item_class
        secondary_label = (
            manifest_entry.get("secondary_label") if manifest_entry else None
        )
        item["secondary_label"] = secondary_label or ""
        item.pop("class_match_type", None)
        if item_class == requested_class:
            item["class_match_type"] = "primary"
            return True
        if secondary_label and self._canonicalize_email_class(secondary_label) == requested_class:
            item["class_match_type"] = "secondary"
            return True
        return False

    def _get_cached_train_test_paths(self) -> List[Path]:
        """Liest und cacht Pfade aus train_test_folders.yaml.

        Returns:
            List[Path]: Liste der Basispfade.
        """
        if self._train_test_paths_cache is not None:
            return self._train_test_paths_cache

        paths: List[Path] = []
        ttf_path = self.config.config_dir / "train_test_folders.yaml"
        if ttf_path.exists():
            try:
                with open(ttf_path, "r", encoding="utf-8") as f:
                    ttf_data = yaml.safe_load(f)
                    if ttf_data:
                        for key in ["train_path", "test_path"]:
                            if key in ttf_data:
                                base_p = (self.config.config_dir.parent / ttf_data[key]).absolute()
                                paths.append(base_p)
            except Exception as e:
                logger.error(f"Fehler beim Lesen von {ttf_path}: {e}")

        self._train_test_paths_cache = paths
        return self._train_test_paths_cache

    def determine_email_class(self, file_path: Path) -> str:
        """Bestimmt die E-Mail-Klasse für einen gegebenen Dateipfad.

        Args:
            file_path (Path): Der Pfad zur E-Mail-Datei.

        Returns:
            str: Name der E-Mail-Klasse (z. B. 'BachelorThesis', 'MasterThesis' oder 'Sonstiges').
        """
        abs_path = file_path.absolute()

        # 1. Aus gecachten classifier_paths.yaml prüfen
        for c_name, base_p in self._get_cached_class_paths().items():
            try:
                if abs_path.is_relative_to(base_p):
                    return c_name
            except (ValueError, AttributeError):
                if str(abs_path).startswith(str(base_p)):
                    return c_name

        # 2. Aus gecachten train_test_folders.yaml prüfen
        for base_p in self._get_cached_train_test_paths():
            try:
                if abs_path.is_relative_to(base_p):
                    rel_parts = abs_path.relative_to(base_p).parts
                    if rel_parts:
                        return rel_parts[0]
            except (ValueError, AttributeError):
                if str(abs_path).startswith(str(base_p)):
                    rel_str = str(abs_path)[len(str(base_p)):].strip("/\\")
                    parts = re.split(r'[/\\]', rel_str)
                    if parts and parts[0]:
                        return parts[0]

        # 3. Fallback: Pfadsegmente gegen bekannte Klassennamen abgleichen
        known_classes = {"BachelorThesis", "MasterThesis", "PraxisProjekt", "InformatikProjekt", "WASP", "Other"}
        for part in reversed(file_path.parts[:-1]):
            if part in known_classes:
                return part

        return "Sonstiges"

    def get_email_classes(self) -> List[str]:
        """Gibt eine sortierte Liste aller verfügbaren E-Mail-Klassen zurück.

        Returns:
            List[str]: Liste der Klassennamen.
        """
        self._ensure_index_current()
        configured_classes = set(self._get_cached_class_paths())
        classes = set(configured_classes)

        # 1. Aus den indizierten E-Mails sammeln
        for item in self.index:
            item_class = item.get("email_class")
            if not item_class:
                item_class = self.determine_email_class(Path(item["path"]))
            canonical_class = self._canonicalize_email_class(item_class)
            item["email_class"] = canonical_class
            if canonical_class:
                classes.add(canonical_class)
            secondary_label = self.label_manifest.get_secondary_label(item["path"])
            if secondary_label:
                classes.add(self._canonicalize_email_class(secondary_label))

        if not classes:
            classes = {"BachelorThesis", "MasterThesis", "PraxisProjekt", "InformatikProjekt", "WASP", "Other"}

        return sorted(classes)

    def get_addresses_for_class(self, email_class: str) -> List[Dict[str, Any]]:
        """Ermittelt alle ausgetauschten E-Mail-Adressen für eine E-Mail-Klasse.

        Args:
            email_class (str): Der Name der E-Mail-Klasse.

        Returns:
            List[Dict[str, Any]]: Liste von Dicts mit 'email', 'name', 'count'.
        """
        self._ensure_index_current()
        user_emails = {e.lower() for e in self.config.user.emails} if self.config and self.config.user and self.config.user.emails else set()

        addr_map: Dict[str, Dict[str, Any]] = {}
        seen_message_ids: Set[str] = set()

        for item in self.index:
            if not self._item_matches_class(item, email_class):
                continue
            message_id = email_filename_id(item["path"])
            if message_id in seen_message_ids:
                continue
            seen_message_ids.add(message_id)

            # Absender prüfen
            from_email = (item.get("from") or "").strip()
            from_name = (item.get("from_name") or "").strip()

            if from_email and from_email.lower() not in user_emails:
                key = from_email.lower()
                if key not in addr_map:
                    addr_map[key] = {"email": from_email, "name": from_name, "count": 1}
                else:
                    addr_map[key]["count"] += 1
                    if not addr_map[key]["name"] and from_name:
                        addr_map[key]["name"] = from_name

            # Empfänger prüfen
            to_list = item.get("to", [])
            for rec in to_list:
                rec_email = ""
                rec_name = ""
                if isinstance(rec, dict):
                    rec_email = (rec.get("email") or "").strip()
                    rec_name = (rec.get("name") or "").strip()
                elif isinstance(rec, str):
                    rec_email = rec.strip()

                if rec_email and rec_email.lower() not in user_emails:
                    key = rec_email.lower()
                    if key not in addr_map:
                        addr_map[key] = {"email": rec_email, "name": rec_name, "count": 1}
                    else:
                        addr_map[key]["count"] += 1
                        if not addr_map[key]["name"] and rec_name:
                            addr_map[key]["name"] = rec_name

        results = list(addr_map.values())
        results.sort(key=lambda x: (-x["count"], (x["name"] or x["email"]).lower()))
        return results

    def get_emails_for_class_and_address(
        self, email_class: str, email_address: str
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Gibt die E-Mails für eine E-Mail-Klasse und Adresse zurück, getrennt nach Inbox und SentItems.

        Args:
            email_class (str): Der Name der E-Mail-Klasse.
            email_address (str): Die E-Mail-Adresse.

        Returns:
            Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]: (Inbox-E-Mails, SentItems-E-Mails).
        """
        if not email_class or not email_address:
            return [], []

        self._ensure_index_current()
        addr_lower = email_address.strip().lower()
        inbox_mails = []
        sent_mails = []
        seen_message_ids: Set[str] = set()

        for item in self.index:
            if not self._item_matches_class(item, email_class):
                continue
            message_id = email_filename_id(item["path"])
            if message_id in seen_message_ids:
                continue

            matches = False
            from_val = (item.get("from") or "").strip().lower()
            if from_val == addr_lower:
                matches = True

            if not matches:
                to_list = item.get("to", [])
                for rec in to_list:
                    rec_email = ""
                    if isinstance(rec, dict):
                        rec_email = (rec.get("email") or "").strip().lower()
                    elif isinstance(rec, str):
                        rec_email = rec.strip().lower()

                    if rec_email == addr_lower:
                        matches = True
                        break

            if matches:
                seen_message_ids.add(message_id)
                if item.get("folder") == "SentItems":
                    sent_mails.append(item)
                else:
                    inbox_mails.append(item)

        inbox_mails.sort(key=lambda x: x.get("date", ""), reverse=True)
        sent_mails.sort(key=lambda x: x.get("date", ""), reverse=True)
        return inbox_mails, sent_mails

    def get_recent_emails_for_class(
        self, email_class: str, limit: int = 10
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Gibt die neuesten primär oder sekundär zugeordneten E-Mails zurück.

        Berücksichtigt das Zweitlabel-Manifest dynamisch, sodass Änderungen ohne
        Neuaufbau des Suchindex sichtbar werden. Doppelte Dateien werden über ihre
        stabile, aus dem Dateinamen gebildete E-Mail-ID zusammengeführt.

        Args:
            email_class (str): Der Name der E-Mail-Klasse.
            limit (int): Maximale Anzahl an E-Mails pro Ordner (Inbox / SentItems). Standard ist 10.

        Returns:
            Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]: (Inbox-E-Mails, SentItems-E-Mails),
                jeweils absteigend nach Datum sortiert und auf maximal ``limit`` Einträge beschränkt.
        """
        if not email_class:
            return [], []

        self._ensure_index_current()
        inbox_mails = []
        sent_mails = []
        seen_message_ids: Set[str] = set()
        for item in self.index:
            if not self._item_matches_class(item, email_class):
                continue
            message_id = email_filename_id(item["path"])
            if message_id in seen_message_ids:
                continue
            seen_message_ids.add(message_id)
            if item.get("folder") == "SentItems":
                sent_mails.append(item)
            else:
                inbox_mails.append(item)
        inbox_mails.sort(key=lambda item: item.get("date", ""), reverse=True)
        sent_mails.sort(key=lambda item: item.get("date", ""), reverse=True)
        return inbox_mails[:limit], sent_mails[:limit]

    def _build_recent_emails_cache(self, limit: int = RECENT_EMAIL_CACHE_LIMIT) -> None:
        """Baut den klassenweisen Cache der neuesten E-Mails aus dem aktuellen Index auf.

        Iteriert einmalig über ``self.index``, sortiert pro Klasse nach Datum und
        speichert die ``limit`` neuesten Inbox- sowie SentItems-Mails in
        ``_recent_emails_cache``.  Schreibt den Cache anschließend atomar in
        ``_recent_emails_cache_file``.

        Args:
            limit (int): Maximale Anzahl an E-Mails pro Ordner und Klasse. Standard ist 50.

        Returns:
            None
        """
        logger.info("Erstelle Recent-Emails-Cache für alle Klassen …")
        raw: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}

        # Snapshot des Index, um Race-Conditions mit dem Update-Thread zu minimieren
        index_snapshot = list(self.index)

        for item in index_snapshot:
            item_class = item.get("email_class")
            if not item_class:
                item_class = self.determine_email_class(Path(item["path"]))
            item_class = self._canonicalize_email_class(item_class)
            # Klasse im Item-Dict nachträglich setzen (kein Lock nötig, da nur Lesen)
            item["email_class"] = item_class

            bucket = raw.setdefault(item_class, {"inbox": [], "sent": []})
            if item.get("folder") == "SentItems":
                bucket["sent"].append(item)
            else:
                bucket["inbox"].append(item)

        built: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
        for cls, buckets in raw.items():
            inbox_sorted = sorted(buckets["inbox"], key=lambda x: x.get("date", ""), reverse=True)
            sent_sorted = sorted(buckets["sent"], key=lambda x: x.get("date", ""), reverse=True)
            built[cls] = {
                "inbox": inbox_sorted[:limit],
                "sent": sent_sorted[:limit],
            }

        self._recent_emails_cache = built
        self._save_recent_emails_cache()
        logger.info(f"Recent-Emails-Cache erstellt: {len(built)} Klasse(n).")

    def _load_recent_emails_cache(self) -> None:
        """Lädt den Recent-Emails-Cache aus der JSON-Datei in ``_recent_emails_cache``.

        Returns:
            None
        """
        self._recent_emails_cache: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
        if self._recent_emails_cache_file.exists():
            try:
                with open(self._recent_emails_cache_file, "r", encoding="utf-8") as fh:
                    loaded_cache = json.load(fh)
                for class_name, buckets in loaded_cache.items():
                    canonical_class = self._canonicalize_email_class(class_name)
                    target = self._recent_emails_cache.setdefault(
                        canonical_class,
                        {"inbox": [], "sent": []},
                    )
                    for folder_name in ("inbox", "sent"):
                        for item in buckets.get(folder_name, []):
                            item["email_class"] = canonical_class
                            target[folder_name].append(item)
                total = sum(
                    len(v.get("inbox", [])) + len(v.get("sent", []))
                    for v in self._recent_emails_cache.values()
                )
                logger.info(
                    f"Recent-Emails-Cache geladen: {len(self._recent_emails_cache)} Klasse(n), "
                    f"{total} E-Mail(s)."
                )
            except Exception as error:
                logger.error(f"Fehler beim Laden des Recent-Emails-Caches: {error}")
                self._recent_emails_cache = {}

    def _save_recent_emails_cache(self) -> None:
        """Speichert ``_recent_emails_cache`` atomar als JSON auf die Festplatte.

        Speichert nur die Felder, die für die Anzeige benötigt werden (kein ``to``-Blob),
        um die Dateigröße klein zu halten.

        Returns:
            None
        """
        try:
            # Nur die für die Anzeige relevanten Felder speichern
            slim: Dict[str, Dict[str, Any]] = {}
            keep_keys = {"subject", "from", "from_name", "date", "path", "filename", "folder", "email_class"}
            for cls, buckets in self._recent_emails_cache.items():
                slim[cls] = {
                    "inbox": [{k: v for k, v in m.items() if k in keep_keys} for m in buckets["inbox"]],
                    "sent": [{k: v for k, v in m.items() if k in keep_keys} for m in buckets["sent"]],
                }
            temp_file = self._recent_emails_cache_file.with_suffix(".tmp")
            with open(temp_file, "w", encoding="utf-8") as fh:
                json.dump(slim, fh, ensure_ascii=False, indent=2)
            temp_file.replace(self._recent_emails_cache_file)
            logger.info("Recent-Emails-Cache gespeichert.")
        except Exception as error:
            logger.error(f"Fehler beim Speichern des Recent-Emails-Caches: {error}")

    @functools.lru_cache(maxsize=128)
    def get_suggestions(self, partial_query: str) -> List[str]:
        """Gibt Vorschläge für die Suche aus dem Cache und dem aktuellen Index zurück.

        Args:
            partial_query (str): Der bisher eingegebene Suchbegriff.

        Returns:
            List[str]: Liste von Vorschlägen.
        """
        if not partial_query or len(partial_query) < 2:
            return []

        self._ensure_index_current()

        partial_query_lower = partial_query.lower()
        partial_query_norm = self._normalize(partial_query)
        suggestions: Set[str] = set()

        # 1. Aus dem Vorschlags-Cache suchen
        for term in self.suggestions_cache:
            if partial_query_lower in term.lower() or (partial_query_norm and partial_query_norm in self._normalize(term)):
                suggestions.add(term)

        # 2. Aus dem aktuellen In-Memory-Index suchen (falls dort neue/ungespeicherte Objekte sind)
        for item in self.index:
            # Senders
            name = item.get("from_name", "")
            if name and (partial_query_lower in name.lower() or (partial_query_norm and partial_query_norm in self._normalize(name))):
                suggestions.add(name)
            email = item.get("from", "")
            if email and (partial_query_lower in email.lower() or (partial_query_norm and partial_query_norm in self._normalize(email))):
                suggestions.add(email)

            # Subjects
            subject = item.get("subject", "")
            if subject and (partial_query_lower in subject.lower() or (partial_query_norm and partial_query_norm in self._normalize(subject))):
                words = re.findall(r'\w+', subject)
                for word in words:
                    if len(word) > 3 and (partial_query_lower in word.lower() or (partial_query_norm and partial_query_norm in self._normalize(word))):
                        suggestions.add(word)

            # Recipients
            to_list = item.get("to", [])
            for rec in to_list:
                if isinstance(rec, dict):
                    rec_name = rec.get("name", "")
                    rec_email = rec.get("email", "")
                    if rec_name and (partial_query_lower in rec_name.lower() or (partial_query_norm and partial_query_norm in self._normalize(rec_name))):
                        suggestions.add(rec_name)
                    if rec_email and (partial_query_lower in rec_email.lower() or (partial_query_norm and partial_query_norm in self._normalize(rec_email))):
                        suggestions.add(rec_email)
                elif isinstance(rec, str):
                    if partial_query_lower in rec.lower() or (partial_query_norm and partial_query_norm in self._normalize(rec)):
                        suggestions.add(rec)

        # Sortieren nach Priorität:
        # 1. Begriffe, die mit der Eingabe starten (case-insensitiv)
        # 2. Andere Begriffe, die die Eingabe enthalten (auch fuzzy)
        starts_with = []
        contains = []
        for term in suggestions:
            if term.lower().startswith(partial_query_lower) or (partial_query_norm and self._normalize(term).startswith(partial_query_norm)):
                starts_with.append(term)
            else:
                contains.append(term)

        sorted_suggestions = sorted(starts_with) + sorted(contains)

        # Limitiere auf 10 Vorschläge
        return sorted_suggestions[:10]
