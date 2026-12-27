# Nutzung und Dateisuche

Diese Seite beschreibt die grundlegende Nutzung des MCP University Memory Systems über die Kommandozeile. Im Mittelpunkt stehen die Indexierung lokaler Daten, die Suche nach Dateien und Dokumentinhalten sowie die laufende Aktualisierung des Index.

!!! info "Wann diese Seite relevant ist"
    Nutzen Sie diese Seite, wenn Sie Dateien, Dokumente, Skripte, E-Mails oder Ordnerzusammenfassungen im lokalen Wissensbestand suchen möchten. Für die reine E-Mail-Schnellsuche verwenden Sie die separate [E-Mail Suche](email-search.md).

## Überblick

Das System arbeitet offline-first: Dateien werden lokal geparst, zusammengefasst, in SQLite registriert und für die Suche in einen lokalen Index geschrieben. Die Suche kombiniert semantische Treffer mit klassischen Stichwortsignalen und Metadaten.

```mermaid
graph LR
    A[Konfigurierte Ordner] --> B[mcp-uni index]
    B --> C[Parser]
    C --> D[Summaries]
    C --> E[SearchIndex / Qdrant]
    D --> F[SQLite Metadata Store]
    E --> G[mcp-uni search]
    F --> G
```

## Voraussetzungen

1. Das Projekt ist installiert:  

```bash
pip install -e .
```

2. Die Datenquellen sind konfiguriert. Je nach Workflow sind besonders relevant:  

- `config/classifier_paths.yaml`: E-Mail-Archivpfade pro Klasse.  
- `config/classifier_memory_paths.yaml`: fachliche Memory-Ordner pro Klasse.  
- `config/models.yaml`: Ollama-, Embedding- und Kalenderkonfiguration.  
- `config/user.yaml`: Name und E-Mail-Adressen des Nutzers.  

3. Ollama und die Embedding-Modelle sind lokal verfügbar oder können beim ersten Start geladen werden.  

## Indexierung (`index`)

Der Befehl scannt die konfigurierten Ordner, erfasst Metadaten, parst unterstützte Dateien, erstellt Zusammenfassungen und aktualisiert den Suchindex.

```bash
mcp-uni index
```

Mit Debug-Logging:

```bash
mcp-uni index --debug
```

Unterstützte Dateitypen werden in der Konfiguration definiert und umfassen typischerweise `.pdf`, `.docx`, `.md`, `.txt`, `.eml`, `.msg`, `.py`, `.ipynb`, `.json` und `.html`.

### Was wird gespeichert?

| Artefakt | Zweck |
|---|---|
| SQLite-Metadatenbank | Pfade, Hashes, Ordner, Studierendeninformationen und Zusammenfassungen. |
| Suchindex | Vektor- und Textsuche über Dokumentabschnitte. |
| Datei- und Ordnerzusammenfassungen | Kompakte Orientierung über Inhalte eines Ordners oder Dokuments. |
| Cache-Dateien | Zwischenergebnisse aus Parsing und Suche. |

## Suche (`search`) {#suche-search}

Die Dateisuche fragt den gesamten indexierten Dokumentbestand ab. Sie eignet sich für natürliche Fragen ebenso wie für Stichwörter.

```bash
mcp-uni search "Welche Fristen gelten für die Anmeldung der Bachelorarbeit?"
```

Weitere Beispiele:

```bash
mcp-uni search "Inhalt der Vorlesung 5"
mcp-uni search "Nachteilsausgleich Prüfungsanmeldung"
mcp-uni search "TODO Kolloquium Mustermann"
```

### Was wird durchsucht?

Die Suche kann Treffer aus unterschiedlichen Quellen liefern:

- fachliche Memory-Dokumente aus `classifier_memory_paths.yaml`,  
- archivierte E-Mails und Anhänge,  
- Markdown- und Textnotizen,  
- PDFs und Office-Dokumente,  
- Skripte, JSON- und HTML-Dateien,  
- automatisch erzeugte Zusammenfassungen.  

### Gute Suchanfragen formulieren

| Ziel | Beispiel |
|---|---|
| Regel oder Frist finden | `Frist Anmeldung Bachelorarbeit Prüfungsordnung` |
| Kontext zu einer Person finden | `Mustermann Exposé Kolloquium Termin` |
| Fachliche Information finden | `Random Forest Overfitting Vorlesung` |
| Offene Aufgaben finden | `TODO Abgabe Gutachten` |
| Dokument wiederfinden | `Expose Max Mustermann PDF` |

Kurze, präzise Suchanfragen funktionieren meist besser als sehr lange Prompts. Wenn Sie eine konkrete Frage haben, formulieren Sie sie trotzdem natürlich; der semantische Index kann auch Bedeutungsähnlichkeiten erfassen.

## Memory-Indizes aktualisieren

Für fachliche Wissensbestände pro E-Mail-Klasse gibt es einen eigenen Update-Befehl:

```bash
mcp-uni memory update
```

Optional mit einer anderen Konfigurationsdatei:

```bash
mcp-uni memory update --config config/classifier_memory_paths.yaml
```

Dieser Befehl verarbeitet die in `class_paths` definierten Memory-Ordner und legt die Indizes unter `data/memory/` ab.

## Überwachung (`watch`)

Der Watchdog aktualisiert rekursive Zusammenfassungen für allgemeine Classifier-Ordner und synchronisiert fachliche Dateien aus konfigurierten Memory-Ordnern mit dem jeweiligen persistenten Memory-Index. [Die Unterschiede und der genaue Ablauf sind hier beschrieben.](../knowledge/watchdog.md)

```bash
mcp-uni watch
```

Optional zeigt `mcp-uni watch --gui` unter `http://127.0.0.1:8088` eine NiceGUI-Live-Ansicht mit Warteschlange, aktueller Aufgabe und den persistent gespeicherten Memory-Chunks des laufenden Watchdog-Prozesses.

Für Windows kann der Watchdog als Autostart-Aufgabe eingerichtet werden:

```bash
mcp-uni watch-install-startup
```

Der Autostart öffnet standardmäßig die Watchdog-GUI im Browser. Für einen reinen Hintergrundstart kann die Installation stattdessen mit `mcp-uni watch-install-startup --no-gui` erfolgen. Ein erneuter Aufruf aktualisiert einen vorhandenen Autostart-Eintrag.

Verwenden Sie den Watchdog, wenn der Datenbestand häufig aktualisiert wird und die Suche ohne manuelle Neuindexierung aktuell bleiben soll.

## Typischer Arbeitsablauf

1. Neue Dokumente oder E-Mails in die konfigurierten Ordner legen.  
2. Index aktualisieren:  

```bash
mcp-uni index
mcp-uni memory update
```

3. Suche ausführen:  

```bash
mcp-uni search "gesuchte Information"
```

4. Bei Agentennutzung den [MCP-Server](mcp.md) starten:  

```bash
mcp-uni serve-mcp
```

## Abgrenzung zu anderen Suchfunktionen

| Funktion | Geeignet für | Seite |
|---|---|---|
| `mcp-uni search` | Dokumente, Dateien, fachliche Inhalte, lokale Wissensbasis | diese Seite |
| E-Mail Schnellsuche | Namen, E-Mail-Adressen, Betreff, einzelne `.msg`/`.eml` Dateien | [E-Mail Suche](email-search.md) |
| RAG im E-Mail Workflow | Automatische Kontextsuche während der Antwortgenerierung | [E-Mail Workflow](email-workflow.md) |
| MCP `search_documents` | Agentenbasierte Suche aus einem MCP-Client | [MCP-Server](mcp.md) |

## Fehlerbehebung

| Problem | Lösung |
|---|---|
| Keine Treffer | Erst `mcp-uni index` ausführen und prüfen, ob die Ordner in der Konfiguration enthalten sind. |
| Veraltete Treffer | Index erneut aufbauen oder `mcp-uni watch` verwenden. |
| PDF-Inhalte fehlen | Prüfen, ob das PDF textbasiert ist; gescannte PDFs benötigen OCR-Unterstützung. |
| Embedding-Modell lädt langsam | Modell einmal lokal laden und sicherstellen, dass genügend Speicher verfügbar ist. |
| Ollama-Antwort fehlt | `models.yaml` prüfen und Ollama starten. |

## Weiterführende Workflows

- [E-Mail Workflow](email-workflow.md)  
- [Terminverwaltung](appointment-management.md)  
- [E-Mail Suche](email-search.md)  
- [Personen-Steckbriefe](profiles.md)  
- [MCP-Server](mcp.md)  
- [Indexierung im Detail](indexing-details.md)  
