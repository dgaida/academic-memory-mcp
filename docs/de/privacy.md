# Datenschutz & Offline-First

MCP University ist für Arbeitsumgebungen konzipiert, in denen E-Mails, Abschlussarbeiten, Prüfungsinformationen und personenbezogene Daten von Studierenden verarbeitet werden. Datenschutz ist deshalb kein Zusatzmerkmal, sondern eine zentrale Architekturentscheidung.

## Grundprinzip

Das System verarbeitet Dokumente, E-Mails, Metadaten, Suchindizes und LLM-Antworten grundsätzlich lokal. Die Standardarchitektur nutzt lokale Dateien, lokale Datenbanken, lokale Suchindizes und lokale LLMs über Ollama.

## Welche Daten werden verarbeitet?

Typische Datenquellen sind:

- lokale Dokumente wie PDF, DOCX, Markdown und Textdateien.  
- Outlook-E-Mails als MSG- oder EML-Dateien.  
- Anhänge aus studentischer Korrespondenz.  
- Metadaten zu Studierenden, Modulen, Abschlussarbeiten und Terminen.  
- lokale Kalender- und Terminverwaltungsdaten, sofern Outlook-Workflows genutzt werden.  
- abgeleitete Informationen wie Zusammenfassungen, Klassifikationen, Aliase und Personenprofile.  

## Wo werden Daten gespeichert?

Je nach Konfiguration werden Daten an folgenden Orten gespeichert:

| Datentyp | Typischer Speicherort | Zweck |
|---|---|---|
| Dokumente und E-Mails | durch `config/folders.yaml` und Klassenpfade definierte lokale Ordner | Originaldaten und Archivstruktur |
| Metadaten | lokale SQLite-Datenbank | Dateistatus, Entitäten, Alias- und Ontologieinformationen |
| Suchindex | lokale Qdrant- und BM25-Daten | semantische und stichwortbasierte Suche |
| Personenprofile | lokaler Steckbrief-Ordner | Meeting- und Betreuungsvorbereitung |
| Konfiguration | `config/*.yaml`, `.env`, `secrets.env` | Pfade, Modelle, Benutzer- und Systemoptionen |

## Welche Komponenten laufen lokal?

- Parser für Dokumente und E-Mails.  
- Crawler und Dateiüberwachung.  
- E-Mail-Klassifikation.  
- SQLite Metadata Store.  
- Qdrant/BM25-basierte Suche.  
- Lokale LLM-Aufrufe über Ollama.  
- Gradio-Oberflächen für Review und Suche.  
- MCP-Server für lokale Agenten-Integration.  

## Cloud-LLMs und Anonymisierung

Die Standardnutzung ist offline-first. Wenn bewusst ein cloudbasiertes LLM oder ein `--use-cloud`-Modus verwendet wird, müssen personenbezogene Daten vor der Übergabe anonymisiert werden. Die Projektregeln sehen dafür eine lokale Anonymisierung vor, bevor Inhalte an externe Modelle gehen, und eine lokale De-Anonymisierung vor der Ausführung lokaler Werkzeuge.

Eine bewusste Ausnahme ist die OKF-Erzeugung: Sie verwendet standardmäßig KI Connect mit `openai-gpt-5.6-sol` und überträgt dafür vollständige Memory-Dokumentinhalte in die Cloud. Für vertrauliche oder personenbezogene Memory-Inhalte muss `okf.provider` in `config/models.yaml` auf `ollama` umgestellt werden. Details stehen unter [Wissensquellen für E-Mail-Antworten](usage/knowledge-sources.md).

!!! warning "Cloud-Nutzung bewusst entscheiden"
    Verwenden Sie cloudbasierte Modelle nur, wenn Sie geprüft haben, welche Inhalte übertragen werden, welche rechtlichen Rahmenbedingungen gelten und ob die lokale Anonymisierung für den konkreten Fall ausreichend ist.

## Umgang mit Studierendendaten

Für Hochschulkontexte besonders relevant sind:

- E-Mail-Adressen und Namen von Studierenden.  
- Angaben zu Abschlussarbeiten und Prüfungsleistungen.  
- Betreuungs- und Terminverläufe.  
- Dokumente mit vertraulichen Inhalten.  
- Anhänge, Entwürfe und personenbezogene Rückmeldungen.  

Diese Daten sollten nur in lokal kontrollierten Ordnern liegen, nicht versehentlich in Cloud-Synchronisationsordnern abgelegt werden und nicht ohne Prüfung an externe Dienste übertragen werden.

## Praktische Empfehlungen

1. Legen Sie Arbeitsordner bewusst außerhalb unkontrollierter Cloud-Sync-Verzeichnisse an.  
2. Prüfen Sie `config/folders.yaml`, bevor Sie große oder sensible Ordner indexieren.  
3. Halten Sie `.env` und `secrets.env` aus Git heraus.  
4. Verwenden Sie lokale Ollama-Modelle als Standard.  
5. Prüfen Sie erzeugte Antwortentwürfe immer vor dem Versand.  
6. Dokumentieren Sie lokale Installations- und Speicherorte für spätere Audits.  

## Grenzen

MCP University unterstützt datenschutzfreundliche Verarbeitung, ersetzt aber keine organisatorische Datenschutzprüfung. Verantwortlich bleiben die Betreiberinnen und Betreiber des Systems, insbesondere bei Cloud-Nutzung, Weitergabe von Ergebnissen, Speicherung sensibler Dokumente oder Integration in bestehende Hochschulprozesse.

## Weiterführende Seiten

- [Konfiguration](configuration.md)  
- [E-Mail-Workflow](usage/email-workflow.md)  
- [MCP Integration](usage/mcp.md)  
- [Fehlerbehebung](troubleshooting.md)  
