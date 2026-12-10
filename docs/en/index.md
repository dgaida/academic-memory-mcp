# MCP University Memory System

![Interrogate Coverage](../assets/interrogate.svg)
![Build Status](https://img.shields.io/badge/build-passing-brightgreen)
![Python Version](https://img.shields.io/badge/python-3.10%2B-blue)

The **MCP University Memory System** is a local, agentic knowledge and memory system specifically designed for the requirements of universities, research, and student management.

It leverages local Large Language Models (LLMs) and modern retrieval technologies to build a privacy-compliant and powerful knowledge base.

<div class="grid cards" markdown>

-   :material-email-fast:{ .lg .middle } __Automated Email Drafting__  

    Use AI to create tailored reply drafts based on the conversation history.

    [:octicons-arrow-right-24: Email Workflow](usage/email-workflow.md)

-   :material-calendar-check:{ .lg .middle } __Appointment Preparation__  

    Prepare efficiently for appointments by seeing all relevant information at a glance.

    [:octicons-arrow-right-24: Appointment Management](usage/appointment-management.md)

-   :material-magnify:{ .lg .middle } __Email Search__  

    Search thousands of archived emails quickly with the dedicated search GUI.

    [:octicons-arrow-right-24: Email Search](usage/email-search.md)

-   :material-account-details:{ .lg .middle } __Knowledge Base & People__  

    Manage person profiles and use the knowledge graph for deeper insight.

    [:octicons-arrow-right-24: Person Profiles](usage/profiles.md)

-   :material-file-search:{ .lg .middle } __File Search__  

    Find relevant documents and local files through the indexed knowledge base.

    [:octicons-arrow-right-24: File Search](usage/index.md#search-search)

-   :material-server-network:{ .lg .middle } __MCP Server__  

    Expose the system as a local MCP server for AI agents and compatible clients.

    [:octicons-arrow-right-24: MCP Server](usage/mcp.md)

</div>

## Key Features

*   **Local Processing:** All data stays on your system. Uses Ollama for LLMs.  
*   **Intelligent Crawling:** Automatic indexing of local folders and documents.  
*   **Structured Summaries:** Generation of file and folder summaries within a university context.  
*   **Hybrid Search:** Combination of semantic search (vectors) and classic keyword search (BM25).  
*   **MCP Integration:** Seamless connection to AI agents via the Model Context Protocol.  
*   **Student Context:** Specialized tools for managing student data, thesis topics, and communication.  

## Quickstart

Install the system in editable mode:

```bash
pip install -e .
```

Index your first documents:

```bash
mcp-uni index
```

Start the MCP server:

```bash
mcp-uni serve-mcp
```

## Architecture at a Glance

```mermaid
graph TD
    A[File System] --> B[Crawler]
    B --> C[Parser]
    C --> D[Summarizer / Ollama]
    C --> E[Search Index / Search Index]
    D --> F[Metadata Store / SQLite]
    E --> F
    F --> G[MCP Server]
    G --> H[AI Agents / Clients]
```
