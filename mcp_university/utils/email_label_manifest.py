"""Persistente manuelle Zweitlabels für E-Mails."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
import hashlib
import json
import logging
import os
from pathlib import Path
import time
from typing import Any, Iterator, Optional

from mcp_university.config import get_config

logger = logging.getLogger(__name__)


def email_filename_id(file_path: str | Path) -> str:
    """Erzeugt eine stabile ID ausschließlich aus dem Dateinamen.

    Args:
        file_path: Pfad oder Dateiname einer E-Mail.

    Returns:
        SHA-256-ID des unveränderten Dateinamens einschließlich Endung.
    """
    file_name = Path(file_path).name
    digest = hashlib.sha256(file_name.encode("utf-8")).hexdigest()
    return f"filename-sha256:{digest}"


class EmailLabelManifest:
    """Liest und schreibt manuell bestätigte Zweitlabels atomar."""

    def __init__(self, manifest_path: Optional[Path] = None) -> None:
        """Initialisiert den Manifest-Speicher.

        Args:
            manifest_path: Optionaler expliziter Manifestpfad.

        Returns:
            None.
        """
        self.path = manifest_path or get_config().email_label_manifest_path
        self.lock_path = self.path.with_suffix(f"{self.path.suffix}.lock")
        self._data: dict[str, Any] = {"version": 1, "emails": {}}
        self._mtime_ns: Optional[int] = None
        self._load_if_changed(force=True)

    @contextmanager
    def _write_lock(self, timeout_seconds: float = 10.0) -> Iterator[None]:
        """Sperrt Schreibzugriffe zwischen gleichzeitig laufenden GUIs.

        Args:
            timeout_seconds: Maximale Wartezeit auf die Sperrdatei.

        Yields:
            None, sobald die exklusive Sperre gehalten wird.

        Raises:
            TimeoutError: Wenn die Sperre nicht rechtzeitig verfügbar wird.
        """
        self.path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + timeout_seconds
        descriptor: Optional[int] = None
        while descriptor is None:
            try:
                descriptor = os.open(self.lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Manifest-Sperre ist belegt: {self.lock_path}")
                time.sleep(0.05)
        try:
            os.write(descriptor, str(os.getpid()).encode("ascii"))
            yield
        finally:
            os.close(descriptor)
            try:
                self.lock_path.unlink()
            except FileNotFoundError:
                logger.debug("Manifest-Sperrdatei war bereits entfernt: %s", self.lock_path)

    def _load_if_changed(self, force: bool = False) -> None:
        """Lädt das Manifest bei einer Änderung auf der Festplatte neu.

        Args:
            force: Erzwingt das erneute Laden.

        Returns:
            None.
        """
        if not self.path.exists():
            self._data = {"version": 1, "emails": {}}
            self._mtime_ns = None
            return
        current_mtime = self.path.stat().st_mtime_ns
        if not force and current_mtime == self._mtime_ns:
            return
        loaded = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict) or not isinstance(loaded.get("emails"), dict):
            raise ValueError("Das Zweitlabel-Manifest hat ein ungültiges Format.")
        self._data = loaded
        self._data.setdefault("version", 1)
        self._mtime_ns = current_mtime

    def _save(self) -> None:
        """Speichert den aktuellen Zustand atomar.

        Returns:
            None.
        """
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = self.path.with_suffix(f"{self.path.suffix}.tmp")
        temporary_path.write_text(
            json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        temporary_path.replace(self.path)
        self._mtime_ns = self.path.stat().st_mtime_ns

    def get_entry(self, file_path: str | Path) -> Optional[dict[str, Any]]:
        """Liest den Manifest-Eintrag einer E-Mail.

        Args:
            file_path: Aktueller oder früherer Pfad der E-Mail.

        Returns:
            Kopie des Eintrags oder ``None``.
        """
        self._load_if_changed()
        entry = self._data["emails"].get(email_filename_id(file_path))
        return dict(entry) if isinstance(entry, dict) else None

    def get_secondary_label(self, file_path: str | Path) -> Optional[str]:
        """Liest das manuell vergebene Zweitlabel.

        Args:
            file_path: Aktueller oder früherer Pfad der E-Mail.

        Returns:
            Zweitlabel oder ``None``.
        """
        entry = self.get_entry(file_path)
        secondary_label = entry.get("secondary_label") if entry else None
        return secondary_label if isinstance(secondary_label, str) else None

    def set_secondary_label(
        self,
        file_path: str | Path,
        primary_label: str,
        secondary_label: Optional[str],
        annotation_source: str,
        direction: Optional[str] = None,
        dataset_split: Optional[str] = None,
    ) -> None:
        """Setzt oder entfernt das Zweitlabel einer E-Mail.

        Args:
            file_path: Aktueller Pfad der E-Mail.
            primary_label: Physische Hauptklasse der E-Mail.
            secondary_label: Manuelles Zweitlabel oder ``None`` zum Entfernen.
            annotation_source: Name der annotierenden Oberfläche.
            direction: Optional ``Inbox`` oder ``SentItems``.
            dataset_split: Optional ``train`` oder ``test``.

        Returns:
            None.

        Raises:
            ValueError: Wenn Haupt- und Zweitlabel identisch oder leer sind.
        """
        primary_label = primary_label.strip()
        normalized_secondary = secondary_label.strip() if secondary_label else None
        if not primary_label:
            raise ValueError("Das Hauptlabel darf nicht leer sein.")
        if normalized_secondary == primary_label:
            raise ValueError("Haupt- und Zweitlabel müssen unterschiedlich sein.")
        with self._write_lock():
            self._load_if_changed(force=True)
            message_id = email_filename_id(file_path)
            if normalized_secondary is None:
                if self._data["emails"].pop(message_id, None) is not None:
                    self._save()
                    logger.info("Zweitlabel entfernt: %s", Path(file_path).name)
                return
            now = datetime.now().astimezone().isoformat(timespec="seconds")
            existing = self._data["emails"].get(message_id, {})
            self._data["emails"][message_id] = {
                "primary_label": primary_label,
                "secondary_label": normalized_secondary,
                "labels": [primary_label, normalized_secondary],
                "file_name": Path(file_path).name,
                "last_known_path": str(Path(file_path)),
                "direction": direction or existing.get("direction"),
                "dataset_split": dataset_split or existing.get("dataset_split"),
                "annotation_source": annotation_source,
                "annotated_at": existing.get("annotated_at", now),
                "updated_at": now,
            }
            self._save()
            logger.info(
                "Zweitlabel gespeichert: %s = %s + %s",
                Path(file_path).name,
                primary_label,
                normalized_secondary,
            )

    def update_location(
        self,
        old_file_path: str | Path,
        new_file_path: str | Path,
        primary_label: Optional[str] = None,
        dataset_split: Optional[str] = None,
    ) -> None:
        """Aktualisiert Pfad, Hauptlabel und Split eines vorhandenen Eintrags.

        Args:
            old_file_path: Früherer Pfad der E-Mail.
            new_file_path: Neuer Pfad derselben E-Mail-Datei.
            primary_label: Optional aktualisierte Hauptklasse.
            dataset_split: Optional aktualisierter Datensatz-Split.

        Returns:
            None.
        """
        with self._write_lock():
            self._load_if_changed(force=True)
            entry = self._data["emails"].get(email_filename_id(old_file_path))
            if not isinstance(entry, dict):
                return
            entry["last_known_path"] = str(Path(new_file_path))
            if primary_label:
                old_primary = entry.get("primary_label")
                if entry.get("secondary_label") == primary_label and old_primary:
                    entry["secondary_label"] = old_primary
                entry["primary_label"] = primary_label
                entry["labels"] = [primary_label, entry["secondary_label"]]
            if dataset_split:
                entry["dataset_split"] = dataset_split
            entry["updated_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
            self._save()

    def matches_class(self, file_path: str | Path, email_class: str) -> bool:
        """Prüft, ob die E-Mail das angegebene manuelle Zweitlabel besitzt.

        Args:
            file_path: Pfad der E-Mail.
            email_class: Zu prüfende Klasse.

        Returns:
            ``True`` bei passendem Zweitlabel.
        """
        secondary_label = self.get_secondary_label(file_path)
        return bool(secondary_label and secondary_label.casefold() == email_class.casefold())
