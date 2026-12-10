# Skript-Referenz

Diese Seite fasst zentrale Hilfsskripte zusammen. Details können je nach lokaler Konfiguration variieren; verwenden Sie bei Bedarf die jeweilige `--help`-Ausgabe oder die verlinkten Handbuchseiten.

## Übersicht

| Skript | Zweck | Typischer Aufruf |
|---|---|---|
| `scripts/process_sorted_emails.py` | E-Mails klassifizieren, sortieren, archivieren und Antwortentwürfe prüfen | `python scripts/process_sorted_emails.py` |
| `scripts/email_search_gui.py` | lokale E-Mail-Schnellsuche mit Gradio-Oberfläche | `python scripts/email_search_gui.py` |
| `scripts/crawl_th_koeln_persons.py` | TH-Köln-Personendaten und Zuständigkeiten abrufen | `python scripts/crawl_th_koeln_persons.py --list-faculties` |

## `scripts/process_sorted_emails.py`

Zentrales Skript für den E-Mail-Bearbeitungsworkflow.

```bash
python scripts/process_sorted_emails.py
```

Typische Aufgaben:

- klassifizierte E-Mails anzeigen.  
- Antwortentwürfe erzeugen oder prüfen.  
- Anhänge speichern.  
- Archivierungsaktionen ausführen.  
- Termine oder Aufgaben im Kontext finaler Abgaben vorbereiten.  

Siehe auch: [Workflow: E-Mail beantworten](../workflows/email-reply.md).

## `scripts/email_search_gui.py`

Startet eine Gradio-Oberfläche für die schnelle Suche in archivierten E-Mails.

```bash
python scripts/email_search_gui.py
```

Typische Aufgaben:

- nach Personen, Betreff, Anhängen oder Volltext suchen.  
- Suchergebnisse anzeigen.  
- E-Mails in Outlook oder im Datei-Explorer öffnen.  

Siehe auch: [E-Mail-Suche](../usage/email-search.md).

## `scripts/crawl_th_koeln_persons.py`

Ruft Personendaten, Einrichtungen oder Fakultäten ab und speichert sie lokal zur weiteren Nutzung.

```bash
python scripts/crawl_th_koeln_persons.py --list-faculties
python scripts/crawl_th_koeln_persons.py --list-institutions
```

Bei Filtern mit Umlauten sollte die Umgebung UTF-8 unterstützen.

Siehe auch: [Personenprofile](../usage/profiles.md) und [TH Personal Graph](../packages/th-personal-graph/index.md).

## Hinweise zur Ausführung

- Führen Sie Skripte aus dem Repository-Wurzelverzeichnis aus.  
- Aktivieren Sie vorher die passende Umgebung, z. B. `conda activate mcp-university`.  
- Prüfen Sie Pfade in `config/*.yaml`.  
- Schließen Sie Dateien, die von Windows oder Outlook noch geöffnet sind, bevor sie verschoben werden.  

## Weiterführende Seiten

- [Hilfsskripte](../usage/scripts.md)  
- [Konfiguration](../configuration.md)  
- [Fehlerbehebung](../troubleshooting.md)  
