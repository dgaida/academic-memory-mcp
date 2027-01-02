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

1. Die Suche bleibt auf den Ordner der bereits ermittelten E-Mail-Klasse beschränkt.  
2. Berücksichtigt werden nur E-Mails der letzten 31 Tage.  
3. Ein Name allein reicht nicht: Mindestens ein fachlicher Titelbegriff wie „Bachelorarbeit“ oder „Schulung“ muss auch in einer Mail dieser Person vorkommen.  
4. Passende Personen erscheinen links unter den E-Mail-Listen in der Termindetailansicht.  
5. Erst ein Klick auf **„Zum Termin hinzufügen“** ändert den Outlook-Termin.  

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
