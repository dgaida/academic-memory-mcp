# Workflow: Lokale Suche nutzen

Dieser Workflow beschreibt, wie Dokumente, E-Mails und Notizen lokal indexiert und anschließend über hybride Suche auffindbar gemacht werden.

## Ziel

Die lokale Suche soll fachliche Informationen auffindbar machen, ohne Dokumente an externe Dienste zu übertragen. MCP University kombiniert semantische Suche mit klassischer Stichwortsuche.

## Eingangsdaten

- PDF-, DOCX-, Markdown- und Textdateien.  
- MSG- und EML-Dateien.  
- lokale Ordnerstrukturen aus `config/folders.yaml`.  
- Metadaten zu Dateien, Personen und Themen.  

## Ablauf

```mermaid
flowchart LR
    Folder[Konfigurierte Ordner] --> Hash[Änderungserkennung per Hash]
    Hash --> Changed{Datei neu oder geändert?}
    Changed -- Nein --> Skip[überspringen]
    Changed -- Ja --> Parser[Parser]
    Parser --> Chunks[Textabschnitte]
    Chunks --> Embeddings[Lokale Embeddings]
    Embeddings --> Qdrant[Qdrant]
    Chunks --> BM25[BM25]
    Parser --> Metadata[SQLite Metadata Store]
    Qdrant --> Search[Hybride Suche]
    BM25 --> Search
```

## Typische Befehle

```bash
mcp-uni index
mcp-uni search "Prüfungsordnung Bachelorarbeit Anmeldung"
```

## Ergebnis

Sie erhalten Suchtreffer aus lokalen Dokumenten und E-Mails. Je nach Implementierung enthalten Treffer Titel, Pfad, Textauszug, Relevanzinformationen und Metadaten.

## Gute Suchanfragen

- Verwenden Sie fachliche Schlüsselbegriffe.  
- Kombinieren Sie Person, Thema und Dokumenttyp.  
- Suchen Sie bei unklaren Begriffen semantisch, nicht nur nach exaktem Wortlaut.  

Beispiele:

```bash
mcp-uni search "Student möchte Bachelorarbeit zum Thema Explainable AI anmelden"
mcp-uni search "Kolloquium Termin finale Abgabe Masterarbeit"
mcp-uni search "Prüfungsordnung Praxisprojekt Abgabe Frist"
```

## Häufige Probleme

| Symptom | Ursache | Lösung |
|---|---|---|
| Keine Treffer | Ordner nicht konfiguriert oder Index nicht gebaut | `config/folders.yaml` prüfen und `mcp-uni index` ausführen |
| Veraltete Treffer | Dateien wurden nach dem letzten Indexlauf geändert | Index erneut ausführen |
| PDF ohne Text | gescanntes oder beschädigtes Dokument | Parser-/OCR-Hinweise in der Fehlerbehebung prüfen |

## Weiterführende Seiten

- [Indexierung im Detail](../usage/indexing-details.md)  
- [RAG-Prozess](../usage/rag-process.md)  
- [Konfiguration](../configuration.md)  
- [Fehlerbehebung](../troubleshooting.md)  
