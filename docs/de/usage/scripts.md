# Hilfsskripte (Helper Scripts)

Das System enthält verschiedene nützliche Hilfsskripte zur Vorbereitung, Migration und Verwaltung Ihrer Daten.

---

## Verzeichnisbereinigung & Dateisystem

### Leere Ordner entfernen
Löscht rekursiv alle leeren Ordner in einem Zielverzeichnis.
```bash
python scripts/remove_empty_folders.py /pfad/zu/daten
```

### Verzeichnis flachklopfen (Flatten)
Flacht eine Ordnerstruktur ab, indem alle Dateien in das Wurzelverzeichnis verschoben werden (inkl. automatischer Namenskollisionsprüfung).
```bash
python scripts/flatten_directory.py /pfad/zu/daten
```

---

## E-Mail-Management & Klassifizierung

### E-Mail Schnellsuche (GUI)
Gradio-Benutzeroberfläche zur schnellen Volltext-Suche in allen archivierten E-Mails.
```bash
python scripts/email_search_gui.py
```

### E-Mail-Suche nach E-Mail-Klassen (GUI)
Gradio-Benutzeroberfläche zur gezielten Suche nach ausgetauschten E-Mail-Adressen und E-Mails pro E-Mail-Klasse inklusive Steckbrief-Anzeige und -Generierung.
```bash
python scripts/email_class_gui.py
```

### E-Mail- & Termin-Zentrale (NiceGUI)
Die zentrale Arbeitsoberfläche bündelt Wochenkalender, TODOs, lokale Nachrichtenentwürfe,
Cluster-/Tag-Navigation, Dateibaum und den vollständigen E-Mail-Workflow:

```bash
python scripts/email_class_gui_nicegui.py
```

Im Tab **„Ordner & Dateien“** wird die Ordnerstruktur zweispaltig dargestellt. Die linke
Spalte enthält den Dateibaum; `*_summary.md`-Dateien werden dort nicht als eigenständige
Dateien angezeigt. Beim Auswählen eines Ordners erscheint ihre vollständige
Ordnerzusammenfassung in der rechten Spalte. Eine Kurzvorschau der ersten 100 Zeichen ist
zusätzlich als Tooltip am Ordnernamen verfügbar. Die Suche berücksichtigt neben Datei- und
Ordnernamen auch den Inhalt dieser Zusammenfassungen.

Moderne NiceGUI-Oberfläche für E-Mail-Klassen, Schnellsuche und den Tab **„Wochen-Termine & Steckbrief“**. Der Termin-Tab kann bei mehreren eingeladenen Personen zwischen deren Steckbriefen wechseln, bestimmt die passende E-Mail-Klasse aus dem Termintitel (direkter Klassenname, trainierter Klassifikator, lokaler Ollama-Fallback), zeigt den Klassenordner samt klickbarer oberster Ordnerstruktur und stellt die `.emails_summary.md` des gefundenen Personenordners in einer vergrößerten Ansicht dar. Details finden Sie unter [Terminverwaltung](appointment-management.md).
```bash
python scripts/email_class_gui_nicegui.py --legacy
```

Die klassenbasierte Anzeige berücksichtigt zusätzlich manuell bestätigte Zweitlabels aus `data/email_label_manifest.json`. Solche Treffer bleiben physisch in ihrem Hauptklassenordner und werden in den Mailtabellen als **Zweitlabel** gekennzeichnet. Zweitlabels werden in der Klassifikatoranalyse und im zweiten Tab der NiceGUI-E-Mail-Verarbeitung gepflegt; Einzelheiten stehen unter [Training & Evaluierung](../packages/email-classifier/training.md#manuelle-zweitlabels-als-vorbereitung-auf-multilabel-training).

Die Auswahl **E-Mail-Klasse wählen** übernimmt die Klassenlabels des aktuell geladenen Klassifikators. Historische Klassen, die nur noch in einem älteren Suchindex oder in einer Archivpfad-Konfiguration vorkommen, werden dadurch nicht mehr angeboten. Nur wenn kein Klassifikator geladen werden kann, dienen die aktuell konfigurierten Archivklassen als Fallback.

### E-Mail-Ordnerstruktur korrigieren
Migriert E-Mails in die Standardstruktur: `Semester/Nachname/Inbox|SentItems/`. Dies ist besonders wichtig für die korrekte Zuordnung im System.
```bash
python scripts/fix_email_folders.py data/classifier_paths.yaml
```

**Optionen:**  
- `--dry-run`: Zeigt nur die erkannten Fehler an, ohne sie zu beheben.  
- `--verify`: Prüft rekursiv alle E-Mails in allen Unterordnern auf korrekte Semester-, Namens- und Ordnerzuordnung.  

### Klassifikator-Daten umstrukturieren
Strukturiert die Trainings- und Testdaten des Klassifikators um, um sie für das Training vorzubereiten.
```bash
python scripts/restructure_classifier_data.py
```

### Trainingsdaten auffüllen (Replenish Datasets) {#replenish-datasets}
Füllt Trainings- und Testdaten mit älteren E-Mails aus den konfigurierten Originalverzeichnissen auf, wenn ein Mindestbestand unterschritten wird. Das Skript ist besonders wichtig, um vor dem Training des E-Mail-Klassifikators unterrepräsentierte Klassenordner (`Inbox` und `SentItems`) nachzufüllen.

```bash
python scripts/replenish_datasets.py -n 100 --min-age-days 180
```

**Was passiert genau?**

- Das Skript liest die Klassen-Quellordner aus `config/classifier_paths.yaml` (`class_paths`).  
- Die Zielordner für Training und Test kommen aus `config/train_test_folders.yaml` (`train_path`, `test_path`).  
- Für jede Klasse werden die Unterordner `Inbox` und `SentItems` im Trainings- und Testdatensatz geprüft.  
- Enthält ein Zielordner weniger als `-n` E-Mails, sucht das Skript rekursiv in den passenden Quellordnern nach gleichnamigen `Inbox`- bzw. `SentItems`-Ordnern.  
- Verschoben werden nur `.msg`- und `.eml`-Dateien, deren E-Mail-Datum erfolgreich gelesen werden kann und älter als die mit `--min-age-days` konfigurierte Mindestanzahl an Tagen ist.  
- Nach dem Verschieben bereinigt das Skript leere Quellordner, sofern darin nur noch Summary-Dateien wie `.emails_summary.md`, `.Inbox_summary.md` oder `.SentItems_summary.md` liegen.  

**Alter der E-Mails:**

Eine E-Mail gilt als alt genug, wenn ihr extrahiertes E-Mail-Datum mehr als die mit `--min-age-days` gesetzte Anzahl an Tagen zurückliegt. Standardmäßig verwendet das Skript **180 Tage**. Das Argument `-n` steuert weiterhin ausschließlich die gewünschte Mindestanzahl an E-Mails pro Zielordner.

**Optionen:**

- `-n`: Mindestanzahl an E-Mails pro `Inbox`- bzw. `SentItems`-Ordner. Standard: `100`.  
- `--min-age-days`: Mindestalter der zu verschiebenden E-Mails in Tagen. Standard: `180`.  
- `--config-paths`: Pfad zu `classifier_paths.yaml`. Standard: `config/classifier_paths.yaml`.  
- `--config-folders`: Pfad zu `train_test_folders.yaml`. Standard: `config/train_test_folders.yaml`.  

**Hinweis:** Das Skript verschiebt Dateien aus den Quellordnern in die Trainings- und Testordner; es kopiert sie nicht.

### Klassen zusammenfassen (Data Augmentation)
Analysiert Trainingsordner und erstellt LLM-Zusammenfassungen für Klassen mit wenigen Daten (<= 50 E-Mails). Diese Zusammenfassungen enthalten Informationen über Themen, Stil und beteiligtes Personal aus der `th_personal.db`.
```bash
python scripts/summarize_classes.py
```

### Synthetische E-Mails generieren
Generiert künstliche E-Mails basierend auf den zuvor erstellten Klassenzusammenfassungen, um den Trainingsdatensatz zu vergrößern.
```bash
python scripts/generate_synthetic_emails.py
```

---

## Wissensgraph & Personaldatenbank

Diese Skripte wurden in das eigenständige Package `th_personal_graph` ausgelagert und werden als ausführbare Module aufgerufen.

- **TH Personal Crawler (`python -m th_personal_graph.scripts.crawl_th_koeln_persons`):**  
  Crawlt das Personenverzeichnis der TH Köln nach Kontaktdaten, Fakultäten und Instituten.  
- **MOCOGI Datenextraktion (`python -m th_personal_graph.scripts.extract_mocogi_data`):**  
  Extrahiert Modulinformationen (Verantwortliche, Prüfer) aus der MOCOGI-API und verknüpft diese im Wissensgraphen.  
- **Wissensgraph visualisieren (`python -m th_personal_graph.scripts.visualize_knowledge_graph`):**  
  Generiert eine interaktive HTML-Visualisierung der Personaldatenbank.

Detaillierte Informationen zur Nutzung und den Parametern dieser Skripte finden Sie auf der Seite **[Personaldatenbank & Personen-Steckbriefe](profiles.md)** sowie in der **[Dokumentation des TH Personal Graph Packages](../packages/th-personal-graph/index.md)**.

---

## Wissensbasis & Memory

### Memory indexieren (Crawler)
Indexiert Dokumente aus den in der Konfiguration definierten Pfaden in die Vektordatenbank.
```bash
mcp-uni memory update
```
Oder direkt über das Skript:
```bash
python scripts/index_memory.py
```

### Vorlesungsskripte zusammenfassen
Sucht nach PDFs in einem Ordner und generiert kompakte Markdown-Zusammenfassungen. Überspringt Dateien, die bereits verarbeitet wurden.
```bash
python scripts/summarize_lectures.py /pfad/zu/vorlesungen
```

### Wissensgraph der Dokumentenmetadaten aufbauen
Baut den Wissensgraphen aus extrahierten E-Mail-Zusammenfassungen und anderen Quellen in `university.db` auf.
```bash
python scripts/build_knowledge_graph.py
```

### OKF-Bundles visualisieren
Visualisiert alle konfigurierten `okf`-Ordner, die parallel zu einem `Memory`-Ordner liegen, als interaktive HTML-Seiten. Die Dateien werden in `data/okf/` gespeichert. Beim ersten Aufruf wird der offizielle `reference-agent` aus dem [OKF-Repository](https://github.com/open-knowledge-format/open-knowledge-format#visualize) installiert.
```text
visualize_all_okf.bat
```

---

## Termine, Kolloquien & Sonstiges

### Kolloquiums-Konfiguration erstellen
Erstellt JSON-Konfigurationsdateien für den `colloquium-protocol-creator`.
```bash
python scripts/create_colloquium_config.py "Name des Kandidaten" --date "2023-10-27" --time "10:00" --location-type campus --room "R3.14"
```

### Embeddings visualisieren
Erstellt eine 2D-Visualisierung der E-Mail-Embeddings mittels t-SNE zur Analyse der Trennbarkeit der E-Mail-Klassen.
```bash
python scripts/visualize_embeddings.py
```
