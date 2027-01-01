# Automatische Aktualisierung mit dem Watchdog

## Aufgabe

Der Watchdog hält fachliche Memory-Indizes aktuell. Er überwacht die Memory-Ordner aus `config/classifier_memory_paths.yaml` und verarbeitet unterstützte Dateien nach einer kurzen Debounce-Zeit.

```bash
mcp-uni watch --gui
```

Die Oberfläche läuft standardmäßig unter `http://127.0.0.1:8088`.

## Verarbeitung einer Dateiänderung

```mermaid
flowchart LR
    A[Dateiänderung] --> B[Parser]
    B --> C[768/128 Token-Chunks]
    C --> D[BGE-M3]
    D --> E[Qdrant]
    C --> F[BM25]
    E --> G[Watchdog-GUI]
    F --> G
    A --> H[OKF bei PDF]
```

Bei Änderungen ersetzt der Watchdog alle alten Chunks der Quelldatei. Bei Datei- oder Ordnerlöschungen entfernt er die betroffenen Chunks. Beim Start prüft er alle konfigurierten Memory-Ordner, sodass Änderungen während einer Unterbrechung nachgeholt werden. Dazu vergleicht er den SHA-256-Inhalts-Hash jeder Datei mit dem im Index gespeicherten Hash. Unveränderte Dateien werden weder erneut geparst noch gechunkt oder eingebettet. Bestehende Indizes ohne Hash-Metadaten werden beim ersten Start nach dieser Umstellung einmalig aktualisiert.

Fällige rekursive Ordnerzusammenfassungen und die persistente Memory-Indexierung
werden in zwei getrennten Workern parallel ausgeführt. Die Zusammenfassung nutzt
den konfigurierten Ollama-Dienst; die Memory-Indexierung arbeitet unabhängig davon
mit Parser, Embedding-Modell, Qdrant und BM25. Die anschließende OKF-Neuerzeugung
bleibt bewusst separat, damit sie nicht gleichzeitig mit der Memory-Indexierung
auf denselben Quelldokumenten arbeitet. Die GUI kann beide parallel laufenden
Aufgaben gleichzeitig anzeigen.

## Studentenordner und Semester

Beim Start und vor jedem Verarbeitungslauf prüft der Watchdog alle `Inbox`- und
`SentItems`-Ordner der konfigurierten E-Mailklassen. Für jede Person wird über
beide Richtungen hinweg die älteste Mail bestimmt; ein fehlender `Inbox`- oder
`SentItems`-Ordner ist dabei zulässig. Das Semester dieser ältesten Mail bestimmt
den Speicherort des gesamten Personenordners. Weicht der aktuelle Semesterordner
ab, verschiebt der Watchdog den Personenordner und seine `.Person_summary.md` in
das richtige Semester – sowohl vorwärts als auch rückwärts. So wird beispielsweise
`2025_SoSe/Valentin/SentItems` bei einer ältesten Mail vom November 2026 nach
`2026_27_WS/Valentin/SentItems` korrigiert. Leere alte Semesterordner können
anschließend durch `suggest_temp_file_cleanup` erkannt werden.

Die `.emails_summary.md`, `.Inbox_summary.md` und `.SentItems_summary.md`
berücksichtigen neben den Mails im Archiv auch passende Mails aus den
konfigurierten Trainings- und Testordnern. Dabei werden nur Mails berücksichtigt,
deren Maildatum höchstens 365 Tage zurückliegt. Der Watchdog protokolliert die
Suche sowie die Anzahl der gefundenen und berücksichtigten Mails.
Die Zuordnung erfolgt über Mailadressen: Bei `Inbox` wird der Absender, bei
`SentItems` werden die direkten Empfänger (`To` und `Cc`) verwendet. Pro
Dataset, Klasse und Mailordner wird dafür ein JSON-Adressindex neben dem
Klassenordner gepflegt.
Der Watchdog prüft auf Studentenebene immer zuerst beide Richtungen direkt
nacheinander, unabhängig davon, ob die physischen Unterordner existieren. Gibt
es reale oder virtuelle Mails in `Inbox` und `SentItems`, erzeugt er
`.emails_summary.md`. Nur wenn die Gegenrichtung auch im Train-/Testindex leer
ist, wird stattdessen ausschließlich `.Inbox_summary.md` beziehungsweise
`.SentItems_summary.md` erzeugt.

## Konsolidierte TODO-Übersicht pro E-Mailklasse

Zusätzlich erstellt und aktualisiert der Watchdog für jeden definierten
E-Mailklassen-Ordner eine `.todos_overview.md`:

- Er durchsucht ausschließlich den Ordner des aktuellen Semesters (z. B.  
  `2026_27_WS`) und des vorherigen Semesters (z. B. `2026_SoSe`).  
- Es werden nur `*_summary.md`-Dateien berücksichtigt, die **direkt** in diesen  
  beiden Semesterordnern liegen (keine weiteren Unterordner).  
- Aus jedem Abschnitt `Offene Aufgaben` werden offene Einträge extrahiert und  
  an das lokale LLM (`Summarizer.consolidate_todos`) übergeben.  
- Das LLM entfernt Duplikate, filtert ausschließlich Aufgaben für den  
  konfigurierten Tool-Besitzer (`config.user.name`) heraus und stellt erkannte  
  Deadlines bzw. Datumsangaben im Format `YYYY-MM-DD: ...` an den Anfang jeder  
  Aufgabe.  
- Anschließend sortiert der Watchdog deterministisch nach Dringlichkeit:  
  Aufgaben mit frühestem Datum stehen oben, Aufgaben ohne Datum folgen darunter.  
- Die Zusammenfassungs-Prompts in `Summarizer` weisen das Modell an, bei  
  offenen Aufgaben stets die Deadline oder – falls nicht bekannt – das Datum
  der zugehörigen E-Mail bzw. des Dokuments im Format `YYYY-MM-DD` sowie die  
  zuständige Person (`[Zuständig: <Name>]`) anzugeben.  
- Änderungen an `.todos_overview.md` selbst lösen keine erneute  
  Watchdog-Verarbeitung aus.  
- Eine vorhandene `.todos_overview.md` wird nur neu erstellt, wenn sie älter  
  als die neueste berücksichtigte `*_summary.md` ist. Dadurch entfallen
  unveränderte LLM-Konsolidierungen beim Watchdog-Start.

## E-Mail-Tagging (Vorschläge & Freigabe)

Zusätzlich ruft der Watchdog das Skript `scripts/tag_emails.py` für die
konfigurierten E-Mailklassen aus `config/classifier_paths.yaml` auf:

1. Es werden alle E-Mails (`.eml` und `.msg`) der letzten 6 Monate pro  
   E-Mailklasse durchlaufen (konfigurierbar über `--months`).  
2. Für jede Mail schlägt das lokale LLM drei deutsche Schlagwörter vor, die  
   **temporär** in `data/metadata/email_tags.db` gespeichert werden.  
3. Nach Durchlauf einer Klasse werden Duplikate zusammengeführt und gezählt.  
   Das lokale LLM konsolidiert die Liste auf Klassen-Tags und liefert eine
   Äquivalenzliste `Klassen-Tag -> [temporäre Tags]`.  
4. Klassen-Vorschläge, Äquivalenzliste und Rohhäufigkeiten werden ohne  
   Checkboxen in `<Klassenordner>/.tags_suggestions.md` gespeichert. Sie sind
   nicht direkt durch Nutzer freigebbar. Ist die Datei älter als zwei Wochen,
   darf das LLM bei ihrer Neuerzeugung alle Klassen-Tags frei verändern.  
5. Anschließend führt das LLM alle Klassen-Tags eines Clusters samt Häufigkeit  
   zu 20 clusterweit passenden Tags zusammen. Die freigebbare Datei liegt als
   `<cluster-slug>.tags_suggestions.md` unter `data/cache/` und enthält das
   Mapping `Cluster-Tag -> Klasse :: Klassen-Tag`.  
6. Ändert sich eine Klassen-Datei, wird das zugehörige Cluster aktualisiert.  
   Bei geänderter Cluster-Zusammensetzung wird die Cluster-Taxonomie vollständig
   erneuert. Sonst bleiben mit `[x]` bestätigte Cluster-Tags samt Zuordnung
   unverändert; nicht bestätigte Vorschläge dürfen geändert werden und das LLM
   darf höchstens einen wirklich notwendigen neuen Tag ergänzen.  
7. Nach Prüfung und Freigabe der Cluster-Tags überschreibt das zweite Skript  
   die temporären Tags in SQLite über beide Mapping-Ebenen mit den
   deduplizierten finalen Cluster-Tags:

```bash
python scripts/apply_email_tags.py
```

Werden zwei temporäre Tags einer Mail auf dasselbe finale Tag gemappt, erhält
die Mail entsprechend nur zwei statt drei finale Tags.

## Was zeigt die GUI?

Die GUI zeigt ausschließlich Ergebnisse erfolgreicher persistenter Indexoperationen:

- Quelldatei und Zielindex,  
- Status `indexed` oder `deleted`,  
- Pfad unter `data/memory/<Indexname>`,  
- Embedding-Modell,  
- Chunkgröße und Overlap,  
- Speicherstatus von Qdrant und BM25,  
- Anzahl und Inhalt der tatsächlich gespeicherten Chunks,  
- Zeitpunkt der Verarbeitung.  

Die angezeigten Chunks sind keine separaten Vorschauen. Es sind dieselben Texte, die Qdrant als Payload und BM25 über `corpus.json` durchsuchen.

## OKF-Aktualisierung

Bei PDF-Änderungen baut der Watchdog zusätzlich das benachbarte OKF-Bundle neu. OKF und Memory-Index sind getrennte Wissensquellen: Der Memory-Index bewahrt Originalpassagen, OKF extrahiert strukturierte Begriffe, Regeln und Tabellen.

`suggest_temp_file_cleanup` empfiehlt generierte `.*_summary.md`-Dateien nur,
wenn sie seit mindestens einem Jahr nicht geändert wurden.
