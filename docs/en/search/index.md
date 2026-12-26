# Hybrid Memory-index search

Each Memory index combines two signals:

- **Qdrant/BGE-M3:** finds semantically similar wording, including cross-language German/English matches.  
- **BM25:** favors exact terms, identifiers, names, and wording from original text.  

`SearchIndex._search_native()` merges the results. Each hit contains chunk text and source metadata. Email replies open only the index assigned to the classified topic.

Global `qmd` search is disabled for Memory indexes so that unrelated collections cannot enter class-specific retrieval.
