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
- NiceGUI für Review, Korrektur, Versandentscheidung und Live-Prozessdebugging.  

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

## Wissensquellen und Retrieval-Protokoll

Für eine klassifizierte E-Mail erzeugt der Controller bis zu drei gemeinsame Suchfragen. Er stellt dieselben Fragen an alle für die Klasse verfügbaren Quellen und führt deren Treffer im Antwortkontext zusammen:

1. strukturierte Artefakte aus dem zugeordneten OKF-Bundle,  
2. semantische und lexikalische Treffer aus dem lokalen Memory-Index (Qdrant und BM25),  
3. Abschnitte aus dem Cache einer konfigurierten amtlichen Webquelle.  

Ein in `classifier_memory_paths.yaml` direkt eingetragener `okf`-Ordner aktiviert die OKF-Suche. Ein vorhandener lokaler Index unter `data/memory/<Indexname>` wird zusätzlich durchsucht; OKF ersetzt den Vektorindex nicht. Die Konsole protokolliert für jede Quelle den Pfad beziehungsweise die URL, die Anzahl geprüfter und ausgewählter Treffer sowie je Treffer Score, Quelldatei und eine Textvorschau.

Mehrere Klassen können in `config/web_sources.yaml` kompakt dieselbe Quelle verwenden. Klassen ohne eigenen Wert werden der direkt folgenden Quelle zugeordnet:

```yaml
PAV_Divers:
PAV_Prüfungsplanung:
PAV_Prüfungsanmeldung:
  url: "https://recht.nrw.de/taxonomy/term/31126"
  name: "Gesetz über die Hochschulen des Landes Nordrhein-Westfalen (Hochschulgesetz - HG)"
```

Bei widersprüchlichen Informationen gilt für den Antwortentwurf weiterhin: aktuelle amtliche Webquelle vor OKF-Artefakt vor ursprünglichem Memory-Chunk.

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
