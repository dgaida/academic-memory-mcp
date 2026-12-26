# Daten und Speicherorte

## Primärer E-Mail-Antwortworkflow

| Bestand | Inhalt | Speicherort |
|---|---|---|
| Memory-Index | Originaltext-Chunks, Vektoren und BM25-Korpus | `data/memory/<Indexname>/` |
| OKF-Bundle | Begriffe, Definitionen, Entitäten und Tabellen | neben `Memory` im Ordner `okf/` |
| Web-Cache | gecrawlte Webseiten und PDFs | `data/cache/web_sources/` |
| Process Traces | Suchfragen, Treffer und LLM-Prozessstatus | `data/process_traces/` |

## Unterstützende Daten

SQLite speichert Metadaten, Dateihashes, Zusammenfassungen, Studierendeninformationen und Ontologiebeziehungen. Diese Daten unterstützen Crawler, Profile und Verwaltung, sind aber nicht mit dem klassenspezifischen Memory-Index gleichzusetzen.

## Optionale globale Suche

`data/indexes/qdrant/` gehört zur [optionalen globalen Dokumentensuche](../search/global-document-search.md). Dieser Bestand wird im automatischen E-Mail-Retrieval nicht verwendet.
