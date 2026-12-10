# Workflow: Abschlussarbeiten begleiten

Dieser Workflow beschreibt, wie MCP University studentische Abschlussarbeiten, finale Abgaben und Kolloquiumstermine im lokalen Arbeitskontext unterstützt.

## Ziel

Abschlussarbeiten sollen nicht nur als einzelne Dateien verwaltet werden. Das System verbindet E-Mails, Abgaben, Anhänge, Termine, Personenprofile und lokale Ordnerstrukturen zu einem nachvollziehbaren Betreuungsverlauf.

## Eingangsdaten

- E-Mails zu Bachelor- und Masterarbeiten.  
- finale PDF-Abgaben und Anhänge.  
- lokale Studierenden- und Semesterordner.  
- Ontologieeinträge zu Personen, Arbeiten und Prüfungsrollen.  
- Outlook-Termine für Kolloquien.  

## Ablauf

```mermaid
flowchart TD
    Mail[E-Mail zur Abschlussarbeit] --> Classifier[E-Mail-Klassifikation]
    Classifier --> Archive[Archivierung im passenden Studierendenordner]
    Archive --> Metadata[Metadaten und Ontologie aktualisieren]
    Metadata --> Submission{Finale Abgabe?}
    Submission -- Nein --> Profile[Steckbrief aktualisieren]
    Submission -- Ja --> Calendar[Kolloquiumstermin vorbereiten]
    Calendar --> Protocol[Protokoll-/Formularworkflow]
```

## Typische Aktionen

- E-Mail als Bachelorarbeit oder Masterarbeit klassifizieren.  
- Anhänge speichern.  
- finale Abgabe erkennen.  
- Aufgabe oder Kalendereintrag anlegen.  
- Kolloquium vorbereiten.  
- externe Formular- oder Protokollwerkzeuge nutzen.  

## Relevante Befehle

```bash
python scripts/process_sorted_emails.py
mcp-uni search "Kolloquium Bachelorarbeit"
```

## Ergebnis

Der Workflow unterstützt:

- konsistente Ablage von E-Mails und Anhängen.  
- bessere Übersicht über laufende Abschlussarbeiten.  
- Vorbereitung von Kolloquiumsterminen.  
- nachvollziehbare Verknüpfung von Person, Arbeit, Abgabe und Termin.  

## Qualitätskontrolle

Prüfen Sie besonders:

- ob die Arbeit der richtigen Person zugeordnet wurde.  
- ob Anhänge vollständig gespeichert wurden.  
- ob die E-Mail-Klasse korrekt ist.  
- ob Termine in der richtigen Zeitzone und mit der richtigen Dauer angelegt werden.  
- ob externe Formulare korrekt vorausgefüllt wurden.  

## Weiterführende Seiten

- [Aktion 3 - Aufgabe Anhang lesen](../usage/actions/action-5-aufgabe-kalender.md)  
- [Aktion 4 - Kolloquium-Termin](../usage/actions/action-6-kolloquium-termin.md)  
- [Ontologie & Aliase](../usage/ontology-learning.md)  
- [Terminverwaltung](../usage/appointment-management.md)  
