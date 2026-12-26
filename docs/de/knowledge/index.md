# Fachwissen verwalten

Fachwissen für E-Mail-Antworten beginnt in den `Memory`-Ordnern aus `config/classifier_memory_paths.yaml`. Die Originaldateien bleiben die maßgebliche Quelle. Daraus entstehen zwei ergänzende Bestände:

- der [Memory-Index](memory-index.md) mit durchsuchbaren Originaltext-Chunks,  
- ein optionales [OKF-Bundle](../packages/okf/index.md) mit strukturiert extrahiertem Wissen.  

```mermaid
flowchart TD
    A[Memory-Ordner] --> B[Parser]
    B --> C[Token-Chunks]
    C --> D[BGE-M3]
    D --> E[Qdrant]
    C --> F[BM25]
    A --> G[OKF-Pipeline]
```

Für die Erstbefüllung kann `mcp-uni memory update` verwendet werden. Für laufende Aktualisierungen ist der [Watchdog](watchdog.md) vorgesehen.
