"""Hilfsmethoden des EmailControllers für Berichte, Sprache und Zusammenfassungen."""

import logging
import re
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


class ReportMixin:
    """Zustandslose Hilfsmethoden, die nur auf ``self.summarizer`` und ``self.mail_parser`` zugreifen."""

    def _detect_language(self, content: Optional[str]) -> str:
        """Erkennt die Sprache der E-Mail (Deutsch oder Englisch).

        Args:
            content (Optional[str]): Der Inhalt der E-Mail.

        Returns:
            str: "English" oder "German".
        """
        if not content:
            return "German"
        prompt = f"Analysiere die Sprache des folgenden Textes. Antworte NUR mit 'English' oder 'German'.\n\n{content[:500]}"
        try:
            response = self.summarizer.client.chat(
                system_prompt="Du bist ein Assistent zur Spracherkennung.",
                messages=[{"role": "user", "content": prompt}],
            )
            lang = response.get("message", {}).get("content", "").strip().capitalize()
            if "English" in lang:
                return "English"
            return "German"
        except Exception as e:
            logger.error(f"Fehler bei der Spracherkennung: {e}")
            return "German"

    def _extract_honorific_preference(self, profile: Optional[str] = None) -> str:
        """Extrahiert die bevorzugte Anrede (Du oder Sie) aus dem Profil.

        Args:
            profile (Optional[str]): Der Personen-Steckbrief.

        Returns:
            str: "Du" oder "Sie".
        """
        if not profile:
            return "Sie"

        # Suche nach "Bevorzugte Anrede" gefolgt von optionalem Doppelpunkt/Bindestrich, Whitespace/Zeilenumbruch und "Du" oder "Sie"
        if re.search(r"Bevorzugte\s+Anrede\s*[:\-]?\s*\bDu\b", profile, re.IGNORECASE):
            return "Du"
        if re.search(r"Bevorzugte\s+Anrede\s*[:\-]?\s*\bSie\b", profile, re.IGNORECASE):
            return "Sie"

        # Fallback: Suche im gesamten Profil nach Hinweisen
        if re.search(r"\bAnrede\s*[:\-]?\s*\bDu\b", profile, re.IGNORECASE) or "(Du)" in profile or "duzt" in profile:
            return "Du"

        return "Sie"

    def parse_report(self, report_path: Path) -> List[Dict]:
        """Parst die sorted_emails.md Datei.

        Args:
            report_path (Path): Pfad zur Berichtsdatei.

        Returns:
            List[Dict]: Liste der E-Mail-Einträge mit Klasse, Semester, Nachname, Ordner und Pfad.
        """
        emails = []
        if not report_path.exists():
            logger.warning(f"Report {report_path} existiert nicht.")
            return emails

        current_class = None
        with open(report_path, "r", encoding="utf-8") as f:
            for line in f:
                class_match = re.match(r"## (.*)", line)
                if class_match:
                    current_class = class_match.group(1).strip()
                    continue

                if line.startswith("|") and "Semester" not in line and "---" not in line:
                    parts = [p.strip() for p in line.split("|")]
                    if len(parts) >= 6:
                        emails.append(
                            {
                                "class": current_class,
                                "semester": parts[1],
                                "lastname": parts[2],
                                "folder": parts[3],
                                "path": Path(parts[4]),
                            }
                        )
        return emails

    def write_processed_report(self, source_dir: Path, results: list) -> None:
        """Schreibt den Abschlussbericht über verarbeitete E-Mails.

        Args:
            source_dir (Path): Quellverzeichnis.
            results (list): Liste von Dictionaries mit 'lastname', 'subject', 'status'.

        Returns:
            None
        """
        if not results:
            return

        report_path = source_dir / "processed_emails.md"
        try:
            with open(report_path, "w", encoding="utf-8") as f:
                f.write("# Verarbeitete E-Mails")
                f.write("| Student | Betreff | Status |")
                f.write("| :--- | :--- | :--- |")
                for res in results:
                    n_v = res.get("lastname", "Unknown")
                    s_v = res.get("subject", "No Subject")
                    t_v = res.get("status", "Unknown")
                    f.write(f"| {n_v} | {s_v} | {t_v} |\n")
            logger.info(f"Bericht in {report_path} geschrieben.")
        except Exception as e:
            logger.error(f"Fehler beim Schreiben des Berichts: {e}")

    def generate_short_summary(self, mail_path: Path) -> str:
        """Generiert eine kurze Zusammenfassung (2 Sätze) einer E-Mail.

        Args:
            mail_path (Path): Pfad zur E-Mail.

        Returns:
            str: Kurzzusammenfassung oder eine Fehlermeldung.
        """
        try:
            parsed = self.mail_parser.parse(mail_path)
            if not parsed:
                return "Keine Zusammenfassung möglich."

            prompt = f"Fasse die folgende E-Mail in genau 2 prägnanten Sätzen zusammen:\n\n{parsed}"

            response = self.summarizer.client.chat(
                system_prompt="Du bist ein hilfreicher Assistent, der E-Mails kurz zusammenfasst.",
                messages=[{"role": "user", "content": prompt}],
            )

            content_v = response.get("message", {}).get("content", "")
            return content_v.strip() or "Zusammenfassung fehlgeschlagen."
        except Exception as e:
            logger.error(f"Fehler bei der Kurzzusammenfassung: {e}")
            return "Fehler bei Zusammenfassung."
