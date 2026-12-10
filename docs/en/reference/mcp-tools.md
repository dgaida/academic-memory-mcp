# MCP Tools Reference

This page documents the FastMCP tools registered in `mcp_university/mcp_server/server.py` and `mcp_university/mcp_server/tool_server.py`. It helps assess which tools are read-only and which have local side effects.

## Start the server

```bash
mcp-uni serve-mcp
```

Depending on the entry point, different tool sets may be active. The following tables describe the tools defined in the repository.

## Base server `server.py`

| Tool | Inputs | Purpose | Side effect |
|---|---|---|---|
| `search_documents` | `query`, optional `top_k` | hybrid search in indexed university documents | none |
| `get_folder_summary` | `folder_path` | load the latest stored summary of a folder | none |
| `get_student_context` | `student_name` | load context about a student from database and folder summary | none |
| `generate_mail_reply` | `student_name`, `incoming_mail_text` | generate a draft reply using the local summarizer | usually none |
| `get_open_tasks` | none | find open tasks through a search query | none |
| `compare_document_versions` | `path1`, `path2` | parse and summarize differences between two document versions | none |
| `run_qmd_command` | `command`, `args` | run a local `qmd` command | depends on the command |

## Tool server `tool_server.py`

| Tool | Inputs | Purpose | Side effect |
|---|---|---|---|
| `read_file` | `path` | read a file through the parser | none |
| `search_documents` | `query` | search relevant document sections | none |
| `get_student_info` | `student_name` | load structured student information | none |
| `get_appointment_slots` | none | read free appointment slots from the configuration file and filter out past slots | none |
| `manage_calendar_appointment` | `start_time`, `end_time`, `subject`, `student_email`, optional `original_mail_date`, `body`, `is_colloquium` | create or prepare an Outlook appointment | writes to Outlook calendar |
| `save_email_attachments` | `email_path` | save attachments of an email in the parent folder | writes files |
| `create_colloquium_config` | `email_path`, `pdf_filename` | create or update `config.json` for colloquium-protocol-creator | writes file |
| `update_colloquium_config` | `student_email`, `date`, `time` | update date and time in a colloquium configuration | writes file |

## Tools requiring special care

### `manage_calendar_appointment`

This tool accesses Outlook via `pywin32` and creates calendar appointments. Note:

- Times should be passed in `YYYY-MM-DD HH:MM` format.  
- The project rules use the `Europe/Berlin` timezone.  
- Colloquium appointments may be extended to at least 60 minutes.  
- Check subject, recipient, and time range before execution.  

### `save_email_attachments`

This tool extracts attachments from an email file and stores them locally. Check:

- whether `email_path` points to the correct MSG/EML file.  
- whether the target folder is correct.  
- whether files are still locked by Outlook or Windows.  

### `run_qmd_command`

This tool runs local `qmd` commands. The concrete side effect depends on the command. Use it only with known and expected arguments.

## Recommendations for agent clients

- Clearly display tools with side effects in the client.  
- Ask for confirmation before calendar and file changes.  
- Use search and read tools before write tools.  
- Log relevant actions locally.  

## Further reading

- [MCP integration](../usage/mcp.md)  
- [Workflow: Connect an MCP agent](../workflows/mcp-agent.md)  
- [CLI reference](cli.md)  
- [Privacy & Offline-First](../privacy.md)  
