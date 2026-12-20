# Privacy & Offline-First

MCP University is designed for work environments that process emails, theses, examination information, and personal student data. Privacy is therefore not an add-on feature, but a central architectural decision.

## Core principle

The system processes documents, emails, metadata, search indexes, and LLM responses locally by default. The standard architecture uses local files, local databases, local search indexes, and local LLMs via Ollama.

## Which data is processed?

Typical data sources are:

- local documents such as PDF, DOCX, Markdown, and text files.  
- Outlook emails as MSG or EML files.  
- attachments from student correspondence.  
- metadata about students, modules, theses, and appointments.  
- local calendar and appointment data if Outlook workflows are used.  
- derived information such as summaries, classifications, aliases, and person profiles.  

## Where is data stored?

Depending on the configuration, data is stored in the following locations:

| Data type | Typical storage location | Purpose |
|---|---|---|
| Documents and emails | local folders defined by `config/folders.yaml` and class paths | original data and archive structure |
| Metadata | local SQLite database | file status, entities, alias and ontology information |
| Search index | local Qdrant and BM25 data | semantic and keyword-based search |
| Person profiles | local profile folder | meeting and supervision preparation |
| Configuration | `config/*.yaml`, `.env`, `secrets.env` | paths, models, user and system options |

## Which components run locally?

- parsers for documents and emails.  
- crawler and file monitoring.  
- email classification.  
- SQLite Metadata Store.  
- Qdrant/BM25-based search.  
- local LLM calls via Ollama.  
- Gradio interfaces for review and search.  
- MCP server for local agent integration.  

## Cloud LLMs and anonymization

The standard usage is offline-first. If a cloud-based LLM or a `--use-cloud` mode is used intentionally, personal data must be anonymized before it is sent externally. The project rules require local anonymization before content is passed to external models and local de-anonymization before local tools are executed.

OKF generation is an explicit exception: by default it uses KI Connect with `openai-gpt-5.6-sol` and sends complete Memory document contents to the cloud. For confidential or personal Memory content, change `okf.provider` in `config/models.yaml` to `ollama`. See [Knowledge sources for email replies](usage/knowledge-sources.md) for details.

!!! warning "Use cloud models deliberately"
    Use cloud-based models only after checking which content is transmitted, which legal requirements apply, and whether local anonymization is sufficient for the concrete case.

## Handling student data

The following are particularly relevant in university contexts:

- email addresses and names of students.  
- information about theses and examinations.  
- supervision and appointment histories.  
- documents with confidential content.  
- attachments, drafts, and personal feedback.  

This data should only be stored in locally controlled folders, should not accidentally be placed in cloud synchronization folders, and should not be sent to external services without review.

## Practical recommendations

1. Place working folders outside uncontrolled cloud sync directories.  
2. Check `config/folders.yaml` before indexing large or sensitive folders.  
3. Keep `.env` and `secrets.env` out of Git.  
4. Use local Ollama models as the default.  
5. Always review generated email drafts before sending.  
6. Document local installation and storage locations for later audits.  

## Limits

MCP University supports privacy-friendly processing but does not replace an organizational privacy review. Operators remain responsible, especially when using cloud services, sharing generated results, storing sensitive documents, or integrating the system into existing university processes.

## Further reading

- [Configuration](configuration.md)  
- [Email workflow](usage/email-workflow.md)  
- [MCP integration](usage/mcp.md)  
- [Troubleshooting](troubleshooting.md)  
