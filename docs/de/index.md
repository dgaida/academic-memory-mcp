# MCP University Memory System

![Interrogate Coverage](../assets/interrogate.svg)
![Build Status](https://img.shields.io/badge/build-passing-brightgreen)
![Python Version](https://img.shields.io/badge/python-3.10%2B-blue)

Das **MCP University Memory System** ist ein lokales, agentisches Wissens- und Gedächtnissystem für Hochschullehre, Forschung und studentische Betreuung. Es verbindet lokale Dokumente, E-Mails, Termine, Studierendendaten und KI-gestützte Werkzeuge zu einer datenschutzfreundlichen Arbeitsumgebung.

Im Mittelpunkt steht ein **lokaler kognitiver Layer**: Dokumente und E-Mails werden lokal geparst, indiziert, klassifiziert und über den Model Context Protocol Server für KI-Agenten nutzbar gemacht. Standardmäßig bleiben Daten auf dem eigenen Rechner und werden mit lokalen Modellen über Ollama verarbeitet.

## Einstieg nach Ziel

<div class="grid cards" markdown>

-   :material-rocket-launch:{ .lg .middle } __Schnell starten__  

    Installieren, konfigurieren, ersten Index bauen und erste Suche ausführen.

    [:octicons-arrow-right-24: Schnellstart](quickstart.md)

-   :material-email-fast:{ .lg .middle } __E-Mails bearbeiten__  

    E-Mails klassifizieren, archivieren, Anhänge speichern und Antwortentwürfe prüfen.

    [:octicons-arrow-right-24: E-Mail-Workflow](workflows/email-reply.md)

-   :material-magnify:{ .lg .middle } __Lokale Suche nutzen__  

    Dokumente, E-Mails und Notizen über hybride Suche wiederfinden.

    [:octicons-arrow-right-24: Lokale Suche](workflows/local-search.md)

-   :material-calendar-account:{ .lg .middle } __Termine vorbereiten__  

    Personenprofile, E-Mail-Historien und lokale Dokumente für Besprechungen bündeln.

    [:octicons-arrow-right-24: Meeting vorbereiten](workflows/meeting-preparation.md)

-   :material-school:{ .lg .middle } __Abschlussarbeiten begleiten__  

    Finale Abgaben, Anhänge, Kolloquien und Studierendenordner konsistent verwalten.

    [:octicons-arrow-right-24: Abschlussarbeiten begleiten](workflows/thesis-tracking.md)

-   :material-robot:{ .lg .middle } __MCP-Agent anbinden__  

    Stellen Sie lokale Werkzeuge für kompatible KI-Agenten bereit.

    [:octicons-arrow-right-24: MCP-Agent](workflows/mcp-agent.md)

</div>

## Hauptmerkmale

- **Offline-First:** Lokale Verarbeitung von Dokumenten, E-Mails, Metadaten, Suchindizes und LLM-Aufrufen.  
- **Hybride Suche:** Kombination aus semantischer Suche mit lokalen Embeddings und klassischer BM25-Stichwortsuche.  
- **E-Mail-Automation:** Klassifikation, Sortierung, Archivierung, Anhangsverarbeitung und Antwortentwürfe.  
- **Personen- und Kontextgedächtnis:** Steckbriefe, Ontologie, Aliasauflösung und Studierendenkontext.  
- **Outlook-Integration:** Makros, MSG-Export, Kalender- und Terminworkflows für Windows-Arbeitsplätze.  
- **MCP-Integration:** FastMCP-Server als lokale Werkzeugschicht für KI-Agenten.  

## Architektur auf einen Blick

```mermaid
graph TD
    A[Lokale Dateien und E-Mails] --> B[Crawler]
    B --> C[Parser: PDF, DOCX, MSG, EML]
    C --> D[Summarizer / Ollama]
    C --> E[Hybride Suche: Qdrant + BM25]
    D --> F[Metadata Store / SQLite]
    E --> F
    F --> G[FastMCP Server]
    G --> H[KI-Agenten / Clients]
    F --> I[Gradio GUIs]
```

## Typische Workflows

| Workflow | Beschreibung | Einstieg |
|---|---|---|
| E-Mail beantworten | Klassifikation, Kontextsuche und Antwortentwurf | [Workflow öffnen](workflows/email-reply.md) |
| Meeting vorbereiten | Informationen zu Teilnehmenden und Themen bündeln | [Workflow öffnen](workflows/meeting-preparation.md) |
| Abschlussarbeiten begleiten | Abgaben, Anhänge und Kolloquien strukturieren | [Workflow öffnen](workflows/thesis-tracking.md) |
| Lokale Suche nutzen | Dokumente und E-Mails indexieren und durchsuchen | [Workflow öffnen](workflows/local-search.md) |
| MCP-Agent anbinden | lokale Werkzeuge für KI-Clients bereitstellen | [Workflow öffnen](workflows/mcp-agent.md) |

## Schnellstart

```bash
pip install -e .
mcp-uni index
mcp-uni search "Themenvorschlag Bachelorarbeit Machine Learning"
mcp-uni serve-mcp
```

Für den vollständigen Einstieg siehe [Schnellstart](quickstart.md).

## Datenschutz

MCP University ist auf lokale Verarbeitung ausgelegt. Besonders sensible Hochschuldaten wie E-Mails, Abschlussarbeiten, Anhänge, Studierendeninformationen und Kalenderdaten bleiben in der Standardkonfiguration lokal. Details finden Sie unter [Datenschutz & Offline-First](privacy.md).
