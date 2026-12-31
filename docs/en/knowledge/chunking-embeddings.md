# Chunking and embeddings

## Why documents are split

An embedding compresses a text passage into one vector. Very large passages may contain many topics and become unspecific. Small passages produce precise evidence but may lose required context. The default is therefore a compromise:

```yaml
embeddings:
  model: "BAAI/bge-m3"
  chunk_size: 768
  chunk_overlap: 128
```

The values are tokens produced by the BGE-M3 tokenizer. `chunk_size` is a target upper bound, not an instruction to fill every chunk to the last token. Chunking observes the following boundaries in order:

<<<<<<< Updated upstream  
1. Legal sections beginning with headings such as `§ 12` or `Art. 5` are preserved as independent units.  
2. In text without legal sectioning, every paragraph separated by a blank line becomes its own chunk, even if this uses fewer than 768 tokens.  
3. Only a paragraph or legal section exceeding the target size is split further. It is split at sentence boundaries, so regular chunks begin and end with complete sentences.  
4. Overlap preferably copies complete sentences, up to the configured value. If sentence boundaries do not allow enough overlap, it is filled token-wise. The actual overlap is therefore always at least half the configured value (rounded up).  
5. A token-based fallback remains necessary only for a single oversized unit without a detectable sentence boundary, in order to respect the model limit.  
=======  
1. Legal sections beginning with headings such as `§ 12` or `Art. 5`, as well as ordinary paragraphs separated by blank lines, are first detected as complete structural units.  
2. The chunk is then greedily filled with as many complete paragraphs or legal sections as fit below 768 tokens. Three suitable paragraphs can therefore share one chunk.  
3. If the next structural unit no longer fits completely, the chunk ends before it. `chunk_overlap` also serves as the minimum size here: a regular chunk should contain at least 128 tokens by default.  
4. If the chunk would be shorter at that structural boundary, complete opening sentences from the next unit are added until at least 128 tokens are reached or no further sentence fits. The next unit remains complete in the following chunk. In addition, every regular successor chunk starts with complete sentences from the end of the previous chunk. If sentence boundaries do not allow enough overlap, it is filled token-wise. The actual overlap is therefore always at least half the configured value (rounded up). This prevents short headings from standing alone and preserves context across chunk boundaries.  
5. Only a single paragraph or legal section that itself exceeds the target size is split at sentence boundaries. A single oversized sentence without a usable sentence boundary requires token-based splitting as the final fallback.  
>>>>>>> Stashed changes

This produces sufficiently large chunks without unnecessarily splitting paragraphs or legal semantic units.

## Why not 8192 tokens?

BGE-M3 can technically process up to 8192 tokens. That limit is not an optimal retrieval size. One 8192-token vector may represent deadlines, responsibilities, exceptions, and procedures simultaneously. A 768-token chunk is usually more precise for a specific email question and faster to compute on a CPU.

## Effects of a change

Changes to the model, chunk size, overlap, or chunking algorithm only affect newly indexed content. Run `mcp-uni memory update` to rebuild all existing Memory files with the current logic. The Watchdog also replaces all chunks of a file whenever it synchronizes that file again.

A model change may also alter vector dimensions. Rebuild the affected Memory index completely in that case.
