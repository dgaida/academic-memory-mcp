# MCP-Server

Der MCP-Server macht das MCP University Memory System für KI-Agenten nutzbar. Ein kompatibler MCP-Client kann dadurch lokal auf Ihre indexierten Dokumente, Ordnerzusammenfassungen, Studierendenkontexte und ausgewählte Automatisierungsfunktionen zugreifen, ohne dass die Daten an einen externen Dienst übertragen werden müssen.

!!! info "Kurz gesagt"
    Der Server ist die Schnittstelle zwischen Agent und lokalem Hochschulgedächtnis. Er startet als lokaler Prozess, lädt die Konfiguration aus `config/`, verbindet sich mit SQLite, Qdrant und Ollama und stellt daraus klar definierte Werkzeuge bereit.

## Wofür ist der MCP-Server gedacht?

Der Server eignet sich besonders für Aufgaben, bei denen ein KI-Agent nicht nur frei formulieren, sondern gezielt auf lokale Hochschuldaten zugreifen soll:

- Fragen zu indexierten Dokumenten, Prüfungsordnungen, Modulen, Skripten oder E-Mail-Archiven beantworten.  
- Zusammenfassungen ganzer Projekt-, Modul- oder Studierendenordner abrufen.  
- Den Kontext zu einer Person oder einer Abschlussarbeit ermitteln.  
- Antwortentwürfe auf Basis des lokalen Kontextes vorbereiten.  
- Offene Aufgaben und TODOs aus Dokumenten und E-Mails finden.  
- Zwei Dokumentversionen vergleichen.  

Der MCP-Server ersetzt nicht die grafischen Oberflächen. Er ist vielmehr die Agenten-Schnittstelle für dieselben lokalen Datenbestände.

## Voraussetzungen

Vor dem Start sollten folgende Punkte erfüllt sein:

1. Das Projekt ist installiert, z. B. mit `pip install -e .`.  
2. Die Konfiguration unter `config/` ist gepflegt:  
   - `models.yaml` für Ollama, Embeddings und Kalenderoptionen.  
   - `classifier_paths.yaml` für E-Mail-Klassen und Archivpfade.  
   - `classifier_memory_paths.yaml` für fachliche Memory-Ordner.  
   - `user.yaml` für Name und E-Mail-Adressen des Nutzers.  
3. Die relevanten Daten wurden indexiert:  

```bash
mcp-uni index
mcp-uni memory update
```

4. Ollama ist erreichbar. Wenn der primäre Server aus `models.yaml` nicht antwortet, nutzt das System den konfigurierten Fallback.  

## Server starten

Starten Sie den Server aus dem Projekt- oder Arbeitsverzeichnis, in dem Ihre Konfiguration erreichbar ist:

```bash
mcp-uni serve-mcp
```

Für Diagnosezwecke kann Debug-Logging aktiviert werden:

```bash
mcp-uni serve-mcp --debug
```

Die Logs werden über die zentrale CLI-Logging-Konfiguration geschrieben, standardmäßig in das konfigurierte Log-Verzeichnis als `mcp-university.log`.

## Einbindung in MCP-Clients

Der Server wird als lokaler Kommandozeilenprozess gestartet. In Clients, die MCP-Server per `command` und `args` konfigurieren, verwenden Sie:

```json
{
  "mcpServers": {
    "mcp-university": {
      "command": "mcp-uni",
      "args": ["serve-mcp"]
    }
  }
}
```

Wenn der Client keine PATH-Umgebung aus Ihrer Shell übernimmt, verwenden Sie den vollständigen Pfad zur Python- oder `mcp-uni`-Installation. Bei einer Conda-Installation kann es sinnvoll sein, den Server über `conda run` zu starten:

```json
{
  "mcpServers": {
    "mcp-university": {
      "command": "C:/Users/<user>/AppData/Local/anaconda3/Scripts/conda.exe",
      "args": ["run", "-n", "mcp-university", "mcp-uni", "serve-mcp"]
    }
  }
}
```

## Verfügbare Tools

Der produktive Server wird in `mcp_university/mcp_server/server.py` definiert. Er stellt die folgenden Werkzeuge bereit.

| Tool | Zweck | Typische Eingaben | Rückgabe |
|---|---|---|---|
| `search_documents` | Hybride Suche über indexierte Dokumente. | `query`, optional `top_k` | Liste relevanter Treffer mit Inhalt und Metadaten. |
| `get_folder_summary` | Neueste gespeicherte Zusammenfassung eines Ordners abrufen. | `folder_path` | Zusammenfassung oder Hinweis, dass keine Summary vorhanden ist. |
| `get_student_context` | Kontext zu einem Studierenden suchen. | `student_name` | Name, E-Mail, Thema, Status, Ordner und ggf. Ordnerzusammenfassung. |
| `generate_mail_reply` | Antwortentwurf mit lokalem Kontext erzeugen. | `student_name`, `incoming_mail_text` | Professioneller Antwortentwurf. |
| `get_open_tasks` | Offene Aufgaben aus dem Suchindex extrahieren. | keine | Liste möglicher TODOs aus Dokumenten und E-Mails. |
| `compare_document_versions` | Zwei Dokumentversionen vergleichen. | `path1`, `path2` | LLM-Zusammenfassung der Unterschiede. |
| `run_qmd_command` | Einen `qmd`-Befehl ausführen. | `command`, `args` | Standardausgabe oder Fehlermeldung des Befehls. |

### Beispiel: Dokumente suchen

Ein Agent kann `search_documents` verwenden, um fachlichen Kontext zu einer Frage zu finden:

```json
{
  "query": "Welche Voraussetzungen gelten für die Anmeldung einer Bachelorarbeit?",
  "top_k": 5
}
```

Die Treffer stammen aus dem lokalen Suchindex. Je nach Datenbestand können das PDFs, Word-Dokumente, Markdown-Dateien, E-Mails, Quelltexte oder HTML-Dateien sein.

### Beispiel: Studierendenkontext abrufen

```json
{
  "student_name": "Mustermann"
}
```

Das Tool sucht in der lokalen SQLite-Datenbank nach passenden Studierenden und ergänzt den Treffer um die gespeicherte Ordnerzusammenfassung. Das ist besonders hilfreich für Abschlussarbeiten, Praxisprojekte und wiederkehrende Beratungsfälle.

### Beispiel: Antwort vorbereiten

```json
{
  "student_name": "Mustermann",
  "incoming_mail_text": "Guten Tag, ich wollte fragen, ob ich meine Abgabe um eine Woche verlängern kann."
}
```

Der Entwurf nutzt den lokalen Kontext. Für den vollständigen E-Mail-Workflow mit GUI, Aktionen, Anhängen und Outlook-Entwürfen ist weiterhin der [E-Mail Workflow](email-workflow.md) vorgesehen.

## Datenfluss

```mermaid
graph TD
    A[MCP-Client / Agent] --> B[mcp-uni serve-mcp]
    B --> C[FastMCP Server]
    C --> D[SQLite Metadata Store]
    C --> E[Qdrant / SearchIndex]
    C --> F[Ollama / Summarizer]
    D --> G[Ordner, Studierende, Summaries]
    E --> H[Indexierte Dokumente]
    F --> I[Antwortentwürfe und Vergleiche]
```

## Datenschutz und Grenzen

- Der Server arbeitet lokal und greift auf lokale Konfiguration, lokale Datenbanken und lokale Dateien zu.  
- LLM-Ausgaben werden über das konfigurierte Ollama-Modell erzeugt.  
- Der Agent sieht nur die Daten, die über die angebotenen Tools zurückgegeben werden.  
- Der Server führt keine automatische Freigabe von E-Mails aus. Kritische Aktionen wie Archivierung, Anhänge speichern oder Kalenderbuchungen gehören in den GUI-Workflow.  
- Pfade, die an Tools übergeben werden, sollten aus vertrauenswürdigen Quellen stammen, da der Server lokale Dateien lesen kann.  

## Fehlerbehebung

| Problem | Ursache | Lösung |
|---|---|---|
| Client findet `mcp-uni` nicht | PATH des MCP-Clients enthält die Umgebung nicht. | Vollständigen Pfad oder `conda run -n mcp-university mcp-uni serve-mcp` verwenden. |
| Suchen liefern keine Treffer | Index ist leer oder veraltet. | `mcp-uni index` und bei Memory-Daten `mcp-uni memory update` ausführen. |
| Antwortgenerierung schlägt fehl | Ollama ist nicht erreichbar oder Modell fehlt. | `models.yaml` prüfen, Ollama starten, Modell lokal laden. |
| Ordnerzusammenfassung fehlt | Für den Ordner wurde noch keine Summary erstellt. | Indexierung erneut ausführen und prüfen, ob der Ordner in der Konfiguration enthalten ist. |
| Client zeigt Server als beendet | Serverprozess ist mit Fehler abgebrochen. | Mit `mcp-uni serve-mcp --debug` starten und `mcp-university.log` prüfen. |

## Weiterführende Seiten

- [Dateisuche und CLI-Nutzung](index.md#suche-search)  
- [E-Mail Workflow](email-workflow.md)  
- [Datenbank-Prozesse](database-processes.md)  
- [RAG-Prozess](rag-process.md)  
- [Konfiguration](../configuration.md)  
