# Terminverwaltung (Appointment GUI)

Der Appointment Manager dient zur Vorbereitung von Terminen mit Studierenden. Er verknüpft die Termine aus Ihrem Kalender mit den im System vorhandenen Informationen über den jeweiligen Studierenden.

## Starten der GUI

Führen Sie für die klassische Appointment-GUI das folgende Skript aus:

```bash
python scripts/appointment_gui.py
```

Die erweiterte NiceGUI-Oberfläche für E-Mail-Klassen, Suche und Wochen-Termine starten Sie mit:

```bash
python scripts/email_class_gui_nicegui.py
```

Der Tab **„Wochen-Termine & Steckbrief“** in der NiceGUI-Oberfläche nutzt dieselbe fachliche Zuordnungslogik, ergänzt sie aber um Teilnehmerwechsel, Klassenordner-Navigation und eine größere Summary-Ansicht.

## Funktionen

*   **Wochenübersicht:** Zeigt alle Termine der aktuellen Woche an, die aus `data/appointments.md` eingelesen werden.  
*   **Studenten-Kontext:** Bei Auswahl eines Termins sucht das System automatisch nach dem passenden Studenten-Ordner.  
    *   **Wie findet er den Ordner?**  
        Das System extrahiert zunächst den Teilnehmernamen (bzw. Nachnamen) und die E-Mail-Adresse aus den Teilnehmerinformationen des Termins. Anschließend wird anhand der E-Mail-Klasse und des Nachnamens der entsprechende Pfad gesucht:  
        1. **Namensextraktion:** Der Nachname wird über reguläre Ausdrücke und Textmuster aus dem Teilnehmer-String gefiltered (z. B. "Mustermann" aus `max.mustermann@th-koeln.de` oder "Mustermann" aus `Mustermann Max <... >`).  
        2. **Klassenpfad-Mapping:** Jede E-Mail-Klasse (z. B. *Bachelor Thesis*, *Projekt*) hat in der Konfiguration `classifier_paths.yaml` einen definierten Basispfad. Das System bestimmt die Klasse des Termins (siehe unten) und schaut zuerst im entsprechenden Basispfad nach einem Ordner, der den Nachnamen des Studenten enthält.  
        3. **Fallback-Suche:** Wird im spezifischen Klassenpfad kein Ordner gefunden (z. B. weil die Klasse des Termins nicht übereinstimmt oder der Ordner an einer anderen Stelle liegt), durchsucht das System alle anderen konfigurierten Basispfade nach einem passenden Ordner für diesen Nachnamen.  
    *   **Woher kennt das Tool das Thema des Termins bzw. bestimmt die E-Mail-Klasse?**  
        Die Bestimmung erfolgt über den Betreff (Titel) des Kalendertermins und über die in `classifier_paths.yaml` konfigurierten Klassenpfade.

        **Bisherige Logik:**  
        1. Das System liest die konfigurierten E-Mail-Klassen und deren Pfade aus der Datei `classifier_paths.yaml` ein.  
        2. Es gleicht den Betreff des Termins mit den Klassennamen ab (Groß-/Kleinschreibung wird ignoriert). Wenn der Name einer Klasse (z. B. `BachelorThesis`, `PraxisProjekt` oder `PAV_Prüfungsanmeldung`) im Betreff vorkommt, wird dem Termin diese E-Mail-Klasse direkt zugewiesen.  
        3. Wird keine direkte Übereinstimmung gefunden, lädt die GUI — sofern ein trainiertes Modell vorhanden ist — den bestehenden `EmailClassifier` und ruft `predict_text()` mit dem Termintitel auf. Die vorhergesagte Klasse wird nur verwendet, wenn sie in `classifier_paths.yaml` existiert. In der klassischen Appointment-GUI wird zusätzlich geprüft, ob im vorhergesagten Klassenordner E-Mails zum Termin-Teilnehmer gefunden werden; andernfalls fällt sie auf `"Other"` zurück.  

        **Aktuelle NiceGUI-Logik:**  
        1. **Direkter Klassenname-Match:** Wie bisher hat ein expliziter Klassenname im Termintitel Vorrang. Das ist schnell, deterministisch und benötigt kein Modell.  
        2. **Trainierter E-Mail-Klassifikator:** Wenn kein direkter Match existiert, wird der lokal verfügbare `EmailClassifier` verwendet. Die vorhergesagte Klasse muss in `classifier_paths.yaml` vorhanden sein. Wenn zu dieser Klasse ein Teilnehmerordner gefunden wird, prüft die NiceGUI zusätzlich, ob darin `.msg`- oder `.eml`-Dateien mit passender E-Mail-Adresse oder passendem Nachnamen des Teilnehmers liegen. Dadurch wird verhindert, dass ein Termintitel zwar formal ähnlich klingt, aber auf einen falschen Klassenordner zeigt.  
        3. **Lokaler Ollama-Fallback:** Wenn weder direkter Match noch trainierter Klassifikator eine verwertbare Klasse liefern, fragt die NiceGUI das lokal konfigurierte Ollama-Modell. Das Modell erhält ausschließlich den Termintitel und die Liste der erlaubten Klassen aus `classifier_paths.yaml` und muss exakt einen dieser Klassennamen zurückgeben. Nur wenn die Antwort zu einer konfigurierten Klasse passt, wird sie übernommen.  
        4. **Fallback:** Wenn auch der Ollama-Fallback keine gültige Klasse liefert, wird `"Other"` verwendet.  
*   **Zusammenfassungen:** Zeigt die KI-generierte Konversationszusammenfassung (`.emails_summary.md`) des gefundenen studentischen Hauptordners an.  
    *   **Erstellt die GUI die Zusammenfassung, falls es noch keine gibt?**  
        Ja! Wenn für den gefundenen Studentenordner noch keine Zusammenfassung existiert oder diese veraltet ist (d. h. wenn das Dateidatum von `.emails_summary.md` älter ist als die neueste E-Mail-Datei `.msg` / `.eml` im Ordner), generiert bzw. aktualisiert die GUI die Zusammenfassung automatisch im Hintergrund. Dazu liest sie die gesamte E-Mail-Historie des Studenten ein und lässt über das lokale LLM eine aktuelle, strukturierte Zusammenfassung generieren, die als `.emails_summary.md` im Studentenordner gespeichert wird.  
    *   **NiceGUI-Erweiterung:** Im Tab **„Wochen-Termine & Steckbrief“** ist die Summary-Box deutlich höher als zuvor. Oberhalb der Zusammenfassung wird der Pfad des zusammengefassten Ordners als Link angezeigt. Zusätzlich gibt es den Button **„Zusammengefassten Ordner öffnen“**, der den betreffenden Ordner direkt im Windows Explorer öffnet.  
*   **Steckbriefe:** Zeigt den aktuellen Steckbrief des Studierenden (Interessen, bisherige Themen, bevorzugte Anrede etc.) an.  
    *   **Wird dieser durch die GUI auch erstellt, wenn es noch keinen gibt?**  
        Ja! Wenn beim Auswählen des Termins die E-Mail-Adresse des Teilnehmers bekannt ist, ruft das System den `PersonProfiler` auf. Dieser prüft, ob bereits ein Steckbrief unter `D:\Steckbriefe\<email>.md` (oder alternativ im lokalen Ordner `Steckbriefe/`) existiert. Gibt es noch keinen Steckbrief, sucht der Profiler nach allen E-Mails dieser Person (bis zu 100 der neuesten E-Mails aus allen Archiv-Pfaden), bezieht Informationen aus dem Wissensgraphen (z. B. Rollen, Zugehörigkeiten) ein, bestimmt die bevorzugte Anrede ("Du" oder "Sie") durch LLM-Analyse der letzten Direkt-E-Mails und erstellt vollautomatisch einen neuen, detaillierten Steckbrief in Markdown. Sollte bereits ein Steckbrief existieren, wird dieser bei neuen E-Mails ebenfalls automatisch aktualisiert.  
    *   **Mehrere Teilnehmer:** Wenn ein Kalendertermin mehrere eingeladene Personen enthält, zeigt die NiceGUI über dem Steckbrief ein Dropdown **„Teilnehmer / Gesprächspartner“**. Beim Wechsel des Eintrags lädt die Oberfläche Steckbrief, gefundenen Personenordner, E-Mail-Listen und `.emails_summary.md` für genau diese Person neu.  
*   **Terminbezogene E-Mail-Listen:** Im Bereich **„Zugehöriger Studentenordner & E-Mails“** zeigt die NiceGUI nicht mehr eine gemischte Dateiliste, sondern zwei umschaltbare Tabellen für **Posteingang** und **Gesendet**. Beide Tabellen enthalten jeweils die 10 neuesten E-Mails des ausgewählten Gesprächspartners in der aus dem Termin bestimmten E-Mail-Klasse, absteigend nach Datum sortiert. Die hierfür verwendete Klasse ist dieselbe Klasse, die über direkten Klassenmatch, trainierten Klassifikator oder lokalen Ollama-Fallback bestimmt wurde.  
*   **Klassenordner-Kontext:** Die NiceGUI zeigt zur erkannten E-Mail-Klasse den Klassenordner aus `classifier_paths.yaml` an. Über **„Klassenordner öffnen“** kann dieser Ordner direkt im Windows Explorer geöffnet werden. Ein aufklappbarer Bereich **„Oberste Ordnerstruktur der E-Mail-Klasse anzeigen“** listet die direkten Unterordner des Klassenordners. Jeder Ordner ist anklickbar. Wenn für einen Unterordner eine Summary-Datei (`_summary.md`, `.summary.md`, `.<ordner>_summary.md` im Ordner oder im Elternordner) existiert, wird daraus der Abschnitt **„Zusammenfassung“** ohne Überschrift angezeigt; falls dieser fehlt, wird ersatzweise **„Gesamtübersicht“** verwendet.  
*   **Datei-Explorer:** Ermöglicht den direkten Zugriff auf alle Dateien im Ordner des Studierenden (z. B. Exposés, Entwürfe).  

## Intelligente Terminbuchung & Konfliktprüfung

Wenn das System eine E-Mail beantwortet (Aktion 1: "Antwort schreiben"), prüft es automatisch im Hintergrund auf allgemeine Terminanfragen, konkrete Terminvorschläge oder Terminbestätigungen (Zusagen) seitens des Absenders.

### Funktionsweise

1. **Erkennung:** Das LLM analysiert die eingehende Mail auf allgemeine Terminanfragen, konkrete Vorschläge (z. B. "Passt es am Dienstag um 14:00?") oder Zusagen (z. B. "Ich nehme den Termin am Montag um 15:30 Uhr").  
2. **Intelligenter Kalenderabgleich:**  
    - Das System liest die bestehenden Termine aus der Datei `data/appointments.md`.  
    - Es prüft intelligent, ob zu dem vorgeschlagenen oder bestätigten Zeitpunkt bereits ein Termin oder ein Blocker existiert:  
        - **Frei:** Wenn kein Termin oder nur ein Blocker speziell für diesen Termin/Studenten eingetragen ist, ist das System frei. Der Termin wird über das Tool `manage_calendar_appointment` direkt im Kalender gebucht und die Person wird eingeladen. Das System antwortet mit dem Signalwort `APPOINTMENT_BOOKED`.  
        - **Belegt (Konflikt):** Wenn ein ganz anderer Termin oder ein generischer Blocker (z. B. eine andere Besprechung, privat, etc.) im Weg steht, erkennt das System dies als Konflikt.  
3. **Alternativenvorschlag bei Konflikten / allgemeine Terminanfragen:**  
    - Falls ein Konflikt erkannt wird oder eine allgemeine Terminanfrage ohne konkreten Termin vorliegt, liest das System automatisch die freien Terminslots aus `data/free_slots.md` (über das Tool `get_appointment_slots`) ein.  
    - Es schlägt diese freien Termine als Alternativen in der Antwort-E-Mail vor und bittet den Absender um eine Auswahl.  

## Datenquelle

Die Termine werden üblicherweise über das Outlook-VBA-Makro `AppointmentExport.bas` exportiert. Das System liest diese exportierten Daten ein und reichert sie mit dem Wissen aus der lokalen Wissensbasis an.
