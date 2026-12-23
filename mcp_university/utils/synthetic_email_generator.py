"""Erzeugung synthetischer E-Mails für E-Mail-Klassen."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Literal

from llm_client import LLMClient

from mcp_university.config import Config, get_config
from mcp_university.utils.anonymizer import Anonymizer

logger = logging.getLogger(__name__)

EmailDirection = Literal["Inbox", "SentItems"]
INVALID_FILENAME_CHARACTERS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


@dataclass(frozen=True)
class GeneratedEmail:
    """Inhalt und Ablageinformationen einer synthetischen E-Mail.

    Args:
        subject: Betreff der E-Mail.
        body: Textkörper der E-Mail.
        direction: Ablagerichtung der E-Mail.
        timestamp: Zeitstempel für Metadaten und Dateiname.
    """

    subject: str
    body: str
    direction: EmailDirection
    timestamp: datetime


def default_documents_directory() -> Path:
    """Ermittelt den üblichen Dokumente-Ordner des aktuellen Benutzers.

    Returns:
        Path: Standardpfad für die generierten E-Mail-Klassen.
    """
    return Path.home() / "Documents"


def sanitize_path_component(value: str, fallback: str) -> str:
    """Bereinigt einen Wert für die Verwendung als Windows-Pfadkomponente.

    Args:
        value: Zu bereinigender Text.
        fallback: Ersatzwert bei leerem Ergebnis.

    Returns:
        str: Sichere Pfadkomponente ohne reservierte Abschlusszeichen.
    """
    sanitized_value = INVALID_FILENAME_CHARACTERS.sub("_", value).strip().rstrip(". ")
    return sanitized_value or fallback


def parse_generated_emails(response: str, expected_count: int) -> list[dict[str, str]]:
    """Liest die E-Mail-Liste aus einer JSON-Modellantwort.

    Args:
        response: Unverarbeitete Modellantwort.
        expected_count: Erwartete Anzahl von E-Mails.

    Returns:
        list[dict[str, str]]: Validierte Betreff-/Text-Paare.

    Raises:
        ValueError: Wenn die Antwort kein passendes JSON-Objekt enthält.
    """
    response_text = (response or "").strip().lstrip("\ufeff")
    if response_text.startswith("```"):
        first_newline = response_text.find("\n")
        last_fence = response_text.rfind("```")
        if first_newline >= 0 and last_fence > first_newline:
            response_text = response_text[first_newline + 1:last_fence].strip()
    object_start = response_text.find("{")
    if object_start < 0:
        raise ValueError("Die Modellantwort enthält kein JSON-Objekt.")
    try:
        payload, _ = json.JSONDecoder().raw_decode(response_text[object_start:])
    except json.JSONDecodeError as exc:
        raise ValueError("Die Modellantwort enthält ungültiges JSON.") from exc
    raw_emails = payload.get("emails") if isinstance(payload, dict) else None
    if not isinstance(raw_emails, list) or len(raw_emails) != expected_count:
        raise ValueError(f"Das Modell muss genau {expected_count} E-Mails zurückgeben.")
    emails: list[dict[str, str]] = []
    for raw_email in raw_emails:
        if not isinstance(raw_email, dict):
            raise ValueError("Ein E-Mail-Eintrag ist kein JSON-Objekt.")
        subject = str(raw_email.get("subject", "")).strip()
        body = str(raw_email.get("body", "")).strip()
        if not subject or not body:
            raise ValueError("Jede E-Mail benötigt Betreff und Textkörper.")
        emails.append({"subject": subject, "body": body})
    return emails


class SyntheticEmailGenerator:
    """Erzeugt synthetische E-Mail-Texte und speichert sie als Outlook-MSG."""

    def __init__(
        self,
        config: Config | None = None,
        client: LLMClient | None = None,
        anonymizer: Anonymizer | None = None,
        outlook_factory: Callable[[], Any] | None = None,
    ) -> None:
        """Initialisiert Modell-, Datenschutz- und Outlook-Abhängigkeiten.

        Args:
            config: Anwendungskonfiguration. Defaults to None.
            client: Optionaler vorkonfigurierter LLM-Client. Defaults to None.
            anonymizer: Optionaler lokaler Anonymisierer. Defaults to None.
            outlook_factory: Optionale Factory für die Outlook-Anwendung. Defaults to None.

        Returns:
            None
        """
        self.config = config or get_config()
        self._client = client
        self._anonymizer = anonymizer
        self._outlook_factory = outlook_factory

    @property
    def client(self) -> LLMClient:
        """Lädt den in ``models.yaml`` unter ``okf`` konfigurierten Client.

        Returns:
            LLMClient: Konfigurierter Cloud- oder lokaler Modellclient.
        """
        if self._client is None:
            okf_config = self.config.okf
            self._client = LLMClient(
                api_choice=okf_config.provider,
                llm=okf_config.model,
                ollama_host=okf_config.base_url,
                temperature=okf_config.temperature,
                max_tokens=okf_config.max_tokens,
                secrets_path=str(self.config.config_dir / "secrets.env"),
            )
        return self._client

    @property
    def anonymizer(self) -> Anonymizer:
        """Lädt den lokalen Anonymisierer verzögert.

        Returns:
            Anonymizer: Lokal arbeitender Anonymisierungsdienst.
        """
        if self._anonymizer is None:
            self._anonymizer = Anonymizer()
        return self._anonymizer

    def generate_and_save(
        self,
        email_class: str,
        topic: str,
        student_name: str,
        student_email: str,
        count: int,
        directions: list[EmailDirection],
        output_directory: Path,
    ) -> list[Path]:
        """Erzeugt E-Mails für alle Richtungen und speichert echte MSG-Dateien.

        Args:
            email_class: Name der E-Mail-Klasse.
            topic: Inhaltliches Thema der E-Mails.
            student_name: Anzeigename der studentischen Person.
            student_email: E-Mail-Adresse der studentischen Person.
            count: Anzahl je ausgewählter Richtung zwischen eins und fünf.
            directions: Ausgewählte Zielrichtungen.
            output_directory: Basisordner der Klassenstruktur.

        Returns:
            list[Path]: Pfade aller gespeicherten MSG-Dateien.

        Raises:
            ValueError: Bei unvollständigen oder ungültigen Eingaben.
        """
        self._validate_inputs(email_class, topic, student_name, student_email, count, directions)
        generated_emails: list[GeneratedEmail] = []
        initial_timestamp = datetime.now().replace(microsecond=0)
        for direction_index, direction in enumerate(directions):
            direction_emails = self._generate_direction(
                email_class,
                topic,
                student_name,
                student_email,
                count,
                direction,
            )
            for email_index, email_data in enumerate(direction_emails):
                generated_emails.append(
                    GeneratedEmail(
                        subject=email_data["subject"],
                        body=email_data["body"],
                        direction=direction,
                        timestamp=initial_timestamp + timedelta(
                            seconds=(direction_index * count) + email_index
                        ),
                    )
                )
        return self._save_messages(
            generated_emails,
            email_class,
            student_name,
            student_email,
            Path(output_directory),
        )

    @staticmethod
    def _validate_inputs(
        email_class: str,
        topic: str,
        student_name: str,
        student_email: str,
        count: int,
        directions: list[EmailDirection],
    ) -> None:
        """Validiert die Benutzereingaben.

        Args:
            email_class: Name der E-Mail-Klasse.
            topic: E-Mail-Thema.
            student_name: Name der studentischen Person.
            student_email: E-Mail-Adresse der studentischen Person.
            count: Anzahl je Richtung.
            directions: Ausgewählte Richtungen.

        Returns:
            None

        Raises:
            ValueError: Wenn mindestens eine Eingabe ungültig ist.
        """
        if not all(value.strip() for value in (email_class, topic, student_name, student_email)):
            raise ValueError("E-Mail-Klasse, Thema, Studierendenname und E-Mail-Adresse sind erforderlich.")
        if not 1 <= int(count) <= 5:
            raise ValueError("k muss zwischen 1 und 5 liegen.")
        if not directions:
            raise ValueError("Mindestens eine Richtung muss ausgewählt sein.")
        if "@" not in student_email:
            raise ValueError("Die E-Mail-Adresse der studentischen Person ist ungültig.")

    def _generate_direction(
        self,
        email_class: str,
        topic: str,
        student_name: str,
        student_email: str,
        count: int,
        direction: EmailDirection,
    ) -> list[dict[str, str]]:
        """Erzeugt die Texte für genau eine Kommunikationsrichtung.

        Args:
            email_class: Name der E-Mail-Klasse.
            topic: Inhaltliches Thema.
            student_name: Name der studentischen Person.
            student_email: E-Mail-Adresse der studentischen Person.
            count: Anzahl zu erzeugender E-Mails.
            direction: Inbox oder SentItems.

        Returns:
            list[dict[str, str]]: Erzeugte Betreff-/Text-Paare.
        """
        user_name = self.config.user.name
        user_email = self.config.user.email
        direction_text = (
            f"{student_name} <{student_email}> schreibt an "
            f"{user_name} <{user_email}>."
            if direction == "Inbox"
            else f"{user_name} <{user_email}> schreibt an "
            f"{student_name} <{student_email}>."
        )
        prompt = (
            f"Erzeuge genau {count} realistische, voneinander verschiedene deutschsprachige "
            f"Hochschul-E-Mails der Klasse '{email_class}' zum Thema '{topic}'. "
            f"{direction_text} Formuliere vollständige E-Mails mit Anrede und Grußformel. "
            "Erfinde keine weiteren personenbezogenen Daten. Antworte ausschließlich als JSON "
            "im Format {\"emails\": [{\"subject\": \"...\", \"body\": \"...\"}]} und "
            f"liefere genau {count} Listeneinträge."
        )
        anonymized_prompt = self.anonymizer.anonymize(
            prompt,
            student_name,
            student_email,
            user_name,
            user_email,
        )
        response = self.client.chat_completion([
            {
                "role": "system",
                "content": (
                    "Du erzeugst synthetische Trainings-E-Mails. Gib ausschließlich valides JSON "
                    "ohne Markdown-Codeblock zurück."
                ),
            },
            {"role": "user", "content": anonymized_prompt},
        ])
        deanonymized_response = self.anonymizer.deanonymize_text(response)
        return parse_generated_emails(deanonymized_response, count)

    def _get_outlook(self) -> Any:
        """Erstellt eine Outlook-COM-Anwendungsinstanz.

        Returns:
            Any: Outlook-Anwendungsobjekt.

        Raises:
            RuntimeError: Wenn Outlook oder pywin32 nicht verfügbar ist.
        """
        if self._outlook_factory is not None:
            return self._outlook_factory()
        try:
            import win32com.client
        except ImportError as exc:
            raise RuntimeError("pywin32 ist nicht installiert; MSG-Dateien können nicht erzeugt werden.") from exc
        try:
            return win32com.client.Dispatch("Outlook.Application")
        except Exception as exc:
            raise RuntimeError("Microsoft Outlook konnte nicht gestartet werden.") from exc

    def _save_messages(
        self,
        emails: list[GeneratedEmail],
        email_class: str,
        student_name: str,
        student_email: str,
        output_directory: Path,
    ) -> list[Path]:
        """Speichert generierte Inhalte über Outlook im MSG-Format.

        Args:
            emails: Zu speichernde E-Mails.
            email_class: Name der E-Mail-Klasse.
            student_name: Name der studentischen Person.
            student_email: E-Mail-Adresse der studentischen Person.
            output_directory: Basisordner der Klassenstruktur.

        Returns:
            list[Path]: Erzeugte Dateipfade.
        """
        outlook = self._get_outlook()
        class_directory = output_directory / sanitize_path_component(email_class, "Emailklasse")
        student_directory = class_directory / sanitize_path_component(student_name, "Student")
        saved_paths: list[Path] = []
        for email_data in emails:
            direction_directory = student_directory / email_data.direction
            direction_directory.mkdir(parents=True, exist_ok=True)
            safe_subject = sanitize_path_component(email_data.subject, "Ohne Betreff")
            filename = f"{email_data.timestamp:%Y%m%d_%H%M%S} - {safe_subject}.msg"
            target_path = direction_directory / filename
            mail_item = outlook.CreateItem(0)
            mail_item.Subject = email_data.subject
            mail_item.Body = email_data.body
            if email_data.direction == "Inbox":
                mail_item.To = self.config.user.email
                mail_item.SentOnBehalfOfName = student_email
                self._set_sender_properties(mail_item, student_name, student_email)
            else:
                mail_item.To = student_email
            mail_item.SaveAs(str(target_path), 3)
            saved_paths.append(target_path)
            logger.info("Synthetische E-Mail gespeichert: %s", target_path)
        return saved_paths

    @staticmethod
    def _set_sender_properties(mail_item: Any, sender_name: str, sender_email: str) -> None:
        """Setzt MAPI-Absenderfelder für eine simulierte eingehende Nachricht.

        Args:
            mail_item: Outlook-MailItem mit PropertyAccessor.
            sender_name: Anzeigename der absendenden Person.
            sender_email: SMTP-Adresse der absendenden Person.

        Returns:
            None
        """
        properties = {
            "http://schemas.microsoft.com/mapi/proptag/0x0C1A001F": sender_name,
            "http://schemas.microsoft.com/mapi/proptag/0x0C1F001F": sender_email,
            "http://schemas.microsoft.com/mapi/proptag/0x0C1E001F": "SMTP",
            "http://schemas.microsoft.com/mapi/proptag/0x0042001F": sender_name,
            "http://schemas.microsoft.com/mapi/proptag/0x0065001F": sender_email,
            "http://schemas.microsoft.com/mapi/proptag/0x0064001F": "SMTP",
        }
        for property_name, property_value in properties.items():
            try:
                mail_item.PropertyAccessor.SetProperty(property_name, property_value)
            except Exception:
                logger.warning("Outlook-Absenderfeld konnte nicht gesetzt werden: %s", property_name, exc_info=True)
