# Workflows

Diese Übersicht beschreibt MCP University aus Sicht konkreter Arbeitsabläufe. Sie ist der beste Einstieg, wenn Sie nicht wissen möchten, welche Komponente intern zuständig ist, sondern welche Aufgabe Sie im Hochschulalltag erledigen wollen.

## Überblick

| Workflow | Ziel | Zentrale Komponenten |
|---|---|---|
| [E-Mail beantworten](email-reply.md) | eingehende E-Mails klassifizieren, Kontext laden und Antwortentwürfe erzeugen | Parser, Classifier, Person Profiler, Summarizer, Gradio GUI |
| [Meeting vorbereiten](meeting-preparation.md) | relevante Informationen zu Teilnehmenden und Themen bündeln | Outlook, Personenprofile, Retrieval, Zusammenfassungen |
| [Abschlussarbeiten begleiten](thesis-tracking.md) | Abschlussarbeiten, finale Abgaben und Kolloquien strukturiert verwalten | E-Mail-Workflow, Kalender, Ontologie, Dateiablage |
| [Lokale Suche nutzen](local-search.md) | Dokumente, E-Mails und Notizen lokal auffindbar machen | Crawler, Parser, Qdrant, BM25, Metadata Store |
| [MCP-Agent anbinden](mcp-agent.md) | lokale Werkzeuge für KI-Agenten bereitstellen | FastMCP Server, lokale Tools, SQLite, Retrieval |

## Typische Entscheidungshilfe

<div class="grid cards" markdown>

-   :material-email-fast:{ .lg .middle } __Ich möchte E-Mails schneller bearbeiten__  

    Beginnen Sie mit dem E-Mail-Workflow und der E-Mail-Suche.

    [:octicons-arrow-right-24: E-Mail beantworten](email-reply.md)

-   :material-calendar-account:{ .lg .middle } __Ich möchte besser vorbereitet in Termine gehen__  

    Nutzen Sie Personenprofile, lokale Suche und Terminverwaltung.

    [:octicons-arrow-right-24: Meeting vorbereiten](meeting-preparation.md)

-   :material-school:{ .lg .middle } __Ich betreue Abschlussarbeiten__  

    Kombinieren Sie E-Mail-Klassifikation, Dateiablage und Kolloquiumstermine.

    [:octicons-arrow-right-24: Abschlussarbeiten begleiten](thesis-tracking.md)

-   :material-robot:{ .lg .middle } __Ich möchte einen Agenten anbinden__  

    Starten Sie den MCP-Server und machen Sie lokale Werkzeuge verfügbar.

    [:octicons-arrow-right-24: MCP-Agent anbinden](mcp-agent.md)

</div>

## Gesamtzusammenhang

```mermaid
flowchart LR
    Email[E-Mails] --> Parser[Parser]
    Documents[Dokumente] --> Parser
    Parser --> Index[Lokaler Suchindex]
    Parser --> Metadata[SQLite Metadata Store]
    Index --> Workflows[Workflows]
    Metadata --> Workflows
    Outlook[Outlook & Kalender] --> Workflows
    Workflows --> GUI[Gradio GUI]
    Workflows --> MCP[MCP Server]
    MCP --> Agent[KI-Agent]
```

## Weiterführende Seiten

- [Schnellstart](../quickstart.md)  
- [E-Mail-Workflow](../usage/email-workflow.md)  
- [Terminverwaltung](../usage/appointment-management.md)  
- [Indexierung im Detail](../usage/indexing-details.md)  
- [MCP Integration](../usage/mcp.md)  
