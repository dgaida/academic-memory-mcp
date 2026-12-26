# Understand the system in ten minutes

## Purpose

MCP University uses your domain documents to answer incoming emails. It first assigns an email to a topic class, searches only the knowledge collections configured for that class, and supplies the best passages to the reply model.

The technical implementation is described in the [architecture overview](../architecture/index.md). It is a deeper reference; the home page stays focused on goals and concrete entry points.

```mermaid
flowchart LR
    A[Email] --> B[Topic class]
    B --> C[Search questions]
    C --> D[Memory index]
    C --> E[OKF]
    C --> F[Web source]
    D --> G[Reply context]
    E --> G
    F --> G
    G --> H[Reply draft]
```

## The central data collection: the Memory index

Original domain documents reside in configured `Memory` folders. The system

1. reads each document with its matching parser,  
2. splits the text into [768-token chunks with a 128-token overlap](../knowledge/chunking-embeddings.md) by default,  
3. creates one vector per chunk with `BAAI/bge-m3`,  
4. stores vector and text in the [class-specific Memory index](../knowledge/memory-index.md), and  
5. retains the same text for BM25 keyword search.  

`config/classifier_memory_paths.yaml` maps email classes to Memory folders. Multiple classes may share an index.

## What happens for an email?

After classification, `EmailController` generates up to three domain questions. It sends every question to all configured sources. Across all Memory results, at most three unique chunks are selected. They are not treated as a finished answer; they become traceable context for the reply model.

See [Reply process](../email-replies/process.md) for the complete flow and [Retrieval and RAG](../email-replies/retrieval.md) for search details.

## Which sources belong to the reply workflow?

| Source | Content | Purpose |
|---|---|---|
| [Memory index](../knowledge/memory-index.md) | chunks of original documents | semantic and lexical evidence |
| [OKF](../packages/okf/index.md) | extracted terms, rules, entities, and tables | structured domain context |
| [Web source](../usage/knowledge-sources.md#web-sources) | cached official pages and PDFs | current external information |
| Email and person context | history, profile, form of address, workflow data | individual conversation context |

The global document index at `data/indexes/qdrant/` is **not** part of this flow. It is an [optional CLI/MCP search feature](../search/global-document-search.md).

## How does knowledge stay current?

`mcp-uni watch` monitors configured Memory folders. New or changed files are parsed again and replace all previous chunks. Deletions remove the related chunks from Qdrant and BM25. The Watchdog GUI displays exactly the persisted chunks. See [Automatic updates](../knowledge/watchdog.md).

## Next steps

1. [Understand the Memory index](../knowledge/memory-index.md)  
2. [Configure Memory folders](../configuration.md)  
3. [Start the Watchdog](../knowledge/watchdog.md)  
4. [Follow the email reply process](../email-replies/process.md)  
