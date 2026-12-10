# Workflows

This overview describes MCP University from the perspective of concrete work processes. It is the best entry point if you care less about which internal component is responsible and more about which academic task you want to complete.

## Overview

| Workflow | Goal | Central components |
|---|---|---|
| [Reply to email](email-reply.md) | classify incoming emails, load context, and generate draft replies | parser, classifier, person profiler, summarizer, Gradio GUI |
| [Prepare a meeting](meeting-preparation.md) | collect relevant information about participants and topics | Outlook, person profiles, retrieval, summaries |
| [Track theses](thesis-tracking.md) | manage theses, final submissions, and colloquia in a structured way | email workflow, calendar, ontology, file archive |
| [Use local search](local-search.md) | make documents, emails, and notes searchable locally | crawler, parser, Qdrant, BM25, Metadata Store |
| [Connect an MCP agent](mcp-agent.md) | expose local tools to AI agents | FastMCP server, local tools, SQLite, retrieval |

## Which workflow should I use?

<div class="grid cards" markdown>

-   :material-email-fast:{ .lg .middle } __I want to process email faster__  

    Start with the email workflow and email search.

    [:octicons-arrow-right-24: Reply to email](email-reply.md)

-   :material-calendar-account:{ .lg .middle } __I want to be better prepared for meetings__  

    Use person profiles, local search, and appointment management.

    [:octicons-arrow-right-24: Prepare a meeting](meeting-preparation.md)

-   :material-school:{ .lg .middle } __I supervise theses__  

    Combine email classification, file archiving, and colloquium appointments.

    [:octicons-arrow-right-24: Track theses](thesis-tracking.md)

-   :material-robot:{ .lg .middle } __I want to connect an agent__  

    Start the MCP server and expose local tools.

    [:octicons-arrow-right-24: Connect an MCP agent](mcp-agent.md)

</div>

## Overall context

```mermaid
flowchart LR
    Email[Emails] --> Parser[Parser]
    Documents[Documents] --> Parser
    Parser --> Index[Local search index]
    Parser --> Metadata[SQLite Metadata Store]
    Index --> Workflows[Workflows]
    Metadata --> Workflows
    Outlook[Outlook & calendar] --> Workflows
    Workflows --> GUI[Gradio GUI]
    Workflows --> MCP[MCP Server]
    MCP --> Agent[AI agent]
```

## Further reading

- [Quickstart](../quickstart.md)  
- [Email workflow](../usage/email-workflow.md)  
- [Appointment management](../usage/appointment-management.md)  
- [Indexing details](../usage/indexing-details.md)  
- [MCP integration](../usage/mcp.md)  
