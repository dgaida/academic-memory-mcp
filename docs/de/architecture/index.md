# Architektur

Diese Seite beschreibt die technische Architektur hinter dem [Systemüberblick](../concepts/system-overview.md). Die zentrale Architektur ist heute nicht ein einzelner globaler Dokumentindex, sondern das Zusammenspiel aus fachlichen Memory-Indizes, OKF, Webquellen und dem E-Mail-Antwortworkflow.

## Die drei Verarbeitungspfade

```mermaid
flowchart TB
    subgraph Knowledge["Fachwissen für E-Mail-Antworten"]
        M[Memory-Ordner] --> P[Parser]
        P --> C[768-Token-Chunks<br/>128 Token Overlap]
        C --> V[BGE-M3]
        V --> Q[Qdrant<br/>data/memory/index]
        C --> B[BM25<br/>corpus.json]
        M --> O[OKF-Pipeline für PDFs]
    end

    subgraph Reply["E-Mail-Antwort"]
        E[Eingehende E-Mail] --> K[Klassifikation]
        K --> R[Suchfragen]
        R --> Q
        R --> O
        R --> W[Web-Cache]
        Q --> X[Antwortkontext]
        O --> X
        W --> X
        X --> L[Antwortmodell]
    end

    subgraph Optional["Optionale allgemeine Suche"]
        D[Allgemeine Dateien] --> S[Globaler Dokumentindex<br/>data/indexes/qdrant]
        S --> MCP[MCP / CLI]
    end
```

Die drei Pfade sind bewusst getrennt:

- **Memory-Index:** Volltext-Chunks aus fachlichen Originaldateien für klassenspezifisches Retrieval.  
- **OKF:** Strukturierte Artefakte wie Begriffe, Regeln, Entitäten und Tabellen. OKF ersetzt den Memory-Index nicht.  
- **Globaler Dokumentindex:** Optionale, klassenübergreifende CLI-/MCP-Suche. Er wird im automatischen E-Mail-Retrieval nicht verwendet.  

## Komponenten des primären Workflows

### Ingestion und Aktualisierung

1. Der `MemoryIndexPathLoader` liest `config/classifier_memory_paths.yaml` und löst Klassen auf gemeinsame Indexnamen auf.  
2. Die `ParserFactory` liest neue oder geänderte Dateien aus dem jeweiligen `Memory`-Ordner.  
3. `MemoryIndexer` teilt den Volltext tokenbasiert in 768/128-Abschnitte und erzeugt BGE-M3-Embeddings.  
4. `SearchIndex.replace_source_documents()` ersetzt die Chunks der Quelldatei in Qdrant und BM25 atomar.  
5. Bei Löschungen entfernt `remove_missing_source_documents()` die verwaisten Chunks.  
6. Der Watchdog zeigt danach genau die persistent gespeicherten Chunks in seiner GUI.  

Der Watchdog kann parallel rekursive Ordnerzusammenfassungen und bei PDF-Änderungen eine vollständige OKF-Neuerzeugung ausführen. Diese Aufgaben sind nicht mit dem Memory-Index gleichzusetzen.

### E-Mail-Retrieval und Antwort

1. Der `EmailClassifier` ordnet die E-Mail einer Themenklasse zu.  
2. `EmailController` löst daraus den zugehörigen Memory-Index auf.  
3. Bis zu drei Suchfragen werden hybrid über Qdrant und BM25 ausgeführt.  
4. Die besten eindeutigen Chunks werden mit OKF-, Web- und Gesprächskontext zum Antwortkontext verbunden.  
5. Das Antwortmodell erzeugt einen Entwurf, der in der NiceGUI geprüft werden kann.  

Details stehen unter [Ablauf einer E-Mail-Antwort](../email-replies/process.md) und [Retrieval und RAG](../email-replies/retrieval.md).

## Metadaten und optionale Funktionen

- **SQLite-Metadatenbank:** Änderungsverfolgung, Dateihashes, Zusammenfassungen, Personen- und Ontologiedaten. Sie ist kein Ersatz für den Memory-Index.  
- **FastMCP:** Stellt ausgewählte Werkzeuge bereit, unter anderem die optionale globale Dokumentensuche.  
- **Globaler Dokumentindex:** LLM-Zusammenfassungen allgemeiner Dateien unter `data/indexes/qdrant/`; siehe [Optionale globale Dokumentensuche](../search/global-document-search.md).  

## Lebenszyklus einer Memory-Datei

```mermaid
sequenceDiagram
    participant FS as Memory-Datei
    participant WD as Watchdog
    participant PI as Parser/MemoryIndexer
    participant IX as Qdrant + BM25
    participant GUI as Watchdog-GUI

    FS->>WD: Erstellen / Ändern / Löschen
    WD->>PI: Datei zur Synchronisierung
    PI->>IX: Alte Quelle ersetzen oder entfernen
    IX-->>GUI: Persistierter Chunk-Bericht
    GUI-->>WD: Status und Metadaten anzeigen
```
