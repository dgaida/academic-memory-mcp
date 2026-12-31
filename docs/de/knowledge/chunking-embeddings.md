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

<<<<<<< Updated upstream  
1. Juristische Paragraphen ab Überschriften wie `§ 12` oder `Art. 5` werden als eigenständige Einheiten erhalten.  
2. In nicht juristisch gegliederten Texten bildet jeder durch eine Leerzeile getrennte Absatz einen eigenen Chunk, auch wenn dadurch weniger als 768 Tokens genutzt werden.  
3. Nur ein Absatz oder Paragraph, der die Zielgröße überschreitet, wird weiter geteilt. Die Teilung erfolgt an Satzgrenzen, sodass reguläre Chunks mit einem vollständigen Satz beginnen und enden.  
4. Der Overlap übernimmt bevorzugt vollständige Sätze und höchstens den konfigurierten Wert. Falls Satzgrenzen keinen ausreichenden Overlap erlauben, wird tokenbasiert aufgefüllt. Dadurch beträgt der tatsächliche Overlap immer mindestens die Hälfte des konfigurierten Werts (aufgerundet).  
5. Nur bei einer einzelnen überlangen Einheit ohne erkennbare Satzgrenze bleibt ein tokenbasierter Fallback notwendig, damit die Modellgrenze eingehalten werden kann.  
=======  
1. Juristische Paragraphen ab Überschriften wie `§ 12` oder `Art. 5` sowie gewöhnliche, durch Leerzeilen getrennte Absätze werden zunächst als vollständige Struktureinheiten erkannt.  
2. Der Chunk wird anschließend gierig mit so vielen vollständigen Absätzen oder Paragraphen gefüllt, wie unterhalb von 768 Tokens vollständig hineinpassen. Drei passende Absätze können daher gemeinsam einen Chunk bilden.  
3. Passt die nächste Struktureinheit nicht mehr vollständig, endet der Chunk vor ihr. `chunk_overlap` dient hierbei zugleich als Mindestgröße: Ein regulärer Chunk soll standardmäßig mindestens 128 Tokens enthalten.  
4. Wäre der Chunk an der Strukturgrenze kürzer, werden so viele vollständige Anfangssätze der nächsten Einheit ergänzt, bis mindestens 128 Tokens erreicht sind oder kein weiterer Satz mehr passt. Die nächste Einheit bleibt für den Folgechunk vollständig erhalten. Zusätzlich beginnt jeder reguläre Folgechunk mit vollständigen Sätzen vom Ende des vorherigen Chunks. Wenn Satzgrenzen keinen ausreichenden Overlap erlauben, wird tokenbasiert aufgefüllt. Der tatsächliche Overlap beträgt daher immer mindestens die Hälfte des konfigurierten Werts (aufgerundet). Dadurch stehen kurze Überschriften niemals allein und Kontext bleibt über Chunkgrenzen hinweg erhalten.  
5. Nur ein einzelner Absatz oder Paragraph, der selbst die Zielgröße überschreitet, wird an Satzgrenzen geteilt. Ein einzelner überlanger Satz ohne mögliche Satzgrenze benötigt als letzte Rückfallebene eine tokenbasierte Teilung.  
>>>>>>> Stashed changes

Dadurch werden die Chunks ausreichend groß, ohne Absätze oder rechtliche Sinneinheiten unnötig zu zerschneiden.

## Warum nicht 8192 Tokens?

BGE-M3 kann technisch bis zu 8192 Tokens verarbeiten. Diese Obergrenze ist jedoch keine optimale Retrieval-Größe. Ein einzelner 8192-Token-Vektor kann Fristen, Zuständigkeiten, Ausnahmen und Verfahrensschritte zugleich repräsentieren. Ein 768-Token-Chunk ist für eine konkrete E-Mail-Frage meist präziser und auf der CPU schneller zu berechnen.

## Auswirkungen einer Änderung

Änderungen am Modell, an Chunkgröße, Overlap oder Chunking-Algorithmus gelten nur für neu indexierte Inhalte. Führen Sie `mcp-uni memory update` aus, um alle vorhandenen Memory-Dateien mit der aktuellen Logik neu aufzubauen. Der Watchdog ersetzt außerdem alle Chunks einer Datei, sobald er diese neu synchronisiert.

Ein Modellwechsel kann außerdem die Vektordimension ändern. In diesem Fall sollte der betroffene Memory-Index vollständig neu aufgebaut werden.
