# MCP University Memory System

![Interrogate Coverage](../assets/interrogate.svg)
![Build Status](https://img.shields.io/badge/build-passing-brightgreen)
![Python Version](https://img.shields.io/badge/python-3.10%2B-blue)

The **MCP University Memory System** is a local, agentic knowledge and memory system for university teaching, research, and student supervision. It connects local documents, emails, appointments, student data, and AI-assisted tools into a privacy-friendly working environment.

At its core is a **local cognitive layer**: documents and emails are parsed, indexed, classified, and exposed to AI agents through the Model Context Protocol server. By default, data remains on the local machine and is processed with local models via Ollama.

## Entry points by goal

<div class="grid cards" markdown>

-   :material-rocket-launch:{ .lg .middle } __Start quickly__  

    Install, configure, build the first index, and run the first search.

    [:octicons-arrow-right-24: Quickstart](quickstart.md)

-   :material-email-fast:{ .lg .middle } __Process emails__  

    Classify emails, archive them, save attachments, and review draft replies.

    [:octicons-arrow-right-24: Email workflow](workflows/email-reply.md)

-   :material-magnify:{ .lg .middle } __Use local search__  

    Find documents, emails, and notes through hybrid search.

    [:octicons-arrow-right-24: Local search](workflows/local-search.md)

-   :material-calendar-account:{ .lg .middle } __Prepare meetings__  

    Combine person profiles, email histories, and local documents for meetings.

    [:octicons-arrow-right-24: Prepare a meeting](workflows/meeting-preparation.md)

-   :material-school:{ .lg .middle } __Track theses__  

    Manage final submissions, attachments, colloquia, and student folders consistently.

    [:octicons-arrow-right-24: Track theses](workflows/thesis-tracking.md)

-   :material-robot:{ .lg .middle } __Connect an MCP agent__  

    Expose local tools to compatible AI agents.

    [:octicons-arrow-right-24: MCP agent](workflows/mcp-agent.md)

</div>

## Key features

- **Offline-first:** Local processing of documents, emails, metadata, search indexes, and LLM calls.  
- **Hybrid search:** Combination of semantic search with local embeddings and classic BM25 keyword search.  
- **Email automation:** Classification, sorting, archiving, attachment handling, and draft replies.  
- **People and context memory:** Dossiers, ontology, alias resolution, and student context.  
- **Outlook integration:** Macros, MSG export, calendar, and appointment workflows for Windows workstations.  
- **MCP integration:** FastMCP server as a local tool layer for AI agents.  

## Architecture at a glance

```mermaid
graph TD
    A[Local files and emails] --> B[Crawler]
    B --> C[Parser: PDF, DOCX, MSG, EML]
    C --> D[Summarizer / Ollama]
    C --> E[Hybrid search: Qdrant + BM25]
    D --> F[Metadata Store / SQLite]
    E --> F
    F --> G[FastMCP Server]
    G --> H[AI agents / clients]
    F --> I[Gradio GUIs]
```

## Typical workflows

| Workflow | Description | Entry point |
|---|---|---|
| Reply to email | classification, context search, and draft reply | [Open workflow](workflows/email-reply.md) |
| Prepare a meeting | collect information about participants and topics | [Open workflow](workflows/meeting-preparation.md) |
| Track theses | structure submissions, attachments, and colloquia | [Open workflow](workflows/thesis-tracking.md) |
| Use local search | index and search documents and emails | [Open workflow](workflows/local-search.md) |
| Connect an MCP agent | expose local tools to AI clients | [Open workflow](workflows/mcp-agent.md) |

## Quickstart

```bash
pip install -e .
mcp-uni index
mcp-uni search "Bachelor thesis topic machine learning"
mcp-uni serve-mcp
```

For the full introduction, see [Quickstart](quickstart.md).

## Privacy

MCP University is designed for local processing. In the standard configuration, sensitive university data such as emails, theses, attachments, student information, and calendar data remain local. See [Privacy & Offline-First](privacy.md) for details.
