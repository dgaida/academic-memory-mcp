# Managing domain knowledge

Knowledge for email replies starts in the `Memory` folders configured in `config/classifier_memory_paths.yaml`. Original files remain authoritative. Two complementary stores are derived from them:

- the [Memory index](memory-index.md), containing searchable original-text chunks;  
- an optional [OKF bundle](../packages/okf/index.md), containing structured extracted knowledge.  

```mermaid
flowchart TD
    A[Memory folder] --> B[Parser]
    B --> C[Token chunks]
    C --> D[BGE-M3]
    D --> E[Qdrant]
    C --> F[BM25]
    A --> G[OKF pipeline]
```

Use `mcp-uni memory update` for the initial build. Use the [Watchdog](watchdog.md) for continuous updates.
