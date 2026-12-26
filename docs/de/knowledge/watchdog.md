# Automatische Aktualisierung mit dem Watchdog

## Aufgabe

Der Watchdog hält fachliche Memory-Indizes aktuell. Er überwacht die Memory-Ordner aus `config/classifier_memory_paths.yaml` und verarbeitet unterstützte Dateien nach einer kurzen Debounce-Zeit.

```bash
mcp-uni watch --gui
```

Die Oberfläche läuft standardmäßig unter `http://127.0.0.1:8088`.

## Verarbeitung einer Dateiänderung

```mermaid
flowchart LR
    A[Dateiänderung] --> B[Parser]
    B --> C[768/128 Token-Chunks]
    C --> D[BGE-M3]
    D --> E[Qdrant]
    C --> F[BM25]
    E --> G[Watchdog-GUI]
    F --> G
    A --> H[OKF bei PDF]
```

Bei Änderungen ersetzt der Watchdog alle alten Chunks der Quelldatei. Bei Datei- oder Ordnerlöschungen entfernt er die betroffenen Chunks. Beim Start synchronisiert er alle konfigurierten Memory-Ordner, sodass Änderungen während einer Unterbrechung nachgeholt werden.

## Was zeigt die GUI?

Die GUI zeigt ausschließlich Ergebnisse erfolgreicher persistenter Indexoperationen:

- Quelldatei und Zielindex,  
- Status `indexed` oder `deleted`,  
- Pfad unter `data/memory/<Indexname>`,  
- Embedding-Modell,  
- Chunkgröße und Overlap,  
- Speicherstatus von Qdrant und BM25,  
- Anzahl und Inhalt der tatsächlich gespeicherten Chunks,  
- Zeitpunkt der Verarbeitung.  

Die angezeigten Chunks sind keine separaten Vorschauen. Es sind dieselben Texte, die Qdrant als Payload und BM25 über `corpus.json` durchsuchen.

## OKF-Aktualisierung

Bei PDF-Änderungen baut der Watchdog zusätzlich das benachbarte OKF-Bundle neu. OKF und Memory-Index sind getrennte Wissensquellen: Der Memory-Index bewahrt Originalpassagen, OKF extrahiert strukturierte Begriffe, Regeln und Tabellen.
