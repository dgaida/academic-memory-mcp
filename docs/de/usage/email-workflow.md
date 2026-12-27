# Automatisiertes Verfassen und Verarbeiten von E-Mails

Der E-Mail Workflow beschreibt den Weg von exportierten Outlook-E-Mails bis zu klassifizierten, archivierten und bei Bedarf beantworteten Vorgängen. Er kombiniert lokale Klassifikation, Personen- und Studierendenkontext, RAG-Suche, Outlook-Integration, Anhänge und Kalenderlogik.

!!! info "Ziel des Workflows"
    Der Workflow soll wiederkehrende Hochschulkommunikation beschleunigen, ohne die fachliche Kontrolle abzugeben. Die GUI schlägt Aktionen vor, zeigt Kontext an und erzeugt Entwürfe; die Entscheidung bleibt beim Nutzer.

## Gesamtprozess

```mermaid
graph TD
    A[Outlook Export] --> B[Inbox / Quellordner]
    B --> C[NiceGUI]
    C --> D[Klassifikation]
    D --> E[Archivpfad bestimmen]
    E --> F[Kontext laden]
    F --> G[Aktion wählen]
    G --> H[Antwort, Archiv, Aufgabe oder Termin]
    H --> I[Berichte und Summaries]
```

## 1. Daten aus Outlook bereitstellen

Das System arbeitet lokal auf exportierten Dateien. E-Mails werden als `.msg` gespeichert, Kalenderdaten als Markdown-Dateien exportiert.

Typische Quellen:

- E-Mails aus Outlook, meist im Eingangsordner oder in einem Exportordner.  
- `data/appointments.md` für bestehende Termine.  
- `data/free_slots.md` für freie Zeitfenster.  
- Anhänge wie Abschlussarbeiten, Exposés oder Formulare.  

Die Outlook-Makros sind unter [Outlook Makros](outlook-macros.md) beschrieben.

## 2. GUI starten

Der zentrale Workflow läuft über die NiceGUI-Oberfläche. Auch `process_sorted_mails.bat` startet diese Oberfläche:

Über **„Beenden“** in der Kopfzeile lässt sich die Oberfläche kontrolliert herunterfahren. Auch ein Abbruch über Strg+C wird ohne Python-Traceback als normaler Benutzerabbruch behandelt.

```bash
python scripts/process_sorted_emails.py
```

Die GUI übernimmt Einlesen, Klassifikation, Vorsortierung, Detailprüfung und Ausführung der gewählten Aktionen. Manuelle Vorsortier-Skripte sind im Normalfall nicht erforderlich.

Nach einem erfolgreich abgeschlossenen Antwortprozess verwendet die Detailkarte den neuen Archivpfad für **„E-Mail öffnen“**. Die Karte erhält einen grünen Rahmen und die Kennzeichnung **„Verarbeitet“**; **„Antwortprozess starten“** ist anschließend deaktiviert. Sind alle Detailkarten verarbeitet, wird auch die Stapelaktion **„Alle E-Mails im Detail-Tab verarbeiten“** deaktiviert. Fehlgeschlagene Läufe bleiben für einen erneuten Versuch aktiv.

## Live-Prozessgraph und Debugging

Der Tab **„Prozessgraph“** stellt den Antwortlauf in Echtzeit als gerichteten Graphen dar. Ein laufender Schritt ist blau, ein abgeschlossener Schritt grün, ein übersprungener Schritt grau und ein fehlgeschlagener Schritt rot markiert. Der Graph enthält abhängig vom tatsächlichen Lauf unter anderem:

- Eingangsmail, bisherige Konversation und Personen-Steckbrief,  
- erzeugte Suchfragen sowie gelieferte Memory-Chunks,  
- OKF-Artefakte und Inhalte aus konfigurierten Webseiten,  
- LLM-Aufrufe und die dabei verwendeten Prompts und Antworten,  
- Tool-Aufrufe einschließlich `appointments.md` und `free_slots.md`,  
- Mailentwurf und finalen Outlook-Entwurf oder Datei-Fallback.  

Ein Klick auf einen Knoten oder eine Kante zeigt die zugehörigen Ein-, Ausgabe- oder Transportdaten im JSON-Inspektor unterhalb des Graphen. Läufe werden in `data/process_traces/` persistiert. Über die Lauf-Auswahl können deshalb neben der aktuell verarbeiteten E-Mail auch bereits abgeschlossene oder fehlgeschlagene Antwortprozesse untersucht werden.

Der Knoten **„Vektordatenbank“** enthält den Indexpfad, jede einzelne Suchanfrage, `top_k`, Trefferzahl, Treffer mit Score, Quelle und vollständigem Chunk sowie die tatsächlich für den LLM-Kontext ausgewählten Chunks. Erfolglose Anfragen werden mit null Treffern dokumentiert und nicht mehr als leerer Diagnoseknoten dargestellt.

## 3. Automatische Klassifikation

Beim Scan analysiert das System die E-Mail und ordnet sie einer E-Mail-Klasse zu. Die Klasse bestimmt den fachlichen Kontext und den Zielordner.

Beispiele für Klassen:

- `BachelorThesis`, `MasterThesis`, `PraxisProjekt`, `InformatikProjekt`,  
- `PAV_Prüfungsanmeldung`, `PAV_Nachteilsausgleich`, `PAV_PO-Wechsel`,  
- modulbezogene Klassen wie `BA_DL_ML_KI`,  
- organisatorische Klassen wie `Campus-IT`, `Institutssitzung` oder `TH_Dekanat`.  

Die Zielpfade stehen in `config/classifier_paths.yaml`.

## 4. Namen und Archivpfade bestimmen

Nach der Klassifikation wird der passende Personen- oder Studierendenordner bestimmt. Das System nutzt eine robuste Namensextraktion:

1. „Im Auftrag von“-Header werden zuerst berücksichtigt.  
2. Anzeigename und E-Mail-Lokalteil werden per Greedy Matching abgeglichen.  
3. Wenn nötig, werden punktgetrennte E-Mail-Bestandteile verwendet.  
4. Namen werden normalisiert und in Title Case gebracht.  
5. SentItems werden grundsätzlich archiviert und benötigen keine Antwortaktion.  

Archivstruktur:

```text
<Klasse>/<Semester>/<Nachname>/Inbox/<datum> - <betreff>.msg
<Klasse>/<Semester>/<Nachname>/SentItems/<datum> - <betreff>.msg
```

Diese personenbezogene Struktur gilt auch für BA- und MA-Modulklassen. Existiert unter dem konfigurierten Klassenpfad bereits ein passender Studierendenordner, wird dieser wiederverwendet; andernfalls legt das System ihn unter `<Semester>/<Nachname>/` neu an.

## 5. Tab 1: Schnell-Einsortierung

Tab 1 ist für viele E-Mails gedacht, bei denen die automatische Klassifikation plausibel ist.

Funktionen:

- Scan und Klassifikation ohne sofortiges Verschieben.  
- Getrennte Listen für Inbox und SentItems.  
- Anzeige aller sortierten E-Mails, damit nichts verdeckt wird.  
- Öffnen der E-Mail oder des Ordners direkt aus der GUI.  
- Auswahl, ob Anhänge gespeichert werden sollen.  
- Massenarchivierung der bestätigten E-Mails.  
- Verschieben einzelner E-Mails nach Tab 2 für Detailprüfung.  

Wenn „Anhang speichern“ aktiviert ist, werden Anhänge im studentischen Hauptordner gespeichert, also eine Ebene oberhalb von `Inbox` oder `SentItems`.

## 6. Tab 2: Detailprüfung und Aktionsauswahl

Tab 2 ist für E-Mails gedacht, die eine Antwort, Terminlogik oder genauere Prüfung erfordern.

Angezeigt werden:

- KI-Kurzzusammenfassung der aktuellen E-Mail,  
- ähnliche frühere E-Mails aus dem Archiv,  
- Zielklasse und Zielordner,  
- mögliche Aktionen,  
- Regieanweisungen für das LLM,  
- Option zum Speichern von Anhängen.  

Regieanweisungen sind sinnvoll, wenn die Antwort einen bestimmten Ton oder Inhalt haben soll, z. B. „kurz und freundlich“, „Termine per Zoom vorschlagen“ oder „auf Prüfungsordnung verweisen“.

Das Feld **„Hinweise / Regieanweisungen“** ist nur bei **„1) Antwort schreiben“** sichtbar. Die Skill-Auswahl wird ausschließlich bei **„5) Nutze Skill“** eingeblendet.

## 7. Kontext für die Antwortgenerierung

Vor einer Antwort sammelt das System mehrere lokale Kontextquellen:

| Kontext | Zweck |
|---|---|
| aktuelle E-Mail | unmittelbares Anliegen verstehen. |
| bisheriger E-Mail-Verlauf | Absprachen und Historie berücksichtigen. |
| `.emails_summary.md` | kompakte Zusammenfassung des Personenordners. |
| Personen-Steckbrief | Anrede, Rolle, Themen und Kommunikationsstil. |
| Skills und Klassendokumente | fachspezifische Regeln und Arbeitsanweisungen. |
| RAG-Treffer | relevante Dokumente, Prüfungsordnungen oder Modulinfos. |
| Kalenderdaten | Konfliktprüfung und Terminvorschläge. |

Der technische RAG-Ablauf ist unter [RAG-Prozess](rag-process.md) beschrieben.

## 8. Aktionen

Die GUI schlägt eine Aktion vor. Sie können diese vor der Ausführung ändern.

Eine manuell gewählte Aktion bleibt auch bei **„Alle E-Mails im Detail-Tab verarbeiten“** verbindlich. Unmittelbar vor der Stapelverarbeitung synchronisiert die GUI die sichtbaren Auswahlfelder mit dem internen Zustand; ein Neurendern darf die Auswahl daher nicht auf den automatischen Vorschlag zurücksetzen.

| Aktion | Zweck | Ergebnis |
|---|---|---|
| **1) Antwort schreiben** | Antwortentwurf erzeugen, ggf. Termine erkennen und buchen. | Outlook-Entwurf oder Markdown-Fallback; optional Kalendertermin. |
| **2) Nur archivieren** | Keine Antwort erforderlich. | E-Mail wird abgelegt und als verarbeitet dokumentiert. |
| **3) Aufgabe „Anhang lesen“** | Finale Abgaben oder wichtige Anhänge nachhalten. | Anhänge speichern und Kalender-Erinnerung für Korrektur anlegen. |
| **4) Kolloquium-Termin** | Abschlussvortrag planen. | Termin anlegen, `config.json` im Studierendenordner aktualisieren. |

Automatische Archivierung wird vorgeschlagen, wenn eine E-Mail alt ist, bereits beantwortet wurde oder im Ordner `SentItems` liegt.

Die technischen Kontextquellen sind nur interne Arbeitsgrundlagen. Ein erzeugter E-Mail-Text erwähnt weder Wissensquellen, Retrieval, RAG, Memory-Chunks noch fehlende Angaben in einer Datenbasis. Falls eine Information nicht verlässlich bestimmt werden kann, formuliert der Entwurf dies natürlich aus Sicht des Absenders, ohne den technischen Erstellungsprozess offenzulegen.

## 9. Terminlogik in Aktion 1

Bei „Antwort schreiben“ erkennt das System Terminanfragen und Zusagen:

1. Allgemeine Anfrage: freie Slots aus `data/free_slots.md` vorschlagen.  
2. Konkreter Vorschlag: gegen `data/appointments.md` prüfen.  
3. Zusage: Termin buchen, wenn frei.  
4. Konflikt: Alternativen vorschlagen.  

Kalenderbuchungen erfolgen über `manage_calendar_appointment` in der Zeitzone `Europe/Berlin`.

## 10. Erzeugte Dateien und Berichte

| Datei | Inhalt |
|---|---|
| `sorted_emails.md` | Vorläufig klassifizierte E-Mails. |
| `emails_to_process.md` | E-Mails für Detailverarbeitung. |
| `processed_emails.md` | Abschlussbericht mit Status je E-Mail. |
| `.emails_summary.md` | Zusammenfassung des bisherigen Verlaufs im Personenordner. |
| `*_reply.md` | Fallback-Antwort, falls kein Outlook-Entwurf erstellt werden konnte. |
| `process_emails.log` | Detailliertes Logging der Verarbeitung. |
| `data/process_traces/*.json` | Persistierte Knoten, Kanten, Status und Diagnose-Payloads der Antwortläufe. |

## Typischer Arbeitsablauf

1. Outlook-E-Mails exportieren.  
2. GUI starten:  

```bash
python scripts/process_sorted_emails.py
```

3. In Tab 1 scannen und plausible E-Mails archivieren.  
4. Unklare oder zu beantwortende E-Mails nach Tab 2 verschieben.  
5. Kontext prüfen, Aktion wählen und ggf. Regieanweisung ergänzen.  
6. „Speichern & Ausführen“ wählen.  
7. Outlook-Entwurf, Kalendertermin, gespeicherte Anhänge und Berichte prüfen.  

## Fehlerbehebung

| Problem | Lösung |
|---|---|
| GUI zeigt keine E-Mails | `process_emails.log` prüfen und sicherstellen, dass der Quellordner Dateien enthält. |
| Falsche Klasse | In Tab 2 Zielklasse korrigieren; bei wiederholten Fehlern Trainingsdaten prüfen. |
| Anhänge fehlen | Prüfen, ob „Anhang speichern“ in Tab 1 oder Tab 2 aktiviert war. |
| Keine Antwort erzeugt | Ollama-Konfiguration und Fallback-Datei `*_reply.md` prüfen. |
| Termin nicht gebucht | `data/appointments.md`, `data/free_slots.md` und Konfliktlogik prüfen. |
| SentItems wird als Antwortfall angezeigt | Prüfen, ob der Pfad einen erkannten SentItems-Ordner enthält. |

## Weiterführende Seiten

- [E-Mail Suche](email-search.md)  
- [Terminverwaltung](appointment-management.md)  
- [Personen-Steckbriefe](profiles.md)  
- [RAG-Prozess](rag-process.md)  
- [E-Mail Klassifizierung](../packages/email-classifier/index.md)  
- [Konfiguration](../configuration.md)  
