# Retrieval and RAG for email replies

## What does RAG mean here?

Retrieval Augmented Generation means that the reply model does not receive only the email. The system first finds relevant evidence in sources configured for the topic class and augments the prompt with it.

## Memory retrieval in detail

1. The classifier returns, for example, `PAV_Prüfungsanmeldung`.  
2. `classifier_memory_paths.yaml` maps that class to `D:/TH_Koeln/PAV/Memory`.  
3. Shared source paths resolve to the index name `PAV`.  
4. The controller opens only `data/memory/PAV/`.  
5. Up to three generated questions each run a hybrid search with `top_k=3`.  
6. Qdrant supplies semantically similar chunks; BM25 adds lexical matches.  
7. Across all questions, the three highest-scoring unique chunk texts are selected.  
8. These texts enter the reply context as relevant database information.  

## What is not searched?

The optional global index at `data/indexes/qdrant/` is not opened in this flow. It therefore cannot blur class boundaries or introduce unrelated general documents into the email prompt.

## Traceability

The process trace contains the class, index name, index path, questions, hit counts, scores, source files, previews, and final selected chunks. This allows an overly general or incorrect draft to be traced back to retrieval.

See [Memory index contents](../knowledge/memory-index.md) and [Knowledge sources](../usage/knowledge-sources.md).
