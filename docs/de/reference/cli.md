# CLI-Referenz

Diese Seite fasst die wichtigsten Befehle der Kommandozeile zusammen. Die tatsächliche Verfügbarkeit einzelner Optionen hängt von der installierten Version ab; prüfen Sie bei Bedarf zusätzlich die Hilfeausgabe des jeweiligen Befehls.

```bash
mcp-uni --help
```

## `mcp-uni index`

Baut oder aktualisiert den lokalen Index.

```bash
mcp-uni index
```

Typische Verwendung:

- nach Änderung der Ordnerkonfiguration.  
- nach Hinzufügen neuer Dokumente.  
- vor größeren Such- oder RAG-Workflows.  

Verwandte Seiten:

- [Lokale Suche nutzen](../workflows/local-search.md)  
- [Indexierung im Detail](../usage/indexing-details.md)  

## `mcp-uni search`

Sucht in der lokalen Wissensbasis.

```bash
mcp-uni search "Themenvorschlag Bachelorarbeit Machine Learning"
```

Gute Suchanfragen kombinieren Person, Thema, Dokumenttyp oder Prozessbegriff.

Beispiele:

```bash
mcp-uni search "Kolloquium finale Abgabe Masterarbeit"
mcp-uni search "Prüfungsordnung Praxisprojekt Frist"
mcp-uni search "Student fragt nach Anmeldung Bachelorarbeit"
```

## `mcp-uni serve-mcp`

Startet den lokalen MCP-Server.

```bash
mcp-uni serve-mcp
```

Der Server stellt Werkzeuge für kompatible MCP-Clients bereit. Nutzen Sie diesen Modus, wenn ein Agent auf lokale Suche, Metadaten oder definierte Aktionen zugreifen soll.

Verwandte Seiten:

- [MCP-Agent anbinden](../workflows/mcp-agent.md)  
- [MCP Integration](../usage/mcp.md)  
- [MCP-Tools](mcp-tools.md)  

## Hilfe und Diagnose

Viele Befehle unterstützen eine Hilfeausgabe:

```bash
mcp-uni --help
mcp-uni index --help
mcp-uni search --help
mcp-uni serve-mcp --help
```

Wenn ein Befehl fehlschlägt, prüfen Sie zuerst:

1. Ist die richtige Python- oder Conda-Umgebung aktiv?  
2. Wurde `pip install -e .` erfolgreich ausgeführt?  
3. Sind Konfigurationsdateien vorhanden?  
4. Läuft Ollama, falls ein LLM benötigt wird?  
5. Stimmen die lokalen Pfade in `config/*.yaml`?  

## Weiterführende Seiten

- [Schnellstart](../quickstart.md)  
- [Konfiguration](../configuration.md)  
- [Fehlerbehebung](../troubleshooting.md)  
