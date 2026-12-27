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

1. Legal sections beginning with headings such as `§ 12` or `Art. 5` are preserved as independent units.  
2. In text without legal sectioning, every paragraph separated by a blank line becomes its own chunk, even if this uses fewer than 768 tokens.  
3. Only a paragraph or legal section exceeding the target size is split further. It is split at sentence boundaries, so regular chunks begin and end with complete sentences.  
4. Overlap copies complete sentences only, up to 128 tokens. It may therefore be smaller than the configured value.  
5. A token-based fallback remains necessary only for a single oversized unit without a detectable sentence boundary, in order to respect the model limit.  

This preserves semantic and legal units. In particular, a legal section is not joined to the next one merely because the chunk still has spare capacity.

## Why not 8192 tokens?

BGE-M3 can technically process up to 8192 tokens. That limit is not an optimal retrieval size. One 8192-token vector may represent deadlines, responsibilities, exceptions, and procedures simultaneously. A 768-token chunk is usually more precise for a specific email question and faster to compute on a CPU.

## Effects of a change

Changes to the model, chunk size, overlap, or chunking algorithm only affect newly indexed content. Run `mcp-uni memory update` to rebuild all existing Memory files with the current logic. The Watchdog also replaces all chunks of a file whenever it synchronizes that file again.

A model change may also alter vector dimensions. Rebuild the affected Memory index completely in that case.
