# Ablauf einer E-Mail-Antwort

```mermaid
sequenceDiagram
    participant Mail as Eingehende E-Mail
    participant Classifier as Klassifikator
    participant Questions as Suchfragen-LLM
    participant Memory as Memory-Index
    participant OKF
    participant Web as Web-Cache
    participant Reply as Antwort-LLM
    participant GUI as NiceGUI

    Mail->>Classifier: Betreff, Text, Anhänge
    Classifier-->>Questions: Themenklasse
    Questions-->>Memory: bis zu 3 Fragen
    Questions-->>OKF: dieselben Fragen
    Questions-->>Web: dieselben Fragen
    Memory-->>Reply: bis zu 3 eindeutige Chunks
    OKF-->>Reply: strukturierte Treffer
    Web-->>Reply: aktuelle Treffer
    Reply-->>GUI: Antwortentwurf
```

Die Themenklasse wird über `config/classifier_memory_paths.yaml` einem Indexnamen zugeordnet. Nur `data/memory/<Indexname>/` wird für diesen Memory-Abruf geöffnet. Die globale Dokumentensuche ist nicht beteiligt.

Alle Quellabrufe und ausgewählten Chunks werden in den Process Traces gespeichert und in der NiceGUI-Oberfläche sichtbar gemacht. So lässt sich nachvollziehen, welche Information in den Antwortkontext gelangte.

Bei widersprüchlichen Quellen gilt für den Prompt: aktuelle amtliche Webquelle vor OKF-Artefakt vor Memory-Chunk. Der Entwurf bleibt dennoch prüfpflichtig.
