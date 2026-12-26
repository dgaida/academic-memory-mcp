# Hybride Suche im Memory-Index

Jeder Memory-Index kombiniert zwei Signale:

- **Qdrant/BGE-M3:** findet semantisch ähnliche Formulierungen, auch sprachübergreifend zwischen Deutsch und Englisch.  
- **BM25:** bevorzugt konkrete Begriffe, Kennungen, Namen und Formulierungen aus dem Originaltext.  

Die Ergebnisse werden in `SearchIndex._search_native()` zusammengeführt. Ein Treffer enthält den Chunktext und Metadaten zur Quelldatei. Für E-Mail-Antworten wird nur der Index der klassifizierten Themenklasse geöffnet.

Die globale `qmd`-Suche ist für Memory-Indizes deaktiviert, damit keine Treffer aus anderen Beständen in das klassenspezifische Retrieval gelangen.
