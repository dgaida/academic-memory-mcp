# Terminvorbereitung und Terminverwaltung

Die Terminverwaltung ist eine der zentralen Aktivitäten von MCP University. Sie verbindet Outlook-Termine mit E-Mail-Verläufen, Personen-Steckbriefen, Studierendenordnern und lokalen Dokumenten. So entsteht vor einem Gespräch ein gemeinsamer, überprüfbarer Kontext.

!!! tip "Schnellstart"  
    1. Outlook-Termine und freie Zeitfenster exportieren.  
    2. `python scripts/email_class_gui_nicegui.py` starten.  
    3. Den Tab **„Wochen-Termine & Steckbrief“** öffnen und einen Termin auswählen.  

## Was die Terminverwaltung leistet

- Wochenübersicht der aus Outlook exportierten Termine.  
- Ermittlung und Auswahl einzelner Teilnehmer.  
- Zuordnung zu einem passenden E-Mail-Archiv und Studierendenordner.  
- Anzeige der letzten E-Mails, Anhänge und `.emails_summary.md`.  
- Anzeige oder Aktualisierung des Personen-Steckbriefs.  
- Direkter Zugriff auf lokale Ordner und E-Mails.  
- Unterstützung von Terminanfragen, Konfliktprüfung und Buchungen im E-Mail-Workflow.  
- Hintergrundvorschläge für fehlende Teilnehmer anhand aktueller Klassen-E-Mails.  

Die aktuelle Oberfläche ist `scripts/email_class_gui_nicegui.py`. Die früheren separaten Appointment-/Gradio-Oberflächen gehören nicht zum unterstützten Workflow.

## Voraussetzungen und Datenquellen

| Quelle | Zweck |
|---|---|
| `data/appointments.md` | exportierte Outlook-Termine und Wochenübersicht |
| `data/free_slots.md` | verfügbare Zeitfenster für Vorschläge und Konflikte |
| `config/classifier_paths.yaml` | Zuordnung von E-Mail-Klassen und Archivpfaden |
| Studierenden- und Personenordner | E-Mails, Anhänge und Zusammenfassungen |
| konfigurierter Profilpfad | Personen-Steckbriefe |
| `data/cache/appointment_participant_suggestions.json` | analysierte Termine, Vorschläge und bestätigte Hinzufügungen |

Die Exporte werden normalerweise mit den [Outlook-Makros](outlook-macros.md) erzeugt. Die Pfade und Modelle werden über die Konfiguration bestimmt; lokale Installationen sollten keine festen Benutzerpfade voraussetzen.

## Ablauf eines ausgewählten Termins

```mermaid
flowchart TD
    Calendar[Outlook-Termin] --> Participants[Teilnehmer extrahieren]
    Participants --> Class[Archivklasse bestimmen]
    Class --> Folder[Personen- oder Studierendenordner finden]
    Folder --> Context[E-Mails, Summary und Steckbrief laden]
    Context --> Review[Gespräch vorbereiten und lokale Dateien öffnen]
```

Die Archivklasse wird in dieser Reihenfolge bestimmt:

1. Ein konfigurierter Klassenname im Termintitel.  
2. Der lokale E-Mail-Klassifizierer.  
3. Prüfung, ob im gefundenen Klassenpfad ein passender Teilnehmerordner existiert.  
4. Lokales Ollama-Fallback innerhalb der erlaubten Klassen.  
5. `Other`, wenn keine belastbare Zuordnung möglich ist.  

Bei mehreren eingeladenen Personen kann zwischen den Teilnehmern gewechselt werden. Summary, Steckbrief und E-Mail-Listen werden für die ausgewählte Person neu geladen. Für die Namenssuche gelten dieselben Regeln wie im E-Mail-Workflow: bevorzugt wird ein eindeutiges Matching zwischen Anzeigename und E-Mail-Lokalteil, danach ein Fallback auf punktgetrennte Bestandteile.

## Teilnehmerlose Termine

Enthält ein Termin noch keine Teilnehmer, analysiert die Arbeitszentrale ihn mit niedriger Priorität im Hintergrund. Aus dem Titel wird ein wahrscheinlicher Personenname ermittelt, etwa „Müller“ aus **„Bachelorarbeit Frau Müller“** oder „Mustermann“ aus **„Schulung Hr. Mustermann“**. Anschließend geschieht Folgendes:

1. Beim Laden der Terminliste werden alle Zeilen ohne Inhalt im Feld **Teilnehmer** gezählt. Für jeden dieser Termine wird eine Analyse gestartet; bereits analysierte Termine werden aus dem lokalen Cache übernommen.  
2. Die Suche bleibt auf den Ordner der bereits ermittelten E-Mail-Klasse beschränkt. Für `PAV_Divers` ist das beispielsweise `D:/TH_Koeln/PAV/EMailArchiv/Divers` (der tatsächliche Pfad kommt aus der Konfiguration).  
3. Aus dem Betreff werden Suchdaten extrahiert. Steht dort `Frau`, `Herr` oder `Hr.`, wird das unmittelbar folgende Wort als Name verwendet — auch dann, wenn Outlook es kleingeschrieben exportiert. Ohne diese Anrede wird das letzte großgeschriebene Wort im Betreff als Namenskandidat verwendet. Satzzeichen werden nicht als Bestandteil des Namens behandelt; die Suche vergleicht anschließend kleingeschrieben.  
4. Zusätzlich werden aus dem Betreff alle Wörter mit mindestens vier Buchstaben als fachliche Suchbegriffe übernommen. Allgemeine Wörter wie `Termin`, `Meeting`, `mit`, `Frau`, `Herr` und `Bachelorarbeit` werden herausgefiltert; `Hr.` ist wegen seiner Kürze kein Suchbegriff. Der erkannte Name wird aus dieser Begriffsliste entfernt.  
5. Der Klassenordner wird rekursiv nach `*.msg`- und `*.eml`-Dateien durchsucht. Jede Datei wird mit dem lokalen Parser gelesen. Nicht lesbare Dateien werden übersprungen und mit Stacktrace geloggt.  
6. Es werden nur Nachrichten berücksichtigt, deren Datum höchstens 31 Tage vor dem Analysezeitpunkt liegt. Das Datum kommt zuerst aus den Mail-Metadaten, danach aus `parser.get_email_date()` und zuletzt als Fallback aus dem Änderungsdatum der Datei.  
7. Für jede aktuelle Mail werden Betreff und Body zusammen durchsucht. Mindestens ein fachlicher Suchbegriff aus dem Terminbetreff muss dort als Teilzeichenkette vorkommen. Die Suche ist unabhängig von Groß-/Kleinschreibung.  
8. Als mögliche Person werden ausschließlich Absender, direkte Empfänger (`To`) und Kopieempfänger (`Cc`) geprüft; `Bcc` wird nicht berücksichtigt. Aus jedem Kontakt werden Anzeigename und E-Mail-Adresse gelesen.  
9. Der Namenskandidat muss als Teilzeichenkette im Anzeigenamen oder in der E-Mail-Adresse vorkommen. Außerdem muss eine E-Mail-Adresse vorhanden sein. Treffen Name und fachlicher Suchbegriff in derselben Mail zu, wird die Person als Kandidat aufgenommen.  
10. Kandidaten werden nach kleingeschriebener E-Mail-Adresse zusammengeführt. Der Rang steigt um `1 + Anzahl gefundener Suchbegriffe` je passender Mail. Zusätzlich werden bis zu fünf Belegmails mit Datum, Betreff und Dateipfad gespeichert. Die Ausgabe wird nach Rang absteigend und anschließend nach E-Mail-Adresse sortiert.  
11. Passende Personen erscheinen links unter den E-Mail-Listen in der Termindetailansicht. Erst ein Klick auf **„Zum Termin hinzufügen“** ändert den Outlook-Termin.  

### Beispiel: `Schulung Hr. Mustermann`

Bei diesem Betreff werden `mustermann` als Namenskandidat und `schulung` als fachlicher Suchbegriff erzeugt. Eine Person wird nur vorgeschlagen, wenn innerhalb der letzten 31 Tage im Ordner der Klasse `PAV_Divers` mindestens eine Mail gefunden wird, in deren Betreff oder Body `schulung` vorkommt und deren Absender, To- oder Cc-Kontakt `mustermann` im Anzeigenamen oder in der E-Mail-Adresse enthält. Eine Mail mit „Mustermann“ ohne den Begriff „Schulung“ reicht daher nicht aus; ebenso reicht eine Schulungs-Mail ohne Kontaktbezug zu „Mustermann“ nicht aus.

Für jede Analyse werden außerdem Suchstatistiken geloggt: identifizierte Namen, Suchbegriffe, tatsächlich durchsuchte Ordner, Anzahl aller gefundenen Maildateien, Anzahl der Mails mit Namensbezug, Anzahl der Mails mit mindestens einem fachlichen Suchbegriff, Anzahl der Mails mit beiden Kriterien sowie die Anzahl der final ausgewählten Personen.

Die wichtigsten Laufzeitphasen werden in `academic-memory-dashboard.log` protokolliert: Startanforderung, Start der Suche, verwendeter Klassenpfad, fehlender Klassenpfad sowie Abschluss mit der Anzahl gefundener Kandidaten. Die einzelnen geprüften Maildateien werden derzeit nur bei einem Parserfehler geloggt.

Analysierte Termine, angezeigte Vorschläge und erfolgreich hinzugefügte Personen werden lokal in `data/cache/appointment_participant_suggestions.json` gespeichert. Damit wird derselbe Termin nicht bei jedem Öffnen erneut durchsucht. Der Outlook-Export enthält dafür `EntryID` und `StoreID`; bei einem älteren Export fordert die GUI vor einer Änderung einen erneuten Export an. Die lokale Analyse blockiert die übrige Oberfläche nicht und versendet keine Einladung automatisch.

Ein leerer Terminexport wird nicht mehr pauschal als Erfolg gemeldet: Das Outlook-Makro zeigt entweder die Zahl exportierter Termine, eine Warnung bei null Treffern oder eine konkrete Fehlermeldung. Das dauerhafte UTF-8-Log unter `data/logs/appointment-export.log` nennt Store, Kalenderpfade und jedes von Outlook gelieferte Element. Der Export arbeitet ohne `Restrict` und versucht redundant Serienansichten per `GetFirst`/`GetNext` und `For Each` sowie die rohe Sammlung ohne Serienexpansion. Die sortierten Serienwege brechen am Enddatum ab; Duplikate werden unterdrückt.

## Terminbuchung aus einer E-Mail

Die Terminverwaltung umfasst auch die Kalenderlogik der Aktion **„Antwort schreiben“**. Das System kann allgemeine Anfragen, konkrete Vorschläge und Bestätigungen erkennen:

1. Bestehende Termine werden auf Konflikte geprüft.  
2. Bei einer freien Zeit wird über `manage_calendar_appointment` ein Outlook-Termin vorbereitet oder angelegt.  
3. Bei einer allgemeinen Anfrage oder einem Konflikt werden freie Slots aus `data/free_slots.md` verwendet.  
4. Vergangene Termine werden nicht neu gebucht.  

Termine werden in `Europe/Berlin` verarbeitet. Die Standarddauer beträgt 30 Minuten. Für Kolloquien kann ein spezieller Workflow eine längere Dauer vorgeben; siehe [Kolloquium-Termin](actions/action-6-kolloquium-termin.md). Kalenderänderungen bleiben eine überprüfungspflichtige Aktion.

## Typische Probleme

| Problem | Prüfung |
|---|---|
| Keine Termine sichtbar | `data/appointments.md` neu aus Outlook exportieren. |
| Falsche Klasse | Klassenname im Termintitel und `classifier_paths.yaml` prüfen. |
| Kein Teilnehmerordner | E-Mail-Adresse, Namensnormalisierung und Archivpfade prüfen. |
| Summary oder Steckbrief fehlt | Profil-/Summary-Aktualisierung aus der Oberfläche ausführen. |
| Buchung nicht erfolgt | `data/appointments.md`, `data/free_slots.md` und Konfliktmeldung prüfen. |

## Verwandte Seiten

- [E-Mail-Workflow](email-workflow.md)  
- [E-Mail-Suche](email-search.md)  
- [Personen-Steckbriefe](profiles.md)  
- [Outlook-Makros](outlook-macros.md)  
- [MCP-Tools: Kalender](../reference/mcp-tools.md)  
