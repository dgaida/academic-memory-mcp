# Inhalt des Memory-Index

## Zweck

Der klassenspezifische Memory-Index liefert fachliche Originalstellen für E-Mail-Antworten. Er liegt unter `data/memory/<Indexname>/` und besteht aus einem lokalen Qdrant-Vektorbestand, `corpus.json` und `bm25_index.pkl`.

## Zuordnung zu einer E-Mail-Klasse

```yaml
class_paths:
  PAV_Anerkennung: "D:/TH_Koeln/PAV/Memory"
  PAV_Prüfungsanmeldung: "D:/TH_Koeln/PAV/Memory"
```

Beide Klassen teilen denselben Quellordner und damit den aufgelösten Index `data/memory/PAV/`. Die Klassifikation entscheidet somit, **welcher** Index durchsucht wird.

## Inhalt eines Chunks

```json
{
  "doc_id": "D:/TH_Koeln/PAV/Memory/Pruefungsordnung.pdf_chunk_7",
  "content": "Der Rücktritt von einer Prüfung ...",
  "metadata": {
    "source_file": "D:/TH_Koeln/PAV/Memory/Pruefungsordnung.pdf",
    "memory_index": "PAV",
    "chunk_index": 7,
    "source_hash": "<SHA-256 des Dateiinhalts>"
  }
}
```

Qdrant speichert den BGE-M3-Vektor und denselben Payload. `corpus.json` hält Text und Metadaten für BM25 vor. `bm25_index.pkl` ist der daraus erzeugte lexikalische Index.

## Aktualisierungsregeln

- Neue Datei: Alle Chunks werden erzeugt und gespeichert.  
- Geänderte Datei: Sämtliche alten Chunks dieser Quelle werden entfernt und durch die neuen ersetzt.  
- Gelöschte Datei oder Ordner: Alle zugehörigen Chunks werden aus Qdrant und BM25 entfernt.  
- Neustart des Watchdogs: Jeder konfigurierte Memory-Ordner wird per SHA-256-Inhalts-Hash abgeglichen. Nur neue oder geänderte Dateien werden erneut verarbeitet; dadurch werden Änderungen während einer Ausfallzeit ohne erneutes Chunking unveränderter Dateien nachgezogen. Altbestände ohne Hash werden einmalig aktualisiert.  

Die [Watchdog-GUI](watchdog.md) zeigt die Chunks, die nach einer erfolgreichen Operation tatsächlich gespeichert wurden.
