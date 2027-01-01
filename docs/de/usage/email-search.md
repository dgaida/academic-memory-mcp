# E-Mail Suche

Die E-Mail Suche ist eine schnelle lokale Oberfläche zum Finden exportierter und archivierter `.msg`- und `.eml`-Dateien. Sie ist für Situationen gedacht, in denen Sie rasch Kontext zu einer Person, einem Betreff, einer E-Mail-Adresse oder einem archivierten Vorgang benötigen, ohne die lokalen Archivordner manuell zu durchsuchen.

!!! info "Abgrenzung"
    Diese Seite beschreibt die Suche in archivierten E-Mails. Für die Suche in beliebigen Dokumenten, PDFs, Skripten und Memory-Ordnern verwenden Sie die [Dateisuche](index.md#suche-search).

## Starten

!!! warning "Veraltet"
    `email_search_gui.py`, `email_class_gui.py` und `appointment_gui.py` (Gradio) sind **veraltet (deprecated)** und werden nicht mehr gepflegt. Bitte stattdessen `email_class_gui_nicegui.py` verwenden.

Starten Sie die zentrale Academic-Memory-Arbeitsoberfläche über den eigenen Starter:

```bash
academic_memory_dashboard.bat
```

Die Startansicht vereint Termine und datierte Aufgaben der kommenden sieben Tage,
einen lokalen kontextgestützten Nachrichtenentwurf, exakt alle in
`data/cache/email_class_clusters.json` definierten E-Mail-Cluster und die zehn häufigsten
Tags der vergangenen sechs Monate. Der Workflow-Button zählt E-Mails unter
`StudentMails/Inbox` und `StudentMails/SentItems` und führt nach dem Schließen der
Verarbeitungs-GUI nacheinander `replenish_datasets.py` und
`suggest_temp_file_cleanup.py` aus.

Die Arbeitszentrale wird über einen Eintrag im benutzerbezogenen Windows-Autostart
automatisch gestartet. Die Schaltfläche **E-Mail-Suche öffnen** startet links neben dem
Workflow-Button die bisherige Legacy-Suche in einem unabhängigen Prozess und einem
neuen Browser-Tab. Dadurch bleibt die Arbeitszentrale gleichzeitig bedienbar.

Bei Kanal **E-Mail** wird der erzeugte Text zusätzlich mit Betreff, An- und CC-Empfängern
als Outlook-Entwurf geöffnet, sofern Outlook bereits läuft. Ist Outlook geschlossen,
bleibt der Text in der Arbeitszentrale erhalten. Entwürfe für **Discord** und **ILU**
werden ausschließlich im vergrößerten Textfeld zum Bearbeiten und Kopieren angezeigt.
Über **Beenden** in der Kopfzeile lässt sich die Arbeitszentrale kontrolliert schließen.
Die Empfängerfelder akzeptieren neben Vorschlägen aus der lokalen Adressdatenbank auch frei
eingegebene E-Mail-Adressen. Solche unbekannten Adressen gelten nur für den aktuellen Entwurf
und werden nicht in `email_addresses.db` gespeichert. Nach der Cluster- oder Klassenwahl zeigt
die Oberfläche den vorgesehenen Suchkontext an. Unter dem fertigen Entwurf listet sie die
konkret verwendeten lokalen Quelldateien auf.

Ein Klick auf einen Termin der Startseite öffnet die bisherige Termin-/Steckbriefansicht mit
Teilnehmer-E-Mails, Personen- und Klassenordnern, Steckbrief sowie Ordner-Zusammenfassung. Die
redundante Liste „Termine dieser Woche“ entfällt in dieser Detailansicht; **Zurück** führt zur
Startseite. Der entsprechende Tab ist in der separaten Legacy-GUI ausgeblendet.

Die Clusteransicht bietet getrennte Inbox-/SentItems-Listen, Tagfilter, eine
Explorer-artige Baumansicht, klassenspezifische Termine und Aufgaben sowie eine Suche
über E-Mails und Pfade. Aufgaben werden beim Abhaken direkt in der jeweiligen
`.todos_overview.md` aktualisiert. Die Clusterdefinition wird unverändert aus
`data/cache/email_class_clusters.json` übernommen; Cluster werden nicht zusammengeführt.
Der Tab **Tags persistieren** zeigt ohne Klassen-Dropdown die 20 Vorschläge des gesamten
Clusters aus `data/cache/<cluster-slug>.tags_suggestions.md`. Diese Cluster-Tags sind als
Checkboxen freigebbar; Änderungen werden sofort in derselben Datei gespeichert. Zusätzlich
zeigt der Tab die zehn häufigsten Klassen-Tags samt Herkunftsklasse.
Ein Klick auf einen häufigen Tag öffnet den Cluster, in dem dieser Tag am häufigsten
vorkommt. Dateien und Ordner in der Baumansicht lassen sich per Doppelklick mit dem unter
Windows registrierten Standardprogramm öffnen. Ist ein Ordner ausgewählt, ist zusätzlich
die Schaltfläche **Ordner in Windows-Explorer öffnen** aktiv. Unter dem Baum zeigt die
Arbeitszentrale die in `config/web_sources.yaml` für die aktive Klasse oder alle Klassen
des Clusters hinterlegten Webseiten; ein Klick öffnet die Quelle in einem neuen Browser-Tab.

Die bisherige Legacy-Oberfläche mit Personen-, Bewertungs- und Steckbrieffunktionen
wird weiterhin mit `email_class_nice_gui.bat` gestartet. Technisch ist sie außerdem über
den Legacy-Schalter verfügbar:

```bash
python scripts/email_class_gui_nicegui.py --legacy
```

## Eine Oberfläche für das gesamte E-Mail-Archiv

`email_class_gui_nicegui.py` ist die zentrale Oberfläche für die Arbeit mit den exportierten E-Mails. Ein Wechsel zwischen mehreren Suchprogrammen ist nicht mehr erforderlich. Die ausgewählte E-Mail-Klasse gilt dabei als gemeinsamer Kontext für die verschiedenen Ansichten.

Die separate Legacy-Anwendung bündelt fünf sichtbare Arbeitsbereiche:

1. **Letzte Mails der Klasse:** Zeigt für die ausgewählte Klasse jeweils die 50 neuesten Nachrichten aus `Inbox` und `SentItems`. So erhalten Sie sofort einen Überblick über die aktuelle Kommunikation.  
2. **Nach E-Mail-Adresse & Steckbrief:** Gruppiert Nachrichten nach Kontakt, trennt empfangene und gesendete E-Mails und zeigt einen vorhandenen Personen-Steckbrief an. Fehlt der Steckbrief, kann er direkt erzeugt werden.  
3. **E-Mail-Schnellsuche:** Sucht klassenübergreifend nach Namen, Adressen, Betreffzeilen, Dateinamen und Pfaden. Treffer lassen sich in der Oberfläche lesen oder als lokale Datei beziehungsweise Ordner öffnen.  
4. **Archiv-Themensuche:** Recherchiert ein frei formuliertes Thema innerhalb des ausgewählten E-Mail-Archivs. Dafür werden zunächst Zusammenfassungen ausgewertet und anschließend relevante Originalmails geprüft.  
5. **Projekt- und Abschlussarbeiten bewerten:** Findet passende Studierendenordner, zeigt eingereichte Dokumente und Bewertungskonfigurationen und startet die integrierte Erstellung der Bewertungsunterlagen.  

Die Ansicht **Wochen-Termine & Steckbrief** bleibt funktional erhalten, wird jedoch über einen
Termin in der Arbeitszentrale geöffnet und nicht mehr als eigener Legacy-Tab angezeigt.

Vom Nutzer in der Cluster-`.tags_suggestions.md` mit `[x]` freigegebene Tags übernimmt der
Watchdog automatisch in die Tag-Datenbank, sobald die Cache-Datei neuer als der letzte
gespeicherte Bearbeitungsstand dieses Clusters ist. Klassen-Dateien enthalten keine
Checkboxen und dienen ausschließlich als Eingabe für die Cluster-Konsolidierung.

Bei einer Neuerzeugung von `data/cache/email_class_clusters.json` liest
`scripts/cluster_email_classes.py` zusätzlich den Steckbrief des Tool-Owners aus dem
konfigurierten `profiles_dir` und alle `.Memory_summary.md`-Dateien innerhalb des jeweiligen
E-Mail-Klassenordners. Darin dokumentierte Funktionen wie Prüfungsausschussvorsitz oder Dekan
fließen als Rollenkontext ein; die Memory-Zusammenfassungen ergänzen den fachlichen Inhalt der
Klasse. Beides begünstigt passende Cluster, ohne Klassen automatisch zusammenzuführen.

Die dabei verwendeten Kurzbeschreibungen der einzelnen E-Mail-Klassen werden separat in
`data/cache/email_class_descriptions.json` gespeichert. Das Skript verwendet diesen Cache für
weitere Clusterläufe unverändert. Es erstellt ihn erst neu, wenn er mindestens 60 Tage alt ist
oder sich die in `config/classifier_paths.yaml` konfigurierte Klassenmenge geändert hat. Mit der
lokalen Datei `cluster_email_classes.bat` lässt sich die Clusterbildung durch das konfigurierte
Ollama-LLM direkt starten. Die Option `--summary-cache` erlaubt bei Bedarf einen abweichenden
Cache-Pfad.

Damit deckt die NiceGUI-Oberfläche die frühere Schnell- und Klassensuche ab und ergänzt sie um Personen-, Termin-, Recherche- und Bewertungsfunktionen.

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

### Abgegrenzte Archiv-Themensuche in NiceGUI

Der zusätzliche Tab **„Archiv-Themensuche (nur EMailArchiv)“** folgt bewusst einer engeren Abgrenzung als die allgemeine Schnellsuche:

1. Wählen Sie oben eine E-Mail-Klasse aus.  
2. Die Oberfläche übernimmt ausschließlich den zugehörigen Pfad aus `class_paths` in `config/classifier_paths.yaml`.  
3. Geben Sie ein Thema ein, zum Beispiel `Nachholtermin`, `Benotung` oder `Raumreservierung`.  
4. Die Suche lädt `.opencode/skills/emailarchiv-themenrecherche/SKILL.md` und übergibt diese Arbeitsanweisung an das in `config/models.yaml` konfigurierte lokale Ollama-Modell (`gemma4:e4b` in der Standardkonfiguration).  
5. Ollama bewertet die Markdown-Zusammenfassungen blockweise, grenzt damit relevante Ordner ein und prüft anschließend die dortigen originalen `.msg`- und `.eml`-Dateien semantisch.  

Ausgewertet werden insbesondere `.emails_summary.md`, `.Inbox_summary.md`, `.SentItems_summary.md` und hierarchische Dateien wie `.<Ordnername>_summary.md`. Das Ergebnis enthält einen begründeten Recherchebericht und eine Liste relevanter Originalmails mit Datum, Betreff, relativem Archivpfad und Relevanzbegründung. Ein Klick auf eine Mail zeigt ihren vollständigen Inhalt.

!!! warning "Keine Trainings- und Testdaten"
    Die Archiv-Themensuche bezieht keine Pfade aus `config/train_test_folders.yaml` ein. Sie durchsucht weder Trainings- noch Testdatenordner, selbst wenn dort dieselbe E-Mail-Klasse vorkommt. Diese Einschränkung wird im Tab, in der Statusmeldung und in der Trefferansicht angezeigt.

Die Recherche läuft lokal über Ollama und orientiert sich am mehrstufigen Vorgehen eines OpenCode-Agenten: Skill lesen, Archiv hierarchisch eingrenzen, Originalquellen prüfen und eine belegte Antwort formulieren. Bei großen Archiven werden alle Zusammenfassungen in mehreren Modellblöcken berücksichtigt, statt den Kontext stillschweigend abzuschneiden.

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

### Projekt- und Abschlussarbeiten bewerten

Der Tab **„Projekt- und Abschlussarbeiten bewerten“** bindet den
[`colloquium-protocol-creator`](https://dgaida.github.io/colloquium-protocol-creator/)
direkt in die NiceGUI-Oberfläche ein:

1. Das Klassenmenü enthält ausschließlich Einträge aus `config/classifier_paths.yaml`, deren Zielpfad unter `BachelorMasterThesen` liegt.  
2. Nach der Auswahl prüft die Oberfläche ausschließlich Studierendenordner auf Rekursionstiefe 2 (`Klasse/Semester/Studierende`). Angezeigt werden Studierendenordner, die direkt mindestens eine `.pdf`- oder `.docx`-Datei, aber noch keine `bewertung_*.tex`-Datei enthalten. Tiefere Unterordner werden weder geprüft noch angezeigt.  
3. Ein Klick auf einen Ordner zeigt dessen Dateien; ein weiterer Klick öffnet eine Datei mit der Standardanwendung.  
4. Vorhandene `config_*.json`-Dateien werden als einzelne Eingabefelder dargestellt. Änderungen werden unmittelbar in der JSON-Datei gespeichert.  
5. Fehlt die Konfiguration, erzeugt die GUI sie aus dem klassenabhängigen Original-Template im Ordner `config_templates` der installierten `colloquium-protocol-creator`-Abhängigkeit. Für Abschlussarbeiten wird das Campus-Kolloquiums-Template, für `WASP` das WASP1-Template und für andere Projektklassen das allgemeine Projekt-Template verwendet.  
6. **„Ordner öffnen“** öffnet den ausgewählten Studierendenordner direkt im Datei-Explorer.  
7. `pdf.filename` ist ein Dropdown mit allen PDF- und DOCX-Dateien (PDF zuerst). `task` ist auf `colloquium`, `project` und `review` begrenzt. Ein Task-Wechsel lädt sofort die Struktur des zugehörigen Original-Templates, entfernt nicht zum neuen Task gehörende Felder und übernimmt möglichst viele im neuen Schema vorhandene Werte, insbesondere PDF-, LLM- und Ausgabeangaben. Anschließend zeigt die GUI ausschließlich die Felder des gewählten Tasks. Jede Änderung in einem Dropdown oder Textfeld wird unmittelbar in die JSON-Datei geschrieben. `project.mark` und der unterstützte Alias `project.grade` sind Dropdowns mit den zulässigen Noten von `1.0` bis `5.0`. JSON-Felder mit einem booleschen Wert werden als Dropdown mit `True` und `False` dargestellt und als echte JSON-Booleans gespeichert.  
8. `colloquium.time` akzeptiert ausschließlich eine gültige Uhrzeit im Format `HH:MM`, `colloquium.date` ausschließlich ein gültiges Datum im Format `DD.MM.YYYY`. Ungültige oder unvollständige Werte werden nicht gespeichert.  
9. **„Bewertung erstellen“** startet die installierte Generator-Pipeline in einem separaten, explizit auf UTF-8 konfigurierten Python-Prozess. Dadurch funktionieren auch Unicode-Statusausgaben unter Windows und die GUI bleibt bei einem Generatorfehler aktiv.  

Beim Erstellen von Outlook-Entwürfen werden verschachtelte oder doppelte Empfängerangaben automatisch auf eindeutige E-Mail-Adressen reduziert. Dies verhindert beispielsweise ungültige Adressen der Form `'Name <mail@example.com>' <Name <mail@example.com>>`.

Die gesamte GUI protokolliert Start und Ende, Benutzeraktionen, Such- und Auswahlvorgänge, Konfigurationsänderungen, Hintergrundoperationen sowie Fehler mit Traceback in `data/logs/email-class-gui.log`. Die Datei rotiert bei 5 MB; fünf ältere Logdateien werden aufbewahrt. Meldungen aller von der GUI verwendeten Projektmodule laufen über denselben Root-Logger ebenfalls in diese Datei.

Die Abhängigkeit wird über `pyproject.toml` aus dem getaggten GitHub-Release installiert. Die GUI verwendet unmittelbar die dort gepflegten Templates, sodass keine abweichenden Kopien im Academic-Memory-Projekt entstehen.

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
