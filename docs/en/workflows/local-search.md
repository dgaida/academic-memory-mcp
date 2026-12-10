# Workflow: Use Local Search

This workflow describes how documents, emails, and notes are indexed locally and then made available through hybrid search.

## Goal

Local search should make academic information findable without sending documents to external services. MCP University combines semantic search with classic keyword search.

## Input data

- PDF, DOCX, Markdown, and text files.  
- MSG and EML files.  
- local folder structures from `config/folders.yaml`.  
- metadata about files, persons, and topics.  

## Process

```mermaid
flowchart LR
    Folder[Configured folders] --> Hash[Change detection by hash]
    Hash --> Changed{File new or changed?}
    Changed -- No --> Skip[skip]
    Changed -- Yes --> Parser[Parser]
    Parser --> Chunks[Text chunks]
    Chunks --> Embeddings[Local embeddings]
    Embeddings --> Qdrant[Qdrant]
    Chunks --> BM25[BM25]
    Parser --> Metadata[SQLite Metadata Store]
    Qdrant --> Search[Hybrid search]
    BM25 --> Search
```

## Typical commands

```bash
mcp-uni index
mcp-uni search "exam regulations Bachelor thesis registration"
```

## Result

You receive search results from local documents and emails. Depending on the implementation, results include title, path, excerpt, relevance information, and metadata.

## Good search queries

- Use domain-specific keywords.  
- Combine person, topic, and document type.  
- For ambiguous terms, search semantically instead of only exact wording.  

Examples:

```bash
mcp-uni search "student wants to register Bachelor thesis about explainable AI"
mcp-uni search "colloquium appointment final submission Master thesis"
mcp-uni search "exam regulations internship project submission deadline"
```

## Common problems

| Symptom | Cause | Solution |
|---|---|---|
| No results | folders not configured or index not built | check `config/folders.yaml` and run `mcp-uni index` |
| Outdated results | files changed after the last indexing run | run indexing again |
| PDF without text | scanned or damaged document | check parser/OCR notes in troubleshooting |

## Further reading

- [Indexing details](../usage/indexing-details.md)  
- [RAG process](../usage/rag-process.md)  
- [Configuration](../configuration.md)  
- [Troubleshooting](../troubleshooting.md)  
