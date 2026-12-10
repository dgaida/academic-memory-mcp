# Workflow: Connect an MCP Agent

This workflow describes how MCP University exposes local tools via the FastMCP server so compatible AI clients can access local search, metadata, and actions.

## Goal

An AI agent should not need unrestricted direct access to all files. Instead, it should work through clearly defined local tools. The MCP server provides this tool interface.

## Input data

- local search indexes.  
- SQLite metadata.  
- configured folders and models.  
- local parser, search, and summarization functions.  
- optional Outlook-related tools for appointments and emails.  

## Process

```mermaid
sequenceDiagram
    participant Client as MCP-compatible client
    participant Server as MCP University server
    participant Search as Retrieval
    participant DB as SQLite Metadata Store
    participant LLM as Ollama

    Client->>Server: call tool
    Server->>Search: search relevant results
    Server->>DB: load metadata
    Server->>LLM: optionally summarize locally
    Server->>Client: return structured result
```

## Typical start

```bash
mcp-uni serve-mcp
```

Afterwards, a compatible client can be configured to use the local server as a tool provider.

## Security principle

The MCP server should only expose tools that you intentionally want to use locally. Tools with side effects, such as calendar actions or saving attachments, should be clearly documented and visible in the client.

## Typical tool categories

| Tool category | Purpose | Side effect |
|---|---|---|
| Search | find local documents and emails | none |
| Summarization | condense local content | usually none |
| Database access | load metadata, aliases, and persons | read-only or write depending on tool |
| Calendar | prepare or create appointments | Outlook/calendar change |
| Email actions | save attachments or support archiving | file changes |

## Further reading

- [MCP integration](../usage/mcp.md)  
- [MCP tools reference](../reference/mcp-tools.md)  
- [CLI reference](../reference/cli.md)  
- [Privacy & Offline-First](../privacy.md)  
