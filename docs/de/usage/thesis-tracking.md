# Abschlussarbeiten begleiten

Die Begleitung von Bachelor- und Masterarbeiten ist ein eigenständiges Hauptziel von MCP University. Der E-Mail-Workflow verbindet dazu Kommunikation, finale Abgaben, Studierendenordner, Personenprofile, Kalendertermine und nachgelagerte Protokoll- oder Bewertungsprozesse.

## Was wird unterstützt?

- E-Mails zu Bachelor- und Masterarbeiten klassifizieren und archivieren.  
- Anhänge, insbesondere finale PDF-Abgaben, im passenden Studierendenordner speichern.  
- Personen- und Arbeitskontext aus E-Mail-Historie, Profilen und lokalen Dokumenten zusammenführen.  
- Eine Erinnerung zum Lesen und Bewerten einer finalen Abgabe anlegen.  
- Für ein Kolloquium eine `config.json` im Studierendenordner erzeugen oder aktualisieren.  
- Den Kolloquiumstermin mit Outlook und nachgelagerten Formular- oder Protokollwerkzeugen verbinden.  

## Typischer Ablauf

```mermaid
flowchart TD
    Mail[E-Mail zur Abschlussarbeit] --> Class[Klasse bestimmen]
    Class --> Archive[E-Mail und Anhänge archivieren]
    Archive --> Context[Personen- und Arbeitskontext aktualisieren]
    Context --> Submission{Finale Abgabe?}
    Submission -- Nein --> Followup[Betreuung im E-Mail-Workflow fortsetzen]
    Submission -- Ja --> Reminder[Bewertungserinnerung anlegen]
    Reminder --> Config[Kolloquium-Konfiguration erzeugen]
    Config --> Colloquium[Kolloquium planen und Protokoll vorbereiten]
```

## Relevante Aktionen

### Finale Abgabe

Die Aktion [Aufgabe „Anhang lesen“](actions/action-5-aufgabe-kalender.md) speichert die Anhänge, erzeugt oder aktualisiert die Kolloquium-Konfiguration und legt eine Erinnerung für sieben Tage später um 08:00 Uhr an. Außerdem kann ein Empfangsbestätigungsentwurf erstellt werden.

### Kolloquium

Die Aktion [Kolloquium-Termin](actions/action-6-kolloquium-termin.md) extrahiert Datum, Uhrzeit und Ortsangaben aus der Kommunikation, schreibt sie in `config.json` und blockiert den Prüfungszeitraum im Outlook-Kalender. Die Standarddauer der allgemeinen Terminverwaltung beträgt 30 Minuten; der Kolloquiums-Workflow kann 60 Minuten verwenden.

## Typischer Aufruf

Die Verarbeitung erfolgt über die aktuelle NiceGUI-Oberfläche:

```bash
python scripts/process_sorted_emails.py
```

Nach der Klassifikation prüfen Sie die vorgeschlagene Aktion, die erkannte Person, den Zielordner und die Anhänge. Automatische Vorschläge bleiben überprüfungspflichtig; insbesondere die Zuordnung einer Arbeit und die erzeugte Kalenderaktion sollten vor der Ausführung kontrolliert werden.

Für die Suche nach bereits archivierten Informationen:

```bash
mcp-uni search "Kolloquium Bachelorarbeit Mustermann"
```

## Verwandte Seiten

- [E-Mail-Workflow](email-workflow.md)  
- [Terminvorbereitung und Terminverwaltung](appointment-management.md)  
- [Personen-Steckbriefe](profiles.md)  
- [Aktion: finale Abgabe](actions/action-5-aufgabe-kalender.md)  
- [Aktion: Kolloquium-Termin](actions/action-6-kolloquium-termin.md)  
- [colloquium-protocol-creator](https://dgaida.github.io/colloquium-protocol-creator/)  
