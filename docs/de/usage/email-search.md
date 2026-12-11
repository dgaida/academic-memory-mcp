# E-Mail Suche

Die E-Mail Suche ist eine schnelle lokale Oberfläche zum Finden archivierter `.msg`- und `.eml`-Dateien. Sie ist für Situationen gedacht, in denen Sie rasch Kontext zu einer Person, einem Betreff, einer E-Mail-Adresse oder einem archivierten Vorgang benötigen, ohne Outlook manuell zu durchsuchen.

!!! info "Abgrenzung"
    Diese Seite beschreibt die Suche in archivierten E-Mails. Für die Suche in beliebigen Dokumenten, PDFs, Skripten und Memory-Ordnern verwenden Sie die [Dateisuche](index.md#suche-search).

## Starten

!!! warning "Veraltet"
    `email_search_gui.py`, `email_class_gui.py` und `appointment_gui.py` (Gradio) sind **veraltet (deprecated)** und werden nicht mehr gepflegt. Bitte stattdessen `email_class_gui_nicegui.py` verwenden.

Für die kompakte Gradio-Schnellsuche:

```bash
python scripts/email_search_gui.py
```

Für die thematische Suche nach E-Mail-Klassen mit Personenprofilen:

```bash
python scripts/email_class_gui.py
```

Für die moderne NiceGUI-Oberfläche mit Klassensuche, Schnellsuche und Terminkontext:

```bash
python scripts/email_class_gui_nicegui.py
```

## Welche Oberfläche für welchen Zweck?

| Oberfläche | Zweck | Typische Nutzung |
|---|---|---|
| `email_search_gui.py` | Schnelle Volltext- und Metadatensuche über archivierte E-Mails. | Name, E-Mail-Adresse, Betreff oder Dateiname suchen. |
| `email_class_gui.py` | Suche innerhalb einer E-Mail-Klasse. | Alle Kontakte und Mails zu `BachelorThesis`, `PAV_*`, `PraxisProjekt` usw. anzeigen. |
| `email_class_gui_nicegui.py` | Erweiterte Oberfläche für Suche, Klassen, Steckbriefe und Wochen-Termine. | Kontext vor Besprechungen oder bei unklarer Zuordnung finden. |

## Funktionen der Schnellsuche

- **Fuzzy-Suche:** Findet Treffer trotz abweichender Schreibweise, Bindestrichen, Leerzeichen oder Sonderzeichen.  
- **Autovervollständigung:** Schlägt Namen, E-Mail-Adressen und häufige Suchbegriffe während der Eingabe vor.  
- **Inbox/SentItems-Trennung:** Zeigt empfangene und gesendete E-Mails getrennt an.  
- **Vorschau:** Öffnet den Inhalt einer E-Mail direkt in der Oberfläche.  
- **Outlook- und Explorer-Integration:** Öffnet die gefundene Mail oder ihren Ordner direkt.  
- **Empfänger-Suche für SentItems:** Gesendete E-Mails werden auch über Empfänger und Pfad gefunden, nicht nur über den Absender.  

## Datenquellen

Die Suche indiziert lokale E-Mail-Dateien aus den konfigurierten Archivpfaden:

- `config/classifier_paths.yaml`: Hauptquelle für E-Mail-Klassen und Zielordner.  
- `config/train_test_folders.yaml`: optionale Trainings- und Testdatenpfade.  

Die Suche liest keine Live-Daten direkt aus Outlook, sondern arbeitet auf den exportierten und archivierten Dateien. Neue E-Mails müssen daher zunächst exportiert bzw. archiviert werden.

## Cache-Dateien

Die GUI nutzt lokale Cache-Dateien in `data/cache/`, damit Suchanfragen nicht jedes Mal das gesamte Dateisystem scannen müssen.

### `data/cache/email_search_cache.json`

Enthält eine Liste indizierter E-Mails mit Metadaten wie:

- `subject`: Betreff,  
- `from`: Absenderadresse,  
- `from_name`: Anzeigename des Absenders,  
- `to`: Empfänger mit Name und Adresse,  
- `date`: Datum im ISO-Format,  
- `path`: absoluter Pfad zur E-Mail-Datei,  
- `filename`: Dateiname,  
- `folder`: erkannter Ordnerbereich, meist `Inbox` oder `SentItems`.  

Der Cache wird beim Start aktualisiert, wenn neue oder geänderte E-Mail-Dateien erkannt werden.

### `data/cache/suggestions_cache.json`

Enthält Suchvorschläge als flache Liste von Strings. Der Cache wird aus Namen, E-Mail-Adressen und neuen Suchanfragen aufgebaut. Dadurch reagiert die Autovervollständigung sehr schnell.

## Wie die Suche Treffer findet

Die Suchlogik normalisiert Suchanfragen und E-Mail-Felder:

1. Text wird in Kleinbuchstaben umgewandelt.  
2. Leerzeichen, Bindestriche und Sonderzeichen werden entfernt.  
3. Der Suchbegriff wird mit Betreff, Absender, Empfängern, Dateiname und Pfad verglichen.  

Beispiel: Eine Suche nach `Campus IT`, `campus-it` oder `campusit` kann dieselbe E-Mail-Adresse `support@campus-it.th-koeln.de` finden.

## SentItems-Erkennung

Gesendete E-Mails sind besonders, weil der Absender meist der Tool-Nutzer selbst ist. Damit die Suche trotzdem E-Mails an Studierende findet, werden drei Signale kombiniert:

1. Empfänger (`To`) werden vollständig indiziert.  
2. Der Dateipfad wird durchsucht, weil er oft den Studierendenordner enthält.  
3. Ordnernamen wie `SentItems`, `Sent Items`, `Gesendete Elemente`, `Gesendete Objekte` oder `Sent` werden automatisch als gesendete Elemente erkannt.  

## Suche nach E-Mail-Klassen

Wenn Sie sich nicht an den Namen erinnern, aber an das Thema, nutzen Sie die Klassensuche. Wählen Sie z. B. `BachelorThesis`, `MasterThesis`, `PraxisProjekt`, `WASP` oder eine `PAV_*`-Klasse. Die Oberfläche zeigt anschließend:

- alle bekannten E-Mail-Adressen dieser Klasse,  
- Anzahl und Richtung der Kommunikation,  
- getrennte Listen für Inbox und SentItems,  
- Vorschau der ausgewählten E-Mail,  
- optional vorhandene oder generierbare Personen-Steckbriefe.  

## NiceGUI-Erweiterung

Die NiceGUI-Oberfläche bündelt mehrere Sichten:

- aktuelle E-Mail-Suche,  
- E-Mail-Klassen und Kontakte,  
- Personen-Steckbriefe,  
- semantische E-Mail-Suche,  
- Wochen-Termine mit passendem Studierenden- oder Personenordner.  

Sie ist besonders nützlich, wenn Sie vor einem Termin schnell den bisherigen E-Mail-Verlauf, die Klasse des Vorgangs und den Steckbrief einer Person sehen möchten.

## Typische Suchbeispiele

| Ziel | Suchbegriff |
|---|---|
| Kontakt finden | `max.mustermann` |
| Gesendete E-Mail finden | `Mustermann Kolloquium Zoom` |
| Campus-IT-Vorgang finden | `Campus IT Zertifikat` |
| Abschlussarbeit suchen | `Expose Bachelorarbeit Mustermann` |
| Mail mit Anhang wiederfinden | `finale Abgabe pdf` |

## Fehlerbehebung

| Problem | Lösung |
|---|---|
| Neue E-Mail erscheint nicht | Prüfen, ob die Datei in einem konfigurierten Archivpfad liegt; GUI neu starten oder Cache aktualisieren lassen. |
| Gesendete Mail fehlt | Prüfen, ob der Ordnername als SentItems erkannt wird und Empfängerinformationen im `.msg`/`.eml` vorhanden sind. |
| Vorschläge wirken veraltet | `data/cache/suggestions_cache.json` kann gelöscht werden; er wird neu aufgebaut. |
| Suche ist langsam | Prüfen, ob sehr große nicht benötigte Archivpfade eingebunden sind. |
| Outlook-Öffnen funktioniert nicht | Prüfen, ob Outlook installiert ist und der Dateipfad noch existiert. |

## Weiterführende Seiten

- [E-Mail Workflow](email-workflow.md)  
- [Terminverwaltung](appointment-management.md)  
- [Personen-Steckbriefe](profiles.md)  
- [Dateisuche](index.md#suche-search)  
