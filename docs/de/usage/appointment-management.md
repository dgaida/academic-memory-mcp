# Terminvorbereitung und Terminverwaltung

Die Terminverwaltung verbindet Outlook-Kalenderdaten mit den im MCP University Memory System gespeicherten E-Mail-Verläufen, Studierendenordnern, Personen-Steckbriefen und Wissensgraph-Informationen. Ziel ist, vor einer Besprechung schnell zu sehen, wer teilnimmt, worum es geht und welche bisherigen Absprachen relevant sind.

## Wofür ist diese Funktion gedacht?

- Vorbereitung auf Besprechungen mit Studierenden, Abschlussarbeitsteams oder Hochschulkontakten.  
- Schneller Zugriff auf den passenden Studierenden- oder Personenordner.  
- Anzeige der letzten E-Mails zu einem Termin, getrennt nach Inbox und SentItems.  
- Automatische oder manuelle Aktualisierung von `.emails_summary.md`.  
- Anzeige oder Erstellung von Personen-Steckbriefen.  
- Unterstützung bei Terminanfragen im E-Mail-Workflow.  

## Datenquellen

| Quelle | Inhalt | Verwendung |
|---|---|---|
| `data/appointments.md` | Exportierte Outlook-Termine. | Wochenübersicht und Terminauswahl. |
| `data/free_slots.md` | Freie Zeitfenster aus Outlook. | Vorschläge bei Terminanfragen oder Konflikten. |
| `config/classifier_paths.yaml` | E-Mail-Klassen und Archivpfade. | Zuordnung von Terminen zu Themen und Ordnern. |
| Studierendenordner | E-Mails, Anhänge, Summaries. | Kontextanzeige und Gesprächsvorbereitung. |
| `D:\Steckbriefe\` oder konfigurierter Profilpfad | Personen-Steckbriefe. | Anrede, Interessen, bisherige Themen. |

Die Kalenderdaten werden üblicherweise mit den Outlook-VBA-Makros exportiert. Details dazu finden Sie unter [Outlook Makros](outlook-macros.md).

## Oberflächen starten

### Klassische Appointment-GUI

```bash
python scripts/appointment_gui.py
```

Die klassische GUI konzentriert sich auf Wochenübersicht, Studierendenkontext und direkten Dateizugriff.

### Erweiterte NiceGUI-Oberfläche

```bash
python scripts/email_class_gui_nicegui.py
```

Der Tab **„Wochen-Termine & Steckbrief“** erweitert die klassische Sicht um Teilnehmerwechsel, E-Mail-Klassen, Klassenordner-Navigation, größere Summary-Anzeige und direkte Steckbrief-Aktionen.

## Ablauf in der NiceGUI-Oberfläche

```mermaid
graph TD
    A[Termin auswählen] --> B[Teilnehmer extrahieren]
    B --> C[E-Mail-Klasse bestimmen]
    C --> D[Passenden Personen- oder Studierendenordner suchen]
    D --> E[Summary und letzte E-Mails laden]
    E --> F[Steckbrief anzeigen oder aktualisieren]
    F --> G[Ordner, Mail oder Klasse öffnen]
```

## Zuordnung eines Termins zur E-Mail-Klasse

Die NiceGUI-Oberfläche nutzt eine mehrstufige Logik:

1. **Direkter Klassenname im Termin:** Wenn der Termintitel eine konfigurierte Klasse enthält, wird diese Klasse direkt verwendet.  
2. **Trainierter E-Mail-Klassifikator:** Falls kein direkter Treffer existiert, klassifiziert der lokale `EmailClassifier` den Termintitel.  
3. **Validierung über Teilnehmerordner:** Die Oberfläche prüft, ob in der vorhergesagten Klasse E-Mails oder Ordner zum Teilnehmer existieren.  
4. **Ollama-Fallback:** Wenn keine belastbare Klasse gefunden wird, wählt das lokale Ollama-Modell aus den erlaubten Klassen.  
5. **Fallback `Other`:** Wenn keine Methode erfolgreich ist, wird `Other` verwendet.  

Diese Reihenfolge verhindert, dass ein semantisch ähnlicher, aber falscher Termintitel auf den falschen Klassenordner zeigt.

## Teilnehmer und Ordner finden

Für jede eingeladene Person werden Name und E-Mail-Adresse aus den Termindaten extrahiert. Der Nachname wird über dieselbe robuste Logik behandelt, die auch im E-Mail-Workflow verwendet wird:

- Greedy Matching zwischen Anzeigename und E-Mail-Lokalteil,  
- Fallback auf punktgetrennte E-Mail-Bestandteile,  
- Normalisierung von Umlauten und Sonderzeichen,  
- Priorisierung eindeutiger Ordner in der erkannten Klasse.  

Wenn in der erkannten Klasse kein passender Ordner existiert, durchsucht die Oberfläche die anderen konfigurierten Klassenpfade. Ein dort gefundener Studierendenordner korrigiert zugleich die angezeigte E-Mail-Klasse und den Klassenordner. Auch die Listen für Posteingang und SentItems verwenden anschließend diese korrigierte Klasse, damit alle Bereiche der Terminansicht denselben Archivkontext zeigen.

## Angezeigte Informationen

Nach Auswahl eines Termins zeigt die Oberfläche typischerweise:

- erkannte E-Mail-Klasse und den zugehörigen Klassenordner,  
- passenden Personen- oder Studierendenordner,  
- `.emails_summary.md` des Ordners,  
- letzte E-Mails in Inbox und SentItems,  
- vorhandenen oder neu generierten Steckbrief,  
- direkte Buttons zum Öffnen von Ordnern und E-Mails.  

Bei mehreren eingeladenen Personen kann über ein Dropdown zwischen den Gesprächspartnern gewechselt werden. Summary, Steckbrief und E-Mail-Listen werden dann für die ausgewählte Person neu geladen.

## Summary-Aktualisierung

Wenn keine `.emails_summary.md` existiert oder sie älter als die neuesten E-Mails ist, kann die Oberfläche die Zusammenfassung aktualisieren. Dabei wird der E-Mail-Verlauf des gefundenen Ordners gelesen und durch das lokale LLM zu einer strukturierten Zusammenfassung verdichtet.

Diese Summary dient als schnelle Gesprächsvorbereitung und wird auch im [E-Mail Workflow](email-workflow.md) als Kontext genutzt.

## Intelligente Terminbuchung im E-Mail-Workflow

Die Terminverwaltung ist auch in Aktion **„Antwort schreiben“** des E-Mail-Workflows integriert:

1. Das LLM erkennt allgemeine Terminanfragen, konkrete Terminvorschläge oder Zusagen.  
2. Das System prüft `data/appointments.md` auf Konflikte.  
3. Wenn der Termin frei ist, wird über `manage_calendar_appointment` ein Kalendertermin erzeugt.  
4. Wenn ein Konflikt besteht oder nur allgemein nach Terminen gefragt wird, liest das System freie Slots aus `data/free_slots.md`.  
5. Die Antwort enthält passende Terminvorschläge oder eine Bestätigung.  

Alle Termine werden in der Zeitzone `Europe/Berlin` verarbeitet. Die Standarddauer beträgt 30 Minuten, sofern der konkrete Workflow nichts anderes vorgibt.

## Typische Anwendung

1. Outlook-Termine und freie Slots exportieren.  
2. NiceGUI starten:  

```bash
python scripts/email_class_gui_nicegui.py
```

3. Den Tab **„Wochen-Termine & Steckbrief“** öffnen.  
4. Termin auswählen.  
5. Falls mehrere Personen beteiligt sind, Gesprächspartner auswählen.  
6. Summary, letzte E-Mails und Steckbrief prüfen.  
7. Bei Bedarf Ordner oder E-Mail direkt öffnen.  

## Fehlerbehebung

| Problem | Ursache | Lösung |
|---|---|---|
| Keine Termine sichtbar | `data/appointments.md` fehlt oder ist veraltet. | Outlook-Export erneut ausführen. |
| Falsche Klasse erkannt | Termintitel ist mehrdeutig. | Klasse im Titel explizit nennen oder `classifier_paths.yaml` prüfen. |
| Kein Studierendenordner gefunden | Name/E-Mail stimmt nicht mit Ordnerstruktur überein. | Archivpfade und Namensnormalisierung prüfen. |
| Summary fehlt | Noch nicht erzeugt oder veraltet. | Summary über die Oberfläche aktualisieren. |
| Steckbrief fehlt | Für die E-Mail-Adresse wurde noch kein Profil erzeugt. | Steckbrief über die Oberfläche oder `mcp-uni profiles update --email ...` generieren. |

## Weiterführende Seiten

- [E-Mail Workflow](email-workflow.md)  
- [E-Mail Suche](email-search.md)  
- [Personen-Steckbriefe](profiles.md)  
- [Outlook Makros](outlook-macros.md)  
- [Konfiguration](../configuration.md)  
