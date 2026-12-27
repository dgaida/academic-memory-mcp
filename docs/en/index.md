# MCP University Memory System

![Interrogate Coverage](../assets/interrogate.svg)
![Build Status](https://img.shields.io/badge/build-passing-brightgreen)
![Python Version](https://img.shields.io/badge/python-3.10%2B-blue)

The **MCP University Memory System** is a local, agentic knowledge and memory system for university teaching, research, and student supervision. It connects local documents, emails, appointments, student data, and AI-assisted tools into a privacy-friendly working environment.

At its core is a **local cognitive layer**: documents and emails are parsed, indexed, classified, and exposed to AI agents through the Model Context Protocol server. By default, data remains on the local machine and is processed with local models via Ollama.

## Entry points by goal

<div class="grid cards" markdown>

-   :material-email-fast:{ .lg .middle } __Process emails__  

    Classify emails, archive them, save attachments, and review draft replies.

    [:octicons-arrow-right-24: Email workflow](email-replies/index.md)

-   :material-magnify:{ .lg .middle } __Use local search__  

    Find documents, emails, and notes through hybrid search.

    [:octicons-arrow-right-24: Local search](search/index.md)

 -   :material-calendar-account:{ .lg .middle } __Prepare and manage appointments__  

    Combine person profiles, email histories, and local documents for meetings.

    [:octicons-arrow-right-24: Appointment management](usage/appointment-management.md)

-   :material-school:{ .lg .middle } __Track theses__  

    Manage final submissions, attachments, colloquia, and student folders consistently.

    [:octicons-arrow-right-24: Thesis tracking](usage/thesis-tracking.md)

-   :material-robot:{ .lg .middle } __Connect an MCP agent__  

    Expose local tools to compatible AI agents.

    [:octicons-arrow-right-24: MCP integration](usage/mcp.md)

</div>

## Key features

- **Offline-first:** Local processing of documents, emails, metadata, search indexes, and LLM calls.  
- **Hybrid search:** Combination of semantic search with local embeddings and classic BM25 keyword search.  
- **Email automation:** Classification, sorting, archiving, attachment handling, and draft replies.  
- **People and context memory:** Dossiers, ontology, alias resolution, and student context.  
- **Outlook integration:** Macros, MSG export, calendar, and appointment workflows for Windows workstations.  
- **MCP integration:** FastMCP server as a local tool layer for AI agents.  

## Privacy

MCP University is designed for local processing. In the standard configuration, sensitive university data such as emails, theses, attachments, student information, and calendar data remain local. See [Privacy & Offline-First](privacy.md) for details.
