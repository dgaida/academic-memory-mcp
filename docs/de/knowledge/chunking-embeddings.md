# Chunking und Embeddings

## Warum Dokumente geteilt werden

Ein Embedding verdichtet einen Textabschnitt zu einem Vektor. Sehr große Abschnitte können viele Themen enthalten und dadurch unspezifisch werden. Kleine Abschnitte liefern präzisere Fundstellen, verlieren aber möglicherweise notwendigen Kontext. Der Standard ist deshalb ein Kompromiss:

```yaml
embeddings:
  model: "BAAI/bge-m3"
  chunk_size: 768
  chunk_overlap: 128
```

Die Werte sind Tokens des BGE-M3-Tokenizers. Benachbarte Chunks teilen 128 Tokens, damit Aussagen an einer Grenze nicht auseinandergerissen werden.

## Warum nicht 8192 Tokens?

BGE-M3 kann technisch bis zu 8192 Tokens verarbeiten. Diese Obergrenze ist jedoch keine optimale Retrieval-Größe. Ein einzelner 8192-Token-Vektor kann Fristen, Zuständigkeiten, Ausnahmen und Verfahrensschritte zugleich repräsentieren. Ein 768-Token-Chunk ist für eine konkrete E-Mail-Frage meist präziser und auf der CPU schneller zu berechnen.

## Auswirkungen einer Änderung

Änderungen an Modell, Chunkgröße oder Overlap gelten nur für neu indexierte Inhalte. Starten Sie anschließend den Watchdog neu oder führen Sie `mcp-uni memory update` aus. Der Watchdog ersetzt alle Chunks jeder synchronisierten Quelldatei.

Ein Modellwechsel kann außerdem die Vektordimension ändern. In diesem Fall sollte der betroffene Memory-Index vollständig neu aufgebaut werden.
