# Retrieval und RAG für E-Mail-Antworten

## Was bedeutet RAG hier?

Retrieval Augmented Generation bedeutet, dass das Antwortmodell nicht nur die E-Mail erhält. Zuvor sucht das System passende Fundstellen aus den für die Themenklasse konfigurierten Wissensquellen und ergänzt damit den Prompt.

## Memory-Retrieval im Detail

1. Der Klassifikator liefert beispielsweise `PAV_Prüfungsanmeldung`.  
2. `classifier_memory_paths.yaml` ordnet diese Klasse `D:/TH_Koeln/PAV/Memory` zu.  
3. Aus gemeinsam genutzten Pfaden wird der Indexname `PAV` aufgelöst.  
4. Der Controller öffnet ausschließlich `data/memory/PAV/`.  
5. Bis zu drei generierte Fragen werden jeweils mit `top_k=3` hybrid gesucht.  
6. Qdrant liefert semantisch ähnliche Chunks; BM25 ergänzt lexikalisch passende Chunks.  
7. Über alle Fragen werden die drei höchstbewerteten eindeutigen Chunktexte ausgewählt.  
8. Diese Texte gelangen als „Relevante Informationen aus der Datenbank“ in den Antwortkontext.  

## Was wird nicht durchsucht?

Der optionale globale Index unter `data/indexes/qdrant/` wird für diesen Ablauf nicht geöffnet. Er kann daher weder die Klassenabgrenzung verwässern noch unbeabsichtigt allgemeine Dokumente in den E-Mail-Prompt einbringen.

## Nachvollziehbarkeit

Der Prozess-Trace enthält Klasse, Indexname, Indexpfad, Suchfragen, Trefferzahl, Scores, Quelldateien, Textvorschauen und die final ausgewählten Chunks. Damit kann ein zu allgemeiner oder falscher Antwortentwurf bis zum Retrieval zurückverfolgt werden.

Siehe auch [Inhalt des Memory-Index](../knowledge/memory-index.md) und [Wissensquellen](../usage/knowledge-sources.md).
