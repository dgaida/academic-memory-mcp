# Workflow: E-Mail beantworten

Dieser Workflow beschreibt, wie MCP University eingehende E-Mails verarbeitet, kontextbezogene Antwortentwürfe erzeugt und die finale Entscheidung beim Menschen belässt.

## Ziel

Eingehende E-Mails sollen nicht isoliert betrachtet werden. Das System verbindet die Nachricht mit bisherigen E-Mails, Studierendeninformationen, Abschlussarbeiten, Anhängen, lokalen Dokumenten und bekannten Workflows.

## Eingangsdaten

- MSG- oder EML-Dateien aus Outlook.  
- Absender, Empfänger, Betreff, Zeitstempel und Anhänge.  
- lokale Trainings- und Klassifikationsdaten des E-Mail-Klassifizierers.  
- Personenprofile und Ontologieeinträge.  
- relevante Dokumente aus dem lokalen Suchindex.  

## Beteiligte Komponenten

- `mcp_university/parser/` für E-Mail- und Anhangsextraktion.  
- E-Mail-Klassifizierer für Aktions- und Themenklassen.  
- Person Profiler für Hintergrundinformationen.  
- lokaler Summarizer über Ollama.  
- Gradio-GUI für Review, Korrektur und Versandentscheidung.  

## Ablauf

```mermaid
sequenceDiagram
    participant Outlook
    participant Parser
    participant Classifier
    participant Profiler
    participant LLM
    participant GUI
    participant User

    Outlook->>Parser: MSG/EML-Datei bereitstellen
    Parser->>Classifier: Text, Betreff und Anhänge extrahieren
    Classifier->>Profiler: Person und Kontext bestimmen
    Profiler->>LLM: relevante Historie und Dokumente übergeben
    LLM->>GUI: Antwortentwurf und Aktion vorschlagen
    GUI->>User: prüfen, korrigieren, archivieren oder senden
```

## Typischer Aufruf

```bash
python scripts/process_sorted_emails.py
```

## Ergebnis

Je nach Klassifikation und Nutzerentscheidung entstehen:

- ein Antwortentwurf.  
- eine archivierte E-Mail.  
- gespeicherte Anhänge.  
- aktualisierte Personenprofile.  
- ggf. Kalender- oder Aufgabenaktionen.  

## Qualitätskontrolle

Antwortentwürfe sind Vorschläge. Prüfen Sie immer:

- fachliche Korrektheit.  
- Tonfall und Anrede.  
- personenbezogene Inhalte.  
- angehängte oder referenzierte Dateien.  
- ob Archivierung oder Antwort wirklich angemessen ist.  

## Häufige Probleme

| Symptom | Wahrscheinliche Ursache | Lösung |
|---|---|---|
| E-Mail wird falsch klassifiziert | Trainingsdaten unvollständig oder Klasse mehrdeutig | Trainingsdaten prüfen und Klassifikation manuell korrigieren |
| Anhänge fehlen | Export oder Pfadkonfiguration unvollständig | Outlook-Makro und Zielordner prüfen |
| Antwort ist zu allgemein | Kontext nicht indexiert oder Person unbekannt | Index aktualisieren und Personenprofil prüfen |

## Weiterführende Seiten

- [E-Mail-Workflow im Handbuch](../usage/email-workflow.md)  
- [E-Mail-Suche](../usage/email-search.md)  
- [Aktion 1 - Antwort schreiben](../usage/actions/action-1-antwort-schreiben.md)  
- [E-Mail-Klassifizierer](../packages/email-classifier/index.md)  
