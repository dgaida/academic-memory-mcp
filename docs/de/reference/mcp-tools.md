# MCP-Tools Referenz

Diese Seite dokumentiert die in `mcp_university/mcp_server/server.py` und `mcp_university/mcp_server/tool_server.py` registrierten FastMCP-Werkzeuge. Sie hilft bei der Einschätzung, welche Werkzeuge nur lesen und welche lokale Seiteneffekte haben.

## Server starten

```bash
mcp-uni serve-mcp
```

Je nach Einstiegspunkt können unterschiedliche Tool-Sets aktiv sein. Die folgenden Tabellen beschreiben die im Repository definierten Werkzeuge.

## Basisserver `server.py`

| Tool | Eingaben | Zweck | Seiteneffekt |
|---|---|---|---|
| `search_documents` | `query`, optional `top_k` | hybride Suche in indexierten Universitätsdokumenten | keiner |
| `get_folder_summary` | `folder_path` | letzte gespeicherte Zusammenfassung eines Ordners laden | keiner |
| `get_student_context` | `student_name` | Kontext zu einem Studenten aus Datenbank und Ordnerzusammenfassung laden | keiner |
| `generate_mail_reply` | `student_name`, `incoming_mail_text` | Antwortentwurf mithilfe des lokalen Summarizers erzeugen | normalerweise keiner |
| `get_open_tasks` | keine | offene Aufgaben über Suchanfrage finden | keiner |
| `compare_document_versions` | `path1`, `path2` | zwei Dokumentversionen parsen und zusammenfassen | keiner |
| `run_qmd_command` | `command`, `args` | lokalen `qmd`-Befehl ausführen | abhängig vom Befehl |

## Tool-Server `tool_server.py`

| Tool | Eingaben | Zweck | Seiteneffekt |
|---|---|---|---|
| `read_file` | `path` | Datei über Parser lesen | keiner |
| `search_documents` | `query` | relevante Dokumentabschnitte suchen | keiner |
| `get_student_info` | `student_name` | strukturierte Studierendeninformationen laden | keiner |
| `get_appointment_slots` | keine | freie Terminslots aus Konfigurationsdatei lesen und vergangene Termine herausfiltern | keiner |
| `manage_calendar_appointment` | `start_time`, `end_time`, `subject`, `student_email`, optional `original_mail_date`, `body`, `is_colloquium` | Outlook-Termin erstellen oder vorbereiten | schreibt in Outlook-Kalender |
| `save_email_attachments` | `email_path` | Anhänge einer E-Mail im Elternordner speichern | schreibt Dateien |
| `create_colloquium_config` | `email_path`, `pdf_filename` | `config.json` für colloquium-protocol-creator erstellen oder aktualisieren | schreibt Datei |
| `update_colloquium_config` | `student_email`, `date`, `time` | Datum und Uhrzeit in einer Kolloquiumskonfiguration aktualisieren | schreibt Datei |

## Werkzeuge mit besonderer Vorsicht

### `manage_calendar_appointment`

Dieses Tool greift über `pywin32` auf Outlook zu und legt Termine im Kalender an. Beachten Sie:

- Zeiten sollten im Format `YYYY-MM-DD HH:MM` übergeben werden.  
- Die Projektregeln verwenden die Zeitzone `Europe/Berlin`.  
- Kolloquiumstermine können auf mindestens 60 Minuten erweitert werden.  
- Prüfen Sie Betreff, Empfänger und Zeitraum vor der Ausführung.  

### `save_email_attachments`

Dieses Tool extrahiert Anhänge aus einer E-Mail-Datei und speichert sie lokal. Prüfen Sie:

- ob `email_path` auf die richtige MSG/EML-Datei zeigt.  
- ob der Zielordner korrekt ist.  
- ob Dateien nicht noch durch Outlook oder Windows gesperrt sind.  

### `run_qmd_command`

Dieses Tool führt lokale `qmd`-Befehle aus. Der konkrete Seiteneffekt hängt vom Befehl ab. Verwenden Sie es nur mit bekannten und erwarteten Argumenten.

## Empfehlungen für Agenten-Clients

- Zeigen Sie Werkzeuge mit Seiteneffekten deutlich im Client an.  
- Fordern Sie vor Kalender- und Dateiänderungen eine Bestätigung an.  
- Nutzen Sie Such- und Lesewerkzeuge vor schreibenden Werkzeugen.  
- Protokollieren Sie relevante Aktionen lokal.  

## Weiterführende Seiten

- [MCP Integration](../usage/mcp.md)  
- [Workflow: MCP-Agent anbinden](../workflows/mcp-agent.md)  
- [CLI-Referenz](cli.md)  
- [Datenschutz & Offline-First](../privacy.md)  
