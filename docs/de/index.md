# MCP University Memory System

![Interrogate Coverage](../assets/interrogate.svg)
![Build Status](https://img.shields.io/badge/build-passing-brightgreen)
![Python Version](https://img.shields.io/badge/python-3.10%2B-blue)

Das **MCP University Memory System** ist ein lokales, agentisches Wissens- und Gedächtnissystem für Hochschullehre, Forschung und studentische Betreuung. Es verbindet lokale Dokumente, E-Mails, Termine, Studierendendaten und KI-gestützte Werkzeuge zu einer datenschutzfreundlichen Arbeitsumgebung.

Im Mittelpunkt steht ein **lokaler kognitiver Layer**: Dokumente und E-Mails werden lokal geparst, indiziert, klassifiziert und über den Model Context Protocol Server für KI-Agenten nutzbar gemacht. Standardmäßig bleiben Daten auf dem eigenen Rechner und werden mit lokalen Modellen über Ollama verarbeitet.

## Einstieg nach Ziel

<div class="grid cards" markdown>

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

## Datenschutz

MCP University ist auf lokale Verarbeitung ausgelegt. Besonders sensible Hochschuldaten wie E-Mails, Abschlussarbeiten, Anhänge, Studierendeninformationen und Kalenderdaten bleiben in der Standardkonfiguration lokal. Details finden Sie unter [Datenschutz & Offline-First](privacy.md).
