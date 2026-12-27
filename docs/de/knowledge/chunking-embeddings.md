# Chunking und Embeddings

## Warum Dokumente geteilt werden

Ein Embedding verdichtet einen Textabschnitt zu einem Vektor. Sehr große Abschnitte können viele Themen enthalten und dadurch unspezifisch werden. Kleine Abschnitte liefern präzisere Fundstellen, verlieren aber möglicherweise notwendigen Kontext. Der Standard ist deshalb ein Kompromiss:

```yaml
embeddings:
  model: "BAAI/bge-m3"
  chunk_size: 768
  chunk_overlap: 128
```

Die Werte sind Tokens des BGE-M3-Tokenizers. `chunk_size` ist dabei eine Zielobergrenze und keine Aufforderung, jeden Chunk bis zum letzten Token zu füllen. Das Chunking beachtet folgende Grenzen in dieser Reihenfolge:

1. Juristische Paragraphen ab Überschriften wie `§ 12` oder `Art. 5` werden als eigenständige Einheiten erhalten.  
2. In nicht juristisch gegliederten Texten bildet jeder durch eine Leerzeile getrennte Absatz einen eigenen Chunk, auch wenn dadurch weniger als 768 Tokens genutzt werden.  
3. Nur ein Absatz oder Paragraph, der die Zielgröße überschreitet, wird weiter geteilt. Die Teilung erfolgt an Satzgrenzen, sodass reguläre Chunks mit einem vollständigen Satz beginnen und enden.  
4. Der Overlap übernimmt ausschließlich vollständige Sätze und höchstens 128 Tokens. Er kann daher kleiner als der konfigurierte Wert sein.  
5. Nur bei einer einzelnen überlangen Einheit ohne erkennbare Satzgrenze bleibt ein tokenbasierter Fallback notwendig, damit die Modellgrenze eingehalten werden kann.  

Dadurch bleiben fachliche und rechtliche Sinneinheiten erhalten. Insbesondere wird ein juristischer Paragraph nicht allein deshalb mit dem nächsten Paragraphen verbunden, weil im Chunk noch Platz wäre.

## Warum nicht 8192 Tokens?

BGE-M3 kann technisch bis zu 8192 Tokens verarbeiten. Diese Obergrenze ist jedoch keine optimale Retrieval-Größe. Ein einzelner 8192-Token-Vektor kann Fristen, Zuständigkeiten, Ausnahmen und Verfahrensschritte zugleich repräsentieren. Ein 768-Token-Chunk ist für eine konkrete E-Mail-Frage meist präziser und auf der CPU schneller zu berechnen.

## Auswirkungen einer Änderung

Änderungen am Modell, an Chunkgröße, Overlap oder Chunking-Algorithmus gelten nur für neu indexierte Inhalte. Führen Sie `mcp-uni memory update` aus, um alle vorhandenen Memory-Dateien mit der aktuellen Logik neu aufzubauen. Der Watchdog ersetzt außerdem alle Chunks einer Datei, sobald er diese neu synchronisiert.

Ein Modellwechsel kann außerdem die Vektordimension ändern. In diesem Fall sollte der betroffene Memory-Index vollständig neu aufgebaut werden.
