"""Lokale Hintergrundanalyse für Teilnehmer-Vorschläge zu Outlook-Terminen."""

from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import json
import logging
from pathlib import Path
import re
import threading
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)
_STORE_LOCKS: dict[str, threading.RLock] = {}
_STORE_LOCKS_GUARD = threading.Lock()

TITLE_STOP_WORDS = {
    "besprechung", "call", "der", "die", "ein", "eine", "frau", "herr", "hr",
    "meeting", "mit", "termin", "und", "zur", "zum",
}
PERSON_PREFIX_PATTERN = re.compile(r"\b(?:Frau|Herr|Hr\.)\s+([A-ZÄÖÜ][A-Za-zÄÖÜäöüß-]{2,})\b")
CAPITALIZED_WORD_PATTERN = re.compile(r"\b[A-ZÄÖÜ][A-Za-zÄÖÜäöüß-]{2,}\b")
EMAIL_PATTERN = re.compile(r"[\w.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def appointment_key(appointment: dict[str, Any]) -> str:
    """Erzeugt einen stabilen Schlüssel für einen exportierten Termin.

    Args:
        appointment: Terminzeile aus ``appointments.md``.

    Returns:
        Stabiler SHA-256-Schlüssel oder die Outlook EntryID.
    """
    if appointment.get("entry_id"):
        return str(appointment["entry_id"])
    source = "\x1f".join(
        str(appointment.get(field, "")) for field in ("start", "subject", "participant")
    )
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def extract_person_names_and_terms(title: str) -> tuple[list[str], list[str]]:
    """Extrahiert wahrscheinliche Personennamen und fachliche Suchbegriffe.

    Args:
        title: Betreff des Termins.

    Returns:
        Tupel aus Personennamen und kontextgebenden Titelbegriffen.
    """
    names = PERSON_PREFIX_PATTERN.findall(title)
    if names:
        # Outlook-Betreffzeilen enthalten Namen gelegentlich kleingeschrieben.
        # Die Anrede ist trotzdem ein eindeutiger Namensanker.
        names = [name for name in names]
    if not names:
        capitalized = CAPITALIZED_WORD_PATTERN.findall(title)
        names = [word for word in capitalized if word.casefold() not in TITLE_STOP_WORDS][-1:]
    normalized_names = list(dict.fromkeys(name.casefold() for name in names))
    words = re.findall(r"[A-Za-zÄÖÜäöüß-]{4,}", title)
    terms = [
        word.casefold()
        for word in words
        if word.casefold() not in TITLE_STOP_WORDS
        and word.casefold() not in normalized_names
    ]
    return normalized_names, list(dict.fromkeys(terms))


def _mail_date(details: dict[str, Any], mail_path: Path, parser: Any) -> datetime:
    """Ermittelt ein belastbares Datum einer E-Mail.

    Args:
        details: Bereits gelesene Mail-Metadaten.
        mail_path: Pfad der E-Mail-Datei.
        parser: Lokaler MailParser.

    Returns:
        Datum der Nachricht oder Dateizeit als Fallback.
    """
    value = details.get("date")
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    if value:
        candidate = str(value).strip().replace("Z", "+00:00")
        try:
            return datetime.fromisoformat(candidate).replace(tzinfo=None)
        except ValueError:
            logger.debug("Nicht-ISO-Maildatum in %s: %s", mail_path, value)
    try:
        parsed_date = parser.get_email_date(mail_path)
        if isinstance(parsed_date, datetime):
            return parsed_date.replace(tzinfo=None)
    except Exception:
        logger.debug("Maildatum konnte nicht geparst werden: %s", mail_path, exc_info=True)
    return datetime.fromtimestamp(mail_path.stat().st_mtime)


def _person_values(details: dict[str, Any]) -> list[tuple[str, str]]:
    """Sammelt Namen und Adressen aller Kommunikationspartner einer Mail.

    Args:
        details: Mail-Metadaten des lokalen Parsers.

    Returns:
        Liste aus Anzeigename und E-Mail-Adresse.
    """
    values = [(str(details.get("from_name", "")), str(details.get("from_email", "")))]
    for field in ("to", "cc"):
        for recipient in details.get(field, []) or []:
            if isinstance(recipient, dict):
                values.append((str(recipient.get("name", "")), str(recipient.get("email", ""))))
            else:
                text = str(recipient)
                match = EMAIL_PATTERN.search(text)
                values.append((text, match.group(0) if match else ""))
    return values


def find_participant_suggestions(
    appointment: dict[str, Any],
    class_directory: Path,
    parser: Any,
    now: Optional[datetime] = None,
) -> list[dict[str, Any]]:
    """Sucht namentlich und thematisch passende Personen in aktuellen Klassenmails.

    Args:
        appointment: Teilnehmerloser, bereits klassifizierter Termin.
        class_directory: Archivordner der erkannten E-Mail-Klasse.
        parser: Lokaler Parser für MSG- und EML-Dateien.
        now: Optionaler Referenzzeitpunkt für reproduzierbare Tests.

    Returns:
        Nach Evidenz sortierte Personenvorschläge.
    """
    if str(appointment.get("participant", "")).strip() or not class_directory.exists():
        return []
    subject = str(appointment.get("subject", ""))
    names, terms = extract_person_names_and_terms(subject)
    if not names:
        return []
    cutoff = (now or datetime.now()) - timedelta(days=31)
    candidates: dict[str, dict[str, Any]] = {}
    mail_files = list(class_directory.rglob("*.msg")) + list(class_directory.rglob("*.eml"))
    logger.info(
        "Teilnehmer-Suchkriterien: Betreff=%r, identifizierte Namen=%s, Suchbegriffe=%s, "
        "durchsuchte Ordner=[%s], Maildateien insgesamt=%d",
        subject,
        names,
        terms,
        class_directory,
        len(mail_files),
    )
    name_match_mail_count = 0
    term_match_mail_count = 0
    both_match_mail_count = 0
    for mail_path in mail_files:
        try:
            details = parser.get_email_details(mail_path)
            if _mail_date(details, mail_path, parser) < cutoff:
                continue
            searchable_content = " ".join(
                str(details.get(field, "")) for field in ("subject", "body")
            ).casefold()
            matched_terms = [term for term in terms if term in searchable_content]
            person_values = _person_values(details)
            mail_has_name = any(
                name in f"{display_name} {email}".casefold()
                for display_name, email in person_values
                for name in names
            )
            if mail_has_name:
                name_match_mail_count += 1
            if matched_terms:
                term_match_mail_count += 1
            if mail_has_name and matched_terms:
                both_match_mail_count += 1
            for display_name, email in person_values:
                person_content = f"{display_name} {email}".casefold()
                matched_name = next((name for name in names if name in person_content), "")
                if not matched_name or not email or not matched_terms:
                    continue
                normalized_email = email.casefold()
                candidate = candidates.setdefault(normalized_email, {
                    "name": display_name.strip() or matched_name.title(),
                    "email": normalized_email,
                    "matched_name": matched_name.title(),
                    "matched_terms": set(),
                    "evidence": [],
                    "score": 0,
                })
                candidate["matched_terms"].update(matched_terms)
                candidate["evidence"].append({
                    "date": _mail_date(details, mail_path, parser).isoformat(timespec="minutes"),
                    "subject": str(details.get("subject", "")),
                    "path": str(mail_path),
                })
                candidate["score"] += 1 + len(matched_terms)
        except Exception:
            logger.warning("Mail für Termin-Teilnehmervorschlag übersprungen: %s", mail_path, exc_info=True)
    result = []
    for candidate in candidates.values():
        candidate["matched_terms"] = sorted(candidate["matched_terms"])
        candidate["evidence"] = candidate["evidence"][:5]
        result.append(candidate)
    logger.info(
        "Teilnehmer-Suchstatistik: Ordner=%s, Mails insgesamt=%d, Mails mit Name(n)=%d, "
        "Mails mit anderem Suchbegriff=%d, Mails mit Name und Suchbegriff=%d, "
        "final ausgewählte Personen=%d",
        class_directory,
        len(mail_files),
        name_match_mail_count,
        term_match_mail_count,
        both_match_mail_count,
        len(result),
    )
    return sorted(result, key=lambda item: (-item["score"], item["email"]))


class AppointmentSuggestionStore:
    """Persistiert analysierte Termine, Vorschläge und Hinzufügungen lokal."""

    def __init__(self, path: Path) -> None:
        """Initialisiert den JSON-Speicher.

        Args:
            path: Pfad zur lokalen Historien-Datei.

        Returns:
            None.
        """
        self.path = path
        resolved_path = str(path.resolve())
        with _STORE_LOCKS_GUARD:
            self._lock = _STORE_LOCKS.setdefault(resolved_path, threading.RLock())

    def load(self) -> dict[str, Any]:
        """Liest die Historie fehlertolerant.

        Returns:
            Persistierte Termin-Historie.
        """
        with self._lock:
            if not self.path.exists():
                return {"appointments": {}}
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                return data if isinstance(data, dict) else {"appointments": {}}
            except (OSError, json.JSONDecodeError):
                logger.warning("Termin-Vorschlagshistorie konnte nicht gelesen werden: %s", self.path, exc_info=True)
                return {"appointments": {}}

    def get(self, appointment: dict[str, Any]) -> Optional[dict[str, Any]]:
        """Liefert den gespeicherten Datensatz eines Termins.

        Args:
            appointment: Gesuchter Termin.

        Returns:
            Gespeicherter Datensatz oder ``None``.
        """
        return self.load().get("appointments", {}).get(appointment_key(appointment))

    def save_analysis(
        self,
        appointment: dict[str, Any],
        suggestions: list[dict[str, Any]],
    ) -> None:
        """Speichert Abschluss und Ergebnis einer Hintergrundanalyse.

        Args:
            appointment: Analysierter Termin.
            suggestions: Gefundene Personenvorschläge.

        Returns:
            None.
        """
        with self._lock:
            data = self.load()
            appointments = data.setdefault("appointments", {})
            previous = appointments.get(appointment_key(appointment), {})
            appointments[appointment_key(appointment)] = {
                "subject": appointment.get("subject", ""),
                "start": appointment.get("start", ""),
                "email_class": appointment.get("email_class", ""),
                "analyzed_at": datetime.now().isoformat(timespec="seconds"),
                "suggestions": suggestions,
                "added": previous.get("added", []),
            }
            self._write(data)

    def mark_added(self, appointment: dict[str, Any], suggestion: dict[str, Any]) -> None:
        """Merkt eine erfolgreich zum Termin hinzugefügte Person.

        Args:
            appointment: Geänderter Termin.
            suggestion: Hinzugefügter Personenvorschlag.

        Returns:
            None.
        """
        with self._lock:
            data = self.load()
            record = data.setdefault("appointments", {}).setdefault(appointment_key(appointment), {})
            added = record.setdefault("added", [])
            if not any(item.get("email") == suggestion.get("email") for item in added):
                added.append({
                    "name": suggestion.get("name", ""),
                    "email": suggestion.get("email", ""),
                    "added_at": datetime.now().isoformat(timespec="seconds"),
                })
            self._write(data)

    def _write(self, data: dict[str, Any]) -> None:
        """Schreibt die Historie atomar.

        Args:
            data: Vollständiger Speicherinhalt.

        Returns:
            None.
        """
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = self.path.with_name(
            f"{self.path.stem}.{threading.get_ident()}.tmp"
        )
        temporary_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary_path.replace(self.path)


def add_outlook_appointment_participant(
    appointment: dict[str, Any],
    email: str,
    dispatch: Optional[Callable[[str], Any]] = None,
) -> tuple[bool, str]:
    """Fügt einem eindeutig exportierten Outlook-Termin einen Teilnehmer hinzu.

    Args:
        appointment: Termin mit ``entry_id`` und optionaler ``store_id``.
        email: Hinzuzufügende SMTP-Adresse.
        dispatch: Optional injizierte COM-Factory für Tests.

    Returns:
        Erfolgsstatus und deutschsprachige Statusmeldung.
    """
    entry_id = str(appointment.get("entry_id", "")).strip()
    if not entry_id:
        return False, "Der Terminexport enthält noch keine Outlook EntryID. Bitte Termine neu exportieren."
    try:
        if dispatch is None:
            import win32com.client

            dispatch = win32com.client.Dispatch
        namespace = dispatch("Outlook.Application").GetNamespace("MAPI")
        store_id = str(appointment.get("store_id", "")).strip()
        item = namespace.GetItemFromID(entry_id, store_id) if store_id else namespace.GetItemFromID(entry_id)
        recipient = item.Recipients.Add(email)
        recipient.Type = 1
        if not recipient.Resolve():
            return False, f"Outlook konnte die Adresse {email} nicht auflösen."
        item.Save()
        return True, f"{email} wurde dem Termin hinzugefügt."
    except Exception as error:
        logger.exception("Teilnehmer konnte Outlook-Termin nicht hinzugefügt werden.")
        return False, f"Teilnehmer konnte nicht hinzugefügt werden: {error}"
