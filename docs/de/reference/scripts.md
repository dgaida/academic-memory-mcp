# Skript-Referenz

Diese Seite fasst zentrale Hilfsskripte zusammen. Details können je nach lokaler Konfiguration variieren; verwenden Sie bei Bedarf die jeweilige `--help`-Ausgabe oder die verlinkten Handbuchseiten.

## Übersicht

| Skript | Zweck | Typischer Aufruf |
|---|---|---|
| `scripts/process_sorted_emails.py` | NiceGUI für Klassifikation, Archivierung, Antwortentwürfe und Live-Prozessgraph starten | `python scripts/process_sorted_emails.py` |
| `scripts/academic_memory_dashboard.py` | zentrale Arbeitsoberfläche für Wochenübersicht, Nachrichtenentwürfe, Cluster, Tags, Dateien und Workflow starten | `python scripts/academic_memory_dashboard.py` |
| `scripts/email_search_gui.py` | lokale E-Mail-Schnellsuche mit Gradio-Oberfläche | `python scripts/email_search_gui.py` |
| `scripts/generate_email_class_gui_nicegui.py` | synthetische E-Mails für eine E-Mail-Klasse als Outlook-MSG erzeugen | `python scripts/generate_email_class_gui_nicegui.py` |
| `scripts/replenish_datasets.py` | Trainings- und Testdaten mit älteren E-Mails aus Klassen-Quellordnern auffüllen | `python scripts/replenish_datasets.py -n 100 --min-age-days 180` |
| `scripts/crawl_th_koeln_persons.py` | TH-Köln-Personendaten und Zuständigkeiten abrufen | `python scripts/crawl_th_koeln_persons.py --list-faculties` |

## `scripts/process_sorted_emails.py`

Zentrales Skript für den E-Mail-Bearbeitungsworkflow.

```bash
python scripts/process_sorted_emails.py
```

Die NiceGUI enthält einen interaktiven Prozessgraphen. Knoten und Kanten zeigen auf Klick ihre Laufzeitdaten; aktuelle und frühere Läufe werden aus `data/process_traces/` geladen.

Typische Aufgaben:

- klassifizierte E-Mails anzeigen.  
- Antwortentwürfe erzeugen oder prüfen.  
- Anhänge speichern.  
- Archivierungsaktionen ausführen.  
- Termine oder Aufgaben im Kontext finaler Abgaben vorbereiten.  

Siehe auch: [E-Mail-Workflow](../usage/email-workflow.md).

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

## `scripts/generate_email_class_gui_nicegui.py`

Startet eine NiceGUI-Oberfläche, die synthetische deutschsprachige E-Mails für eine frei benannte E-Mail-Klasse erzeugt. Das Modell stammt vollständig aus dem Abschnitt `okf` in `config/models.yaml` (`provider`, `model`, `base_url`, `temperature` und `max_tokens`). Personenangaben werden vor einem Cloud-Aufruf durch das lokale Ollama-Modell anonymisiert und nach der Antwort lokal wieder eingesetzt.

```bash
python scripts/generate_email_class_gui_nicegui.py
# optional als Desktop-Fenster
python scripts/generate_email_class_gui_nicegui.py --native --no-reload
```

In der Oberfläche wird die E-Mail-Klasse über ein durchsuchbares Dropdown ausgewählt. Seine Einträge sind die Schlüssel unter `class_paths` aus `config/classifier_paths.yaml`. Zusätzlich werden Thema, Name und E-Mail-Adresse der studentischen Person sowie `k` zwischen 1 und 5 eingetragen. Die Richtungen **Posteingang** und **SentItems** sind unabhängig auswählbar. Sind beide aktiv, werden `k` Nachrichten pro Richtung, also insgesamt `2k`, erzeugt.

Der Standard-Ausgabeordner ist `Dokumente` und kann über einen nativen Ordnerdialog geändert werden. Die Ablage erfolgt unter:

```text
<Ausgabeordner>/<E-Mail-Klasse>/<Name Student>/Inbox/
<Ausgabeordner>/<E-Mail-Klasse>/<Name Student>/SentItems/
```

Die Dateinamen entsprechen dem Outlook-Makro-Schema `YYYYMMDD_HHMMSS - Betreff.msg`. Für echte `.msg`-Dateien werden Windows, `pywin32` und eine installierte Microsoft-Outlook-Desktopanwendung benötigt. Die Dateien werden nur lokal gespeichert und nicht versendet.

## `scripts/replenish_datasets.py` {#replenish-datasets-script}

Füllt die Trainings- und Testordner des E-Mail-Klassifikators mit älteren E-Mails aus den in `config/classifier_paths.yaml` konfigurierten Klassen-Quellordnern auf.

```bash
python scripts/replenish_datasets.py -n 100
```

Wichtige Eigenschaften:

- Es werden Training und Test verarbeitet (`train_path` und `test_path` aus `config/train_test_folders.yaml`).  
- Pro Klasse werden `Inbox` und `SentItems` geprüft.  
- `-n` definiert die Mindestanzahl an E-Mails pro Zielordner, nicht das Alter.  
- Verschoben werden nur `.msg`- und `.eml`-Dateien, deren extrahiertes E-Mail-Datum älter als die mit `--min-age-days` konfigurierte Mindestanzahl an Tagen ist.  
- `--min-age-days` hat standardmäßig den Wert `180`.  
- Das Skript verschiebt Dateien aus den Quellordnern und kopiert sie nicht.  

Optionen:

- `-n`: Mindestanzahl pro `Inbox`- bzw. `SentItems`-Zielordner, Standard `100`.  
- `--min-age-days`: Mindestalter der zu verschiebenden E-Mails in Tagen, Standard `180`.  
- `--config-paths`: Pfad zu `classifier_paths.yaml`, Standard `config/classifier_paths.yaml`.  
- `--config-folders`: Pfad zu `train_test_folders.yaml`, Standard `config/train_test_folders.yaml`.  

Siehe auch: [Hilfsskripte: Trainingsdaten auffüllen](../usage/scripts.md#replenish-datasets).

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
