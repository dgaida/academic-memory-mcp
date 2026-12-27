# Usage and File Search

This page describes the basic use of the MCP University Memory System from the command line. It focuses on indexing local data, searching files and document contents, and keeping the index up to date.

!!! info "When this page is relevant"
    Use this page when you want to search files, documents, scripts, emails, or folder summaries in the local knowledge base. For fast email-only search, use the separate [Email Search](email-search.md).

## Overview

The system is offline-first: files are parsed locally, summarized, registered in SQLite, and written to a local search index. Search combines semantic matches with classic keyword signals and metadata.

```mermaid
graph LR
    A[Configured folders] --> B[mcp-uni index]
    B --> C[Parser]
    C --> D[Summaries]
    C --> E[SearchIndex / Qdrant]
    D --> F[SQLite metadata store]
    E --> G[mcp-uni search]
    F --> G
```

## Requirements

1. The project is installed:  

```bash
pip install -e .
```

2. The data sources are configured. Depending on the workflow, the most relevant files are:  

- `config/classifier_paths.yaml`: email archive paths per class.  
- `config/classifier_memory_paths.yaml`: domain-specific memory folders per class.  
- `config/models.yaml`: Ollama, embedding, and calendar configuration.  
- `config/user.yaml`: the user's name and email addresses.  

3. Ollama and the embedding models are available locally or can be downloaded on first use.  

## Indexing (`index`)

This command scans the configured folders, records metadata, parses supported files, creates summaries, and updates the search index.

```bash
mcp-uni index
```

With debug logging:

```bash
mcp-uni index --debug
```

Supported file types are defined in the configuration and typically include `.pdf`, `.docx`, `.md`, `.txt`, `.eml`, `.msg`, `.py`, `.ipynb`, `.json`, and `.html`.

### What is stored?

| Artifact | Purpose |
|---|---|
| SQLite metadata database | Paths, hashes, folders, student information, and summaries. |
| Search index | Vector and text search over document chunks. |
| File and folder summaries | Compact orientation over the content of a folder or document. |
| Cache files | Intermediate results from parsing and search. |

## Search (`search`) {#search-search}

File search queries the entire indexed document collection. It works for natural-language questions as well as keywords.

```bash
mcp-uni search "Which deadlines apply to registering a bachelor thesis?"
```

More examples:

```bash
mcp-uni search "Lecture 5 content"
mcp-uni search "disadvantage compensation exam registration"
mcp-uni search "TODO colloquium Mustermann"
```

### What is searched?

Search can return hits from different sources:

- domain-specific memory documents from `classifier_memory_paths.yaml`,  
- archived emails and attachments,  
- Markdown and text notes,  
- PDFs and Office documents,  
- scripts, JSON, and HTML files,  
- automatically generated summaries.  

### Writing good search queries

| Goal | Example |
|---|---|
| Find a rule or deadline | `deadline bachelor thesis registration examination regulations` |
| Find context for a person | `Mustermann exposé colloquium appointment` |
| Find domain information | `Random Forest overfitting lecture` |
| Find open tasks | `TODO submission review` |
| Find a document | `Expose Max Mustermann PDF` |

Short, precise search queries usually work better than very long prompts. If you have a concrete question, you can still ask it naturally; the semantic index can also capture meaning similarity.

## Updating memory indices

Domain knowledge bases per email class have their own update command:

```bash
mcp-uni memory update
```

Optionally with another configuration file:

```bash
mcp-uni memory update --config config/classifier_memory_paths.yaml
```

This command processes the memory folders defined in `class_paths` and stores the indices under `data/memory/`.

## Watch mode (`watch`)

The Watchdog updates recursive summaries for general classifier folders and synchronizes domain files from configured Memory folders with their persistent Memory index. [See the detailed distinction and process.](../knowledge/watchdog.md)

```bash
mcp-uni watch
```

Optionally, `mcp-uni watch --gui` provides a NiceGUI live view at `http://127.0.0.1:8088`, including the queue, current task, and persistently stored Memory chunks processed by the current Watchdog run.

On Windows, the watchdog can be installed as a startup task:

```bash
mcp-uni watch-install-startup
```

By default, the startup entry opens the Watchdog GUI in the browser. To start it only in the background, install it with `mcp-uni watch-install-startup --no-gui` instead. Running the installation command again updates an existing startup entry.

Use the watchdog when the data set changes frequently and search should stay current without manual re-indexing.

## Typical workflow

1. Put new documents or emails into the configured folders.  
2. Update the index:  

```bash
mcp-uni index
mcp-uni memory update
```

3. Run a search:  

```bash
mcp-uni search "information to find"
```

4. For agent usage, start the [MCP Server](mcp.md):  

```bash
mcp-uni serve-mcp
```

## Difference to other search functions

| Function | Best suited for | Page |
|---|---|---|
| `mcp-uni search` | Documents, files, domain content, local knowledge base | this page |
| Email Quick Search | Names, email addresses, subjects, individual `.msg`/`.eml` files | [Email Search](email-search.md) |
| RAG in the Email Workflow | Automatic context search during reply generation | [Email Workflow](email-workflow.md) |
| MCP `search_documents` | Agent-based search from an MCP client | [MCP Server](mcp.md) |

## Troubleshooting

| Problem | Solution |
|---|---|
| No results | Run `mcp-uni index` first and verify that the folders are included in the configuration. |
| Outdated results | Rebuild the index or use `mcp-uni watch`. |
| PDF content is missing | Check whether the PDF contains text; scanned PDFs require OCR support. |
| Embedding model loads slowly | Load the model once locally and make sure sufficient memory is available. |
| No Ollama response | Check `models.yaml` and start Ollama. |

## Related workflows

- [Email Workflow](email-workflow.md)  
- [Appointment Management](appointment-management.md)  
- [Email Search](email-search.md)  
- [Person Profiles](profiles.md)  
- [MCP Server](mcp.md)  
- [Indexing in Detail](indexing-details.md)  
