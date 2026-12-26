# Data and storage locations

## Primary email reply workflow

| Store | Content | Location |
|---|---|---|
| Memory index | original-text chunks, vectors, and BM25 corpus | `data/memory/<index-name>/` |
| OKF bundle | terms, definitions, entities, and tables | adjacent `okf/` folder next to `Memory` |
| Web cache | crawled pages and PDFs | `data/cache/web_sources/` |
| Process traces | questions, hits, and LLM process status | `data/process_traces/` |

## Supporting data

SQLite stores metadata, file hashes, summaries, student information, and ontology relations. It supports crawling, profiles, and administration but is not the class-specific Memory index.

## Optional global search

`data/indexes/qdrant/` belongs to [optional global document search](../search/global-document-search.md). Automated email retrieval does not use it.
