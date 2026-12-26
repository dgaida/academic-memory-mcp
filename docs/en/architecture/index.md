# Architecture

This page describes the technical architecture behind the [system overview](../concepts/system-overview.md). The central architecture is no longer one global document index; it is the interaction of class-specific Memory indexes, OKF, web sources, and the email reply workflow.

## The three processing paths

```mermaid
flowchart TB
    subgraph Knowledge["Knowledge for email replies"]
        M[Memory folders] --> P[Parser]
        P --> C[768-token chunks<br/>128-token overlap]
        C --> V[BGE-M3]
        V --> Q[Qdrant<br/>data/memory/index]
        C --> B[BM25<br/>corpus.json]
        M --> O[OKF pipeline for PDFs]
    end

    subgraph Reply["Email reply"]
        E[Incoming email] --> K[Classification]
        K --> R[Search questions]
        R --> Q
        R --> O
        R --> W[Web cache]
        Q --> X[Reply context]
        O --> X
        W --> X
        X --> L[Reply model]
    end

    subgraph Optional["Optional general search"]
        D[General files] --> S[Global document index<br/>data/indexes/qdrant]
        S --> MCP[MCP / CLI]
    end
```

The three paths are intentionally separate:

- **Memory index:** full-text chunks from domain originals for class-specific retrieval.  
- **OKF:** structured artifacts such as terms, rules, entities, and tables. OKF does not replace the Memory index.  
- **Global document index:** optional cross-class CLI/MCP search. Automated email retrieval does not use it.  

## Components of the primary workflow

### Ingestion and updates

1. `MemoryIndexPathLoader` reads `config/classifier_memory_paths.yaml` and resolves classes sharing an index name.  
2. `ParserFactory` reads new or changed files from the relevant `Memory` folder.  
3. `MemoryIndexer` splits full text into 768/128 token chunks and creates BGE-M3 embeddings.  
4. `SearchIndex.replace_source_documents()` atomically replaces a source file's chunks in Qdrant and BM25.  
5. On deletion, `remove_missing_source_documents()` removes orphaned chunks.  
6. The Watchdog then displays exactly the persisted chunks in its GUI.  

The Watchdog can also run recursive folder summaries and, for PDF changes, a complete OKF rebuild. These tasks are separate from the Memory index.

### Email retrieval and reply

1. `EmailClassifier` assigns the email to a topic class.  
2. `EmailController` resolves the associated Memory index.  
3. Up to three questions run hybrid searches through Qdrant and BM25.  
4. The best unique chunks are combined with OKF, web, and conversation context.  
5. The reply model produces a draft that can be reviewed in NiceGUI.  

See [Reply process](../email-replies/process.md) and [Retrieval and RAG](../email-replies/retrieval.md) for details.

## Metadata and optional functions

- **SQLite metadata store:** change tracking, file hashes, summaries, person data, and ontology data. It is not a replacement for the Memory index.  
- **FastMCP:** exposes selected tools, including optional global document search.  
- **Global document index:** LLM summaries of general files at `data/indexes/qdrant/`; see [Optional global document search](../search/global-document-search.md).  

## Memory-file lifecycle

```mermaid
sequenceDiagram
    participant FS as Memory file
    participant WD as Watchdog
    participant PI as Parser/MemoryIndexer
    participant IX as Qdrant + BM25
    participant GUI as Watchdog GUI

    FS->>WD: Create / change / delete
    WD->>PI: Synchronize file
    PI->>IX: Replace or remove old source
    IX-->>GUI: Persisted chunk report
    GUI-->>WD: Display status and metadata
```
