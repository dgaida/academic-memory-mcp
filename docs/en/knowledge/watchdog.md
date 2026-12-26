# Automatic updates with the Watchdog

## Purpose

The Watchdog keeps domain Memory indexes current. It monitors Memory folders from `config/classifier_memory_paths.yaml` and processes supported files after a short debounce period.

```bash
mcp-uni watch --gui
```

The interface is available at `http://127.0.0.1:8088` by default.

## Processing a file change

```mermaid
flowchart LR
    A[File change] --> B[Parser]
    B --> C[768/128 token chunks]
    C --> D[BGE-M3]
    D --> E[Qdrant]
    C --> F[BM25]
    E --> G[Watchdog GUI]
    F --> G
    A --> H[OKF for PDF]
```

For changes, the Watchdog replaces all old chunks belonging to the source file. File or directory deletions remove the affected chunks. At startup it synchronizes every configured Memory folder, catching changes made while it was offline.

## What does the GUI display?

The GUI displays only successful persistent indexing results:

- source file and target index;  
- `indexed` or `deleted` status;  
- path below `data/memory/<index-name>`;  
- embedding model;  
- chunk size and overlap;  
- Qdrant and BM25 persistence status;  
- count and contents of actually stored chunks;  
- processing time.  

Displayed chunks are not separate previews. They are the same texts searched as Qdrant payloads and through BM25's `corpus.json`.

## OKF updates

For PDF changes, the Watchdog also rebuilds the adjacent OKF bundle. OKF and the Memory index are separate sources: the Memory index preserves original passages, whereas OKF extracts structured terms, rules, and tables.
