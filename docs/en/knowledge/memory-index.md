# Memory index contents

## Purpose

The class-specific Memory index supplies original domain passages for email replies. It resides at `data/memory/<index-name>/` and consists of a local Qdrant vector store, `corpus.json`, and `bm25_index.pkl`.

## Mapping an email class

```yaml
class_paths:
  PAV_Anerkennung: "D:/TH_Koeln/PAV/Memory"
  PAV_Prüfungsanmeldung: "D:/TH_Koeln/PAV/Memory"
```

Both classes share the same source folder and therefore the resolved index `data/memory/PAV/`. Classification determines **which** index is searched.

## Chunk contents

```json
{
  "doc_id": "D:/TH_Koeln/PAV/Memory/Pruefungsordnung.pdf_chunk_7",
  "content": "Withdrawal from an examination ...",
  "metadata": {
    "source_file": "D:/TH_Koeln/PAV/Memory/Pruefungsordnung.pdf",
    "memory_index": "PAV",
    "chunk_index": 7,
    "source_hash": "<SHA-256 of the file contents>"
  }
}
```

Qdrant stores the BGE-M3 vector and the same payload. `corpus.json` retains text and metadata for BM25. `bm25_index.pkl` is the lexical index built from that corpus.

## Update rules

- New file: all chunks are created and stored.  
- Changed file: every old chunk from that source is removed and replaced.  
- Deleted file or directory: all related chunks are removed from Qdrant and BM25.  
- Watchdog restart: every configured Memory folder is compared by SHA-256 content hash. Only new or changed files are processed again, catching offline changes without re-chunking unchanged files. Existing entries without a hash are updated once.  

The [Watchdog GUI](watchdog.md) displays chunks actually persisted after a successful operation.
