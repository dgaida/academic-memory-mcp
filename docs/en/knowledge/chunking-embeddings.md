# Chunking and embeddings

## Why documents are split

An embedding compresses a text passage into one vector. Very large passages may contain many topics and become unspecific. Small passages produce precise evidence but may lose required context. The default is therefore a compromise:

```yaml
embeddings:
  model: "BAAI/bge-m3"
  chunk_size: 768
  chunk_overlap: 128
```

Values are tokens produced by the BGE-M3 tokenizer. Adjacent chunks share 128 tokens so that statements crossing a boundary remain intact.

## Why not 8192 tokens?

BGE-M3 can technically process up to 8192 tokens. That limit is not an optimal retrieval size. One 8192-token vector may represent deadlines, responsibilities, exceptions, and procedures simultaneously. A 768-token chunk is usually more precise for a specific email question and faster to compute on a CPU.

## Effects of a change

Model, chunk-size, or overlap changes only affect newly indexed content. Restart the Watchdog or run `mcp-uni memory update` afterwards. The Watchdog replaces every chunk of each synchronized source file.

A model change may also alter vector dimensions. Rebuild the affected Memory index completely in that case.
