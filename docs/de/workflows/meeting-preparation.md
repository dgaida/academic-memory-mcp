# Workflow: Meeting vorbereiten

Dieser Workflow zeigt, wie MCP University Termine, Personenprofile, E-Mail-Historien und lokale Dokumente zusammenführt, damit Besprechungen und Sprechstunden vorbereitet werden können.

## Ziel

Vor einem Termin soll schnell sichtbar sein:

- wer teilnimmt.  
- welche bisherigen E-Mails und Themen relevant sind.  
- welche Dokumente, Abschlussarbeiten oder Aufgaben dazugehören.  
- ob offene Fragen, Fristen oder nächste Schritte bekannt sind.  

## Eingangsdaten

- Outlook-Termine und Teilnehmende.  
- lokale E-Mail-Archive.  
- Personenprofile und Steckbriefe.  
- Abschlussarbeits- und Projektdokumente.  
- Metadaten aus SQLite und lokale Suchtreffer.  

## Ablauf

```mermaid
flowchart TD
    Calendar[Outlook-Termin] --> Attendees[Teilnehmende erkennen]
    Attendees --> Profiles[Personenprofile laden]
    Profiles --> MailHistory[E-Mail-Historie durchsuchen]
    Profiles --> Documents[Relevante Dokumente finden]
    MailHistory --> Briefing[Meeting-Briefing]
    Documents --> Briefing
    Briefing --> User[Vorbereitung durch Nutzer]
```

## Typische Nutzung

1. Outlook-Daten und E-Mail-Archive exportieren oder aktualisieren.  
2. Index aktualisieren.  
3. Personenprofile erzeugen oder aktualisieren.  
4. Terminbezogene Informationen im Profil oder in der Suche prüfen.  

```bash
mcp-uni index
python scripts/email_search_gui.py
```

## Ergebnis

Der Workflow liefert eine kompakte Vorbereitung mit:

- bekannten Kontaktdaten und Rollen.  
- jüngsten relevanten E-Mails.  
- aktiven Arbeiten oder Projekten.  
- potenziellen offenen Punkten.  
- Links zu lokalen Dateien und E-Mails.  

## Hinweise

- Sammelmails sollten bei der Bestimmung persönlicher Anredeformen nicht überbewertet werden.  
- Personenprofile sollten regelmäßig aktualisiert werden, aber nur mit lokal verfügbaren und berechtigten Daten.  
- Vor sensiblen Terminen sollten automatisch erzeugte Zusammenfassungen manuell geprüft werden.  

## Weiterführende Seiten

- [Terminverwaltung](../usage/appointment-management.md)  
- [Personenprofile](../usage/profiles.md)  
- [E-Mail-Suche](../usage/email-search.md)  
- [Datenschutz & Offline-First](../privacy.md)  
