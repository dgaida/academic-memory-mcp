# MCP Server

The MCP server makes the MCP University Memory System available to AI agents. A compatible MCP client can use it to access your indexed documents, folder summaries, student context, and selected automation functions locally, without sending the underlying data to an external service.

!!! info "In short"
    The server is the bridge between an agent and the local university memory. It starts as a local process, loads the configuration from `config/`, connects to SQLite, Qdrant, and Ollama, and exposes clearly defined tools.

## What is the MCP server for?

The server is useful whenever an AI agent should not only write text, but deliberately retrieve local university knowledge:

- Answer questions about indexed documents, examination regulations, modules, lecture material, or email archives.  
- Retrieve summaries of complete project, module, or student folders.  
- Determine the context of a person or thesis.  
- Prepare reply drafts based on local context.  
- Find open tasks and TODOs in documents and emails.  
- Compare two versions of a document.  

The MCP server does not replace the graphical interfaces. It is the agent-facing interface to the same local data sources.

## Requirements

Before starting the server, make sure that:

1. The project is installed, for example with `pip install -e .`.  
2. The configuration in `config/` is maintained:  
   - `models.yaml` for Ollama, embeddings, and calendar options.  
   - `classifier_paths.yaml` for email classes and archive paths.  
   - `classifier_memory_paths.yaml` for domain-specific memory folders.  
   - `user.yaml` for the user's name and email addresses.  
3. The relevant data has been indexed:  

```bash
mcp-uni index
mcp-uni memory update
```

4. Ollama is reachable. If the primary server from `models.yaml` does not respond, the system uses the configured fallback.  

## Starting the server

Start the server from the project or working directory where your configuration is available:

```bash
mcp-uni serve-mcp
```

For diagnostics, enable debug logging:

```bash
mcp-uni serve-mcp --debug
```

Logs are written via the central CLI logging configuration, usually to the configured log directory as `mcp-university.log`.

## Connecting MCP clients

The server is launched as a local command-line process. In clients that configure MCP servers using `command` and `args`, use:

```json
{
  "mcpServers": {
    "mcp-university": {
      "command": "mcp-uni",
      "args": ["serve-mcp"]
    }
  }
}
```

If the client does not inherit the PATH environment from your shell, use the full path to the Python or `mcp-uni` installation. With a Conda installation, it can be useful to start the server via `conda run`:

```json
{
  "mcpServers": {
    "mcp-university": {
      "command": "C:/Users/<user>/AppData/Local/anaconda3/Scripts/conda.exe",
      "args": ["run", "-n", "mcp-university", "mcp-uni", "serve-mcp"]
    }
  }
}
```

## Available tools

The production server is defined in `mcp_university/mcp_server/server.py`. It exposes the following tools.

| Tool | Purpose | Typical inputs | Return value |
|---|---|---|---|
| `search_documents` | Hybrid search across indexed documents. | `query`, optional `top_k` | List of relevant hits with content and metadata. |
| `get_folder_summary` | Retrieve the latest stored summary of a folder. | `folder_path` | Summary or a note that no summary exists. |
| `get_student_context` | Look up context for a student. | `student_name` | Name, email, topic, status, folder, and optionally a folder summary. |
| `generate_mail_reply` | Generate a reply draft using local context. | `student_name`, `incoming_mail_text` | Professional reply draft. |
| `get_open_tasks` | Extract open tasks from the search index. | none | List of possible TODOs from documents and emails. |
| `compare_document_versions` | Compare two document versions. | `path1`, `path2` | LLM summary of the differences. |
| `run_qmd_command` | Execute a `qmd` command. | `command`, `args` | Standard output or error message from the command. |

### Example: searching documents

An agent can use `search_documents` to retrieve domain context for a question:

```json
{
  "query": "Which requirements apply to registering a bachelor thesis?",
  "top_k": 5
}
```

Results come from the local search index. Depending on the data set, this may include PDFs, Word documents, Markdown files, emails, source code, or HTML files.

### Example: retrieving student context

```json
{
  "student_name": "Mustermann"
}
```

The tool searches the local SQLite database for matching students and enriches the match with the stored folder summary. This is especially useful for theses, practical projects, and recurring advising cases.

### Example: preparing a reply

```json
{
  "student_name": "Mustermann",
  "incoming_mail_text": "Hello, I wanted to ask whether I can extend my submission by one week."
}
```

The draft uses local context. For the complete email workflow including GUI actions, attachments, and Outlook drafts, use the [Email Workflow](email-workflow.md).

## Data flow

```mermaid
graph TD
    A[MCP client / agent] --> B[mcp-uni serve-mcp]
    B --> C[FastMCP server]
    C --> D[SQLite metadata store]
    C --> E[Qdrant / SearchIndex]
    C --> F[Ollama / Summarizer]
    D --> G[Folders, students, summaries]
    E --> H[Indexed documents]
    F --> I[Reply drafts and comparisons]
```

## Privacy and limitations

- The server runs locally and accesses local configuration, local databases, and local files.  
- LLM output is generated through the configured Ollama model.  
- The agent only sees data returned by the exposed tools.  
- The server does not automatically approve email actions. Critical actions such as archiving, saving attachments, or calendar booking belong in the GUI workflow.  
- Paths passed to tools should come from trusted sources because the server can read local files.  

## Troubleshooting

| Problem | Cause | Solution |
|---|---|---|
| Client cannot find `mcp-uni` | The MCP client's PATH does not include the environment. | Use a full path or `conda run -n mcp-university mcp-uni serve-mcp`. |
| Searches return no results | The index is empty or outdated. | Run `mcp-uni index` and, for memory data, `mcp-uni memory update`. |
| Reply generation fails | Ollama is unreachable or the model is missing. | Check `models.yaml`, start Ollama, and make sure the model is available locally. |
| Folder summary is missing | No summary has been generated for the folder yet. | Re-run indexing and verify that the folder is included in the configuration. |
| Client shows the server as stopped | The server process exited with an error. | Start with `mcp-uni serve-mcp --debug` and inspect `mcp-university.log`. |

## Related pages

- [File search and CLI usage](index.md#search-search)  
- [Email Workflow](email-workflow.md)  
- [Database Processes](database-processes.md)  
- [RAG Process](rag-process.md)  
- [Configuration](../configuration.md)  
