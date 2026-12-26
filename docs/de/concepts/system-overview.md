# System in 10 Minuten verstehen

## Ziel des Systems

MCP University soll eingehende E-Mails mit Informationen aus Ihren fachlichen Dokumenten beantworten. Eine E-Mail wird zunächst einer Themenklasse zugeordnet. Anschließend durchsucht das System nur die Wissensbestände, die für diese Klasse konfiguriert sind, und übergibt die besten Fundstellen an das Antwortmodell.

Die technische Umsetzung ist in der [Architekturübersicht](../architecture/index.md) beschrieben. Sie dient als Vertiefung; die Startseite bleibt auf Ziele und konkrete Einstiege konzentriert.

```mermaid
flowchart LR
    A[E-Mail] --> B[Themenklasse]
    B --> C[Suchfragen]
    C --> D[Memory-Index]
    C --> E[OKF]
    C --> F[Webquelle]
    D --> G[Antwortkontext]
    E --> G
    F --> G
    G --> H[Antwortentwurf]
```

## Der zentrale Datenbestand: der Memory-Index

Fachliche Originaldokumente liegen in konfigurierten `Memory`-Ordnern. Das System

1. liest jedes Dokument mit dem passenden Parser,  
2. teilt den Text standardmäßig in [768 Tokens mit 128 Tokens Überlappung](../knowledge/chunking-embeddings.md),  
3. erzeugt mit `BAAI/bge-m3` einen Vektor pro Abschnitt,  
4. speichert Vektor und Text im [klassenspezifischen Memory-Index](../knowledge/memory-index.md),  
5. hält denselben Text zusätzlich für die BM25-Stichwortsuche vor.  

Die Zuordnung von E-Mail-Klassen zu Memory-Ordnern steht in `config/classifier_memory_paths.yaml`. Mehrere Klassen dürfen denselben Index teilen.

## Was geschieht bei einer E-Mail?

Nach der Klassifikation erzeugt der `EmailController` bis zu drei fachliche Suchfragen. Jede Frage wird an die konfigurierten Quellen gestellt. Aus den Ergebnissen des Memory-Index werden über alle Fragen hinweg höchstens drei eindeutige Chunks ausgewählt. Diese Chunks werden nicht als fertige Antwort verwendet, sondern als belegbarer Zusatzkontext für das Antwortmodell.

Der vollständige Ablauf steht unter [Ablauf einer E-Mail-Antwort](../email-replies/process.md). Die genaue Suche erklärt [Retrieval und RAG](../email-replies/retrieval.md).

## Welche Wissensquellen gehören zum Antwortworkflow?

| Quelle | Inhalt | Aufgabe |
|---|---|---|
| [Memory-Index](../knowledge/memory-index.md) | Chunks der Originaldokumente | semantische und lexikalische Fundstellen |
| [OKF](../packages/okf/index.md) | extrahierte Begriffe, Regeln, Entitäten und Tabellen | strukturierter Fachkontext |
| [Webquelle](../usage/knowledge-sources.md#webquellen) | gecachte amtliche Webseiten und PDFs | aktuelle externe Informationen |
| E-Mail- und Personenkontext | Verlauf, Profil, Anrede und Workflowdaten | individueller Gesprächskontext |

Der globale Dokumentindex unter `data/indexes/qdrant/` gehört **nicht** zu diesem Ablauf. Er ist eine [optionale CLI-/MCP-Suchfunktion](../search/global-document-search.md).

## Wie bleiben die Daten aktuell?

`mcp-uni watch` überwacht die konfigurierten Memory-Ordner. Neue oder geänderte Dateien werden erneut geparst; ihre alten Chunks werden vollständig ersetzt. Bei Löschungen entfernt der Watchdog die zugehörigen Chunks aus Qdrant und BM25. Die Watchdog-GUI zeigt genau die persistent gespeicherten Chunks. Details: [Automatische Aktualisierung](../knowledge/watchdog.md).

## Nächste Schritte

1. [Memory-Index verstehen](../knowledge/memory-index.md)  
2. [Memory-Ordner konfigurieren](../configuration.md)  
3. [Watchdog starten](../knowledge/watchdog.md)  
4. [E-Mail-Antwortprozess nachvollziehen](../email-replies/process.md)  
