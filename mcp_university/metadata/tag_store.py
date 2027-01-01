"""SQLite-Speicher für temporäre und finale E-Mail-Tags sowie Äquivalenzlisten."""

from __future__ import annotations

import logging
import sqlite3
import time
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)


def normalize_tag_key(tag: str) -> str:
    """Erzeugt einen normalisierten Vergleichsschlüssel für ein Tag.

    Args:
        tag: Ursprünglicher Tag-Text.

    Returns:
        Kleingeschriebener, whitespace-bereinigter Vergleichsschlüssel.
    """
    return " ".join(tag.strip().split()).casefold()


class EmailTagStore:
    """Persistente SQLite-Datenbank für E-Mail-Tags und Tag-Äquivalenzlisten.

    Temporäre Tags (``is_final = 0``) werden während der Vorschlagsphase
    gespeichert und beim Anwenden der vom Nutzer freigegebenen Tags
    vollständig durch finale Tags (``is_final = 1``) überschrieben.
    """

    def __init__(self, db_path: Path) -> None:
        """Initialisiert den Speicher und legt das Datenbankschema bei Bedarf an.

        Args:
            db_path: Pfad zur SQLite-Datenbankdatei.

        Returns:
            None.
        """
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        """Erstellt eine SQLite-Verbindung mit aktivierten Fremdschlüsseln.

        Returns:
            sqlite3.Connection: Neue Datenbankverbindung.
        """
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _init_db(self) -> None:
        """Erstellt alle benötigten Tabellen, falls sie noch nicht existieren.

        Returns:
            None.
        """
        with self._get_connection() as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS tagged_emails (
                    email_id TEXT PRIMARY KEY,
                    file_path TEXT NOT NULL,
                    email_class TEXT NOT NULL,
                    subject TEXT NOT NULL DEFAULT '',
                    mail_date TEXT NOT NULL DEFAULT '',
                    tag_status TEXT NOT NULL DEFAULT 'temporary',
                    updated_at REAL NOT NULL
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS email_tags (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email_id TEXT NOT NULL,
                    tag TEXT NOT NULL,
                    position INTEGER NOT NULL DEFAULT 0,
                    is_final INTEGER NOT NULL DEFAULT 0,
                    updated_at REAL NOT NULL,
                    UNIQUE(email_id, tag),
                    FOREIGN KEY(email_id) REFERENCES tagged_emails(email_id) ON DELETE CASCADE
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS tag_equivalence (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email_class TEXT NOT NULL,
                    old_tag TEXT NOT NULL,
                    old_tag_normalized TEXT NOT NULL,
                    new_tag TEXT NOT NULL,
                    updated_at REAL NOT NULL,
                    UNIQUE(email_class, old_tag_normalized)
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS tag_suggestion_runs (
                    email_class TEXT PRIMARY KEY,
                    class_dir TEXT NOT NULL,
                    mail_count INTEGER NOT NULL DEFAULT 0,
                    total_temp_tags INTEGER NOT NULL DEFAULT 0,
                    unique_temp_tags INTEGER NOT NULL DEFAULT 0,
                    suggestions_path TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'suggested',
                    updated_at REAL NOT NULL
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS cluster_tag_equivalence (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    cluster_name TEXT NOT NULL,
                    email_class TEXT NOT NULL,
                    class_tag TEXT NOT NULL,
                    class_tag_normalized TEXT NOT NULL,
                    cluster_tag TEXT NOT NULL,
                    updated_at REAL NOT NULL,
                    UNIQUE(cluster_name, email_class, class_tag_normalized)
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS cluster_tag_suggestion_runs (
                    cluster_name TEXT PRIMARY KEY,
                    composition_hash TEXT NOT NULL,
                    suggestions_path TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'suggested',
                    updated_at REAL NOT NULL
                )
                """
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_tagged_emails_class_status ON tagged_emails(email_class, tag_status)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_email_tags_email_id ON email_tags(email_id)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_tag_equivalence_class ON tag_equivalence(email_class)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_cluster_tag_equivalence ON cluster_tag_equivalence(cluster_name, email_class)"
            )
            connection.commit()

    def save_temporary_tags(
        self,
        email_id: str,
        file_path: str,
        email_class: str,
        tags: list[str],
        subject: str = "",
        mail_date: str = "",
    ) -> None:
        """Speichert temporäre Tags für eine E-Mail und ersetzt frühere Einträge.

        Args:
            email_id: Stabile E-Mail-ID (z. B. ``email_filename_id``).
            file_path: Absoluter Dateipfad der E-Mail.
            email_class: Name der E-Mailklasse.
            tags: Liste der vorgeschlagenen temporären Tags.
            subject: Optionaler Betreff der E-Mail.
            mail_date: Optionales ISO-Datum der E-Mail.

        Returns:
            None.
        """
        now = time.time()
        unique_tags = self._deduplicate_preserving_order(tags)
        with self._get_connection() as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                INSERT INTO tagged_emails (
                    email_id, file_path, email_class, subject, mail_date, tag_status, updated_at
                )
                VALUES (?, ?, ?, ?, ?, 'temporary', ?)
                ON CONFLICT(email_id) DO UPDATE SET
                    file_path = excluded.file_path,
                    email_class = excluded.email_class,
                    subject = excluded.subject,
                    mail_date = excluded.mail_date,
                    tag_status = 'temporary',
                    updated_at = excluded.updated_at
                """,
                (email_id, file_path, email_class, subject, mail_date, now),
            )
            cursor.execute("DELETE FROM email_tags WHERE email_id = ?", (email_id,))
            for position, tag in enumerate(unique_tags):
                cursor.execute(
                    """
                    INSERT INTO email_tags (email_id, tag, position, is_final, updated_at)
                    VALUES (?, ?, ?, 0, ?)
                    """,
                    (email_id, tag, position, now),
                )
            connection.commit()

    def replace_with_final_tags(self, email_id: str, final_tags: list[str]) -> None:
        """Überschreibt temporäre Tags einer E-Mail durch die finalen Tags.

        Args:
            email_id: Stabile E-Mail-ID.
            final_tags: Liste der freigegebenen, bereits gemappten Tags.

        Returns:
            None.
        """
        now = time.time()
        unique_tags = self._deduplicate_preserving_order(final_tags)
        with self._get_connection() as connection:
            cursor = connection.cursor()
            cursor.execute("DELETE FROM email_tags WHERE email_id = ?", (email_id,))
            for position, tag in enumerate(unique_tags):
                cursor.execute(
                    """
                    INSERT INTO email_tags (email_id, tag, position, is_final, updated_at)
                    VALUES (?, ?, ?, 1, ?)
                    """,
                    (email_id, tag, position, now),
                )
            cursor.execute(
                """
                UPDATE tagged_emails
                SET tag_status = 'final', updated_at = ?
                WHERE email_id = ?
                """,
                (now, email_id),
            )
            connection.commit()

    def get_email_tags(self, email_id: str) -> Optional[dict[str, Any]]:
        """Liest Metadaten und aktuelle Tags einer einzelnen E-Mail.

        Args:
            email_id: Stabile E-Mail-ID.

        Returns:
            Dictionary mit E-Mail-Metadaten und Tag-Liste oder ``None``.
        """
        with self._get_connection() as connection:
            cursor = connection.cursor()
            email_row = cursor.execute(
                """
                SELECT email_id, file_path, email_class, subject, mail_date, tag_status, updated_at
                FROM tagged_emails
                WHERE email_id = ?
                """,
                (email_id,),
            ).fetchone()
            if email_row is None:
                return None
            tag_rows = cursor.execute(
                """
                SELECT tag, is_final
                FROM email_tags
                WHERE email_id = ?
                ORDER BY position ASC, id ASC
                """,
                (email_id,),
            ).fetchall()
            return {
                "email_id": email_row["email_id"],
                "file_path": email_row["file_path"],
                "email_class": email_row["email_class"],
                "subject": email_row["subject"],
                "mail_date": email_row["mail_date"],
                "tag_status": email_row["tag_status"],
                "updated_at": email_row["updated_at"],
                "tags": [row["tag"] for row in tag_rows],
                "is_final": bool(email_row["tag_status"] == "final"),
            }

    def get_emails_with_temporary_tags(self, email_class: str) -> list[dict[str, Any]]:
        """Liefert alle E-Mails einer Klasse, deren Tags noch temporär sind.

        Args:
            email_class: Name der E-Mailklasse.

        Returns:
            Liste von Dictionaries mit ``email_id``, ``file_path``, ``subject``,
            ``mail_date`` und ``tags``.
        """
        return self._get_emails_by_class(email_class, tag_status="temporary")

    def get_emails_for_class(
        self,
        email_class: str,
        only_final: bool = False,
    ) -> list[dict[str, Any]]:
        """Liefert alle gespeicherten E-Mail-Tageinträge einer Klasse.

        Args:
            email_class: Name der E-Mailklasse.
            only_final: Wenn ``True``, nur E-Mails mit finalen Tags zurückgeben.

        Returns:
            Liste der E-Mail-Tageinträge.
        """
        status_filter = "final" if only_final else None
        return self._get_emails_by_class(email_class, tag_status=status_filter)

    def _get_emails_by_class(
        self,
        email_class: str,
        tag_status: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """Liest E-Mails einer Klasse optional gefiltert nach Tag-Status.

        Args:
            email_class: Name der E-Mailklasse.
            tag_status: Optionaler Statusfilter (``temporary`` oder ``final``).

        Returns:
            Liste der passenden E-Mail-Tageinträge.
        """
        with self._get_connection() as connection:
            cursor = connection.cursor()
            if tag_status is not None:
                email_rows = cursor.execute(
                    """
                    SELECT email_id, file_path, email_class, subject, mail_date, tag_status, updated_at
                    FROM tagged_emails
                    WHERE email_class = ? AND tag_status = ?
                    ORDER BY mail_date DESC, file_path ASC
                    """,
                    (email_class, tag_status),
                ).fetchall()
            else:
                email_rows = cursor.execute(
                    """
                    SELECT email_id, file_path, email_class, subject, mail_date, tag_status, updated_at
                    FROM tagged_emails
                    WHERE email_class = ?
                    ORDER BY mail_date DESC, file_path ASC
                    """,
                    (email_class,),
                ).fetchall()

            results: list[dict[str, Any]] = []
            for email_row in email_rows:
                tag_rows = cursor.execute(
                    """
                    SELECT tag
                    FROM email_tags
                    WHERE email_id = ?
                    ORDER BY position ASC, id ASC
                    """,
                    (email_row["email_id"],),
                ).fetchall()
                results.append(
                    {
                        "email_id": email_row["email_id"],
                        "file_path": email_row["file_path"],
                        "email_class": email_row["email_class"],
                        "subject": email_row["subject"],
                        "mail_date": email_row["mail_date"],
                        "tag_status": email_row["tag_status"],
                        "updated_at": email_row["updated_at"],
                        "tags": [row["tag"] for row in tag_rows],
                    }
                )
            return results

    def save_tag_equivalence(
        self,
        email_class: str,
        equivalence_map: dict[str, list[str]],
    ) -> None:
        """Speichert die Äquivalenzliste ``neues_tag -> [alte_tags]`` einer Klasse.

        Args:
            email_class: Name der E-Mailklasse.
            equivalence_map: Zuordnung von neuem Tag zu Liste alter Tags.

        Returns:
            None.
        """
        now = time.time()
        with self._get_connection() as connection:
            cursor = connection.cursor()
            cursor.execute("DELETE FROM tag_equivalence WHERE email_class = ?", (email_class,))
            for new_tag, old_tags in equivalence_map.items():
                cleaned_new_tag = " ".join(new_tag.strip().split())
                if not cleaned_new_tag:
                    continue
                for old_tag in old_tags:
                    cleaned_old_tag = " ".join(old_tag.strip().split())
                    if not cleaned_old_tag:
                        continue
                    old_key = normalize_tag_key(cleaned_old_tag)
                    cursor.execute(
                        """
                        INSERT INTO tag_equivalence (
                            email_class, old_tag, old_tag_normalized, new_tag, updated_at
                        )
                        VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT(email_class, old_tag_normalized) DO UPDATE SET
                            old_tag = excluded.old_tag,
                            new_tag = excluded.new_tag,
                            updated_at = excluded.updated_at
                        """,
                        (email_class, cleaned_old_tag, old_key, cleaned_new_tag, now),
                    )
            connection.commit()

    def get_tag_equivalence_inverted(self, email_class: str) -> dict[str, str]:
        """Liefert die Zuordnung ``altes_tag_normalisiert -> neues_tag`` einer Klasse.

        Args:
            email_class: Name der E-Mailklasse.

        Returns:
            Dictionary von normalisiertem alten Tag auf das neue finale Tag.
        """
        with self._get_connection() as connection:
            cursor = connection.cursor()
            rows = cursor.execute(
                """
                SELECT old_tag_normalized, new_tag
                FROM tag_equivalence
                WHERE email_class = ?
                """,
                (email_class,),
            ).fetchall()
            return {row["old_tag_normalized"]: row["new_tag"] for row in rows}

    def save_cluster_tag_equivalence(
        self,
        cluster_name: str,
        equivalence_map: dict[str, list[tuple[str, str]]],
    ) -> None:
        """Speichert das Mapping von Klassen-Tags auf Tags eines Clusters.

        Args:
            cluster_name: Anzeigename des Clusters.
            equivalence_map: Zuordnung ``cluster_tag -> [(klasse, klassen_tag)]``.

        Returns:
            None.
        """
        now = time.time()
        with self._get_connection() as connection:
            connection.execute(
                "DELETE FROM cluster_tag_equivalence WHERE cluster_name = ?",
                (cluster_name,),
            )
            for cluster_tag, class_tags in equivalence_map.items():
                for email_class, class_tag in class_tags:
                    connection.execute(
                        """
                        INSERT INTO cluster_tag_equivalence (
                            cluster_name, email_class, class_tag, class_tag_normalized,
                            cluster_tag, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            cluster_name,
                            email_class,
                            class_tag,
                            normalize_tag_key(class_tag),
                            cluster_tag,
                            now,
                        ),
                    )
            connection.commit()

    def get_cluster_tag_equivalence_inverted(
        self,
        cluster_name: str,
    ) -> dict[tuple[str, str], str]:
        """Liest das Klassen-Tag-Mapping eines Clusters invertiert.

        Args:
            cluster_name: Anzeigename des Clusters.

        Returns:
            Zuordnung ``(klasse, normalisiertes_klassen_tag) -> cluster_tag``.
        """
        with self._get_connection() as connection:
            rows = connection.execute(
                """
                SELECT email_class, class_tag_normalized, cluster_tag
                FROM cluster_tag_equivalence
                WHERE cluster_name = ?
                """,
                (cluster_name,),
            ).fetchall()
            return {
                (row["email_class"], row["class_tag_normalized"]): row["cluster_tag"]
                for row in rows
            }

    def record_cluster_suggestion_run(
        self,
        cluster_name: str,
        composition_hash: str,
        suggestions_path: str,
        status: str = "suggested",
    ) -> None:
        """Speichert Zustand und Zusammensetzung eines Cluster-Tag-Laufs.

        Args:
            cluster_name: Anzeigename des Clusters.
            composition_hash: Stabiler Hash der sortierten Klassenliste.
            suggestions_path: Pfad zur Cluster-Vorschlagsdatei.
            status: Aktueller Laufstatus.

        Returns:
            None.
        """
        with self._get_connection() as connection:
            connection.execute(
                """
                INSERT INTO cluster_tag_suggestion_runs (
                    cluster_name, composition_hash, suggestions_path, status, updated_at
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(cluster_name) DO UPDATE SET
                    composition_hash = excluded.composition_hash,
                    suggestions_path = excluded.suggestions_path,
                    status = excluded.status,
                    updated_at = excluded.updated_at
                """,
                (cluster_name, composition_hash, suggestions_path, status, time.time()),
            )
            connection.commit()

    def get_cluster_suggestion_run(self, cluster_name: str) -> Optional[dict[str, Any]]:
        """Liest den letzten Vorschlagslauf eines Clusters.

        Args:
            cluster_name: Anzeigename des Clusters.

        Returns:
            Laufdaten oder ``None``.
        """
        with self._get_connection() as connection:
            row = connection.execute(
                "SELECT * FROM cluster_tag_suggestion_runs WHERE cluster_name = ?",
                (cluster_name,),
            ).fetchone()
            return dict(row) if row is not None else None

    def record_suggestion_run(
        self,
        email_class: str,
        class_dir: str,
        mail_count: int,
        total_temp_tags: int,
        unique_temp_tags: int,
        suggestions_path: str,
        status: str = "suggested",
    ) -> None:
        """Speichert Metadaten eines Vorschlags- oder Anwendungsdurchlaufs.

        Args:
            email_class: Name der E-Mailklasse.
            class_dir: Pfad des E-Mailklassen-Ordners.
            mail_count: Anzahl analysierter E-Mails.
            total_temp_tags: Gesamtzahl erzeugter temporärer Tags.
            unique_temp_tags: Anzahl eindeutiger temporärer Tags.
            suggestions_path: Pfad zur ``.tags_suggestions.md``.
            status: Laufstatus (``suggested`` oder ``applied``).

        Returns:
            None.
        """
        now = time.time()
        with self._get_connection() as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                INSERT INTO tag_suggestion_runs (
                    email_class, class_dir, mail_count, total_temp_tags,
                    unique_temp_tags, suggestions_path, status, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(email_class) DO UPDATE SET
                    class_dir = excluded.class_dir,
                    mail_count = excluded.mail_count,
                    total_temp_tags = excluded.total_temp_tags,
                    unique_temp_tags = excluded.unique_temp_tags,
                    suggestions_path = excluded.suggestions_path,
                    status = excluded.status,
                    updated_at = excluded.updated_at
                """,
                (
                    email_class,
                    class_dir,
                    mail_count,
                    total_temp_tags,
                    unique_temp_tags,
                    suggestions_path,
                    status,
                    now,
                ),
            )
            connection.commit()

    def mark_class_applied(self, email_class: str) -> None:
        """Markiert eine E-Mailklasse als final getaggt.

        Args:
            email_class: Name der E-Mailklasse.

        Returns:
            None.
        """
        now = time.time()
        with self._get_connection() as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                UPDATE tag_suggestion_runs
                SET status = 'applied', updated_at = ?
                WHERE email_class = ?
                """,
                (now, email_class),
            )
            connection.commit()

    def mark_class_reviewed(self, email_class: str) -> None:
        """Speichert den Prüfzeitpunkt einer Vorschlagsdatei ohne Freigaben.

        Args:
            email_class: Name der E-Mailklasse.

        Returns:
            None.
        """
        with self._get_connection() as connection:
            connection.execute(
                """
                UPDATE tag_suggestion_runs
                SET status = 'reviewed_no_approvals', updated_at = ?
                WHERE email_class = ?
                """,
                (time.time(), email_class),
            )
            connection.commit()

    def get_suggestion_run(self, email_class: str) -> Optional[dict[str, Any]]:
        """Liest den letzten Laufstatus einer E-Mailklasse.

        Args:
            email_class: Name der E-Mailklasse.

        Returns:
            Dictionary mit Laufmetadaten oder ``None``.
        """
        with self._get_connection() as connection:
            cursor = connection.cursor()
            row = cursor.execute(
                """
                SELECT email_class, class_dir, mail_count, total_temp_tags,
                       unique_temp_tags, suggestions_path, status, updated_at
                FROM tag_suggestion_runs
                WHERE email_class = ?
                """,
                (email_class,),
            ).fetchone()
            return dict(row) if row is not None else None

    @staticmethod
    def _deduplicate_preserving_order(tags: list[str]) -> list[str]:
        """Entfernt doppelte Tags ohne Groß-/Kleinschreibungs-Unterschied.

        Args:
            tags: Eingabeliste von Tags.

        Returns:
            Eindeutige Liste in ursprünglicher Reihenfolge.
        """
        result: list[str] = []
        seen: set[str] = set()
        for tag in tags:
            cleaned = " ".join(str(tag).strip().split())
            if not cleaned:
                continue
            key = normalize_tag_key(cleaned)
            if key in seen:
                continue
            seen.add(key)
            result.append(cleaned)
        return result
