# Workflow: MCP-Agent anbinden

Dieser Workflow beschreibt, wie MCP University lokale Werkzeuge über den FastMCP-Server bereitstellt, damit kompatible KI-Clients auf lokale Suche, Metadaten und Aktionen zugreifen können.

## Ziel

Ein KI-Agent soll nicht direkt auf alle Dateien zugreifen müssen, sondern über klar definierte lokale Werkzeuge arbeiten. Der MCP-Server bildet diese Werkzeugschnittstelle.

## Eingangsdaten

- lokale Suchindizes.  
- SQLite-Metadaten.  
- konfigurierte Ordner und Modelle.  
- lokale Parser-, Such- und Zusammenfassungsfunktionen.  
- optional Outlook-nahe Werkzeuge für Termine und E-Mails.  

## Ablauf

```mermaid
sequenceDiagram
    participant Client as MCP-kompatibler Client
    participant Server as MCP University Server
    participant Search as Retrieval
    participant DB as SQLite Metadata Store
    participant LLM as Ollama

    Client->>Server: Werkzeug aufrufen
    Server->>Search: relevante Treffer suchen
    Server->>DB: Metadaten laden
    Server->>LLM: optional lokal zusammenfassen
    Server->>Client: strukturiertes Ergebnis zurückgeben
```

## Typischer Start

```bash
mcp-uni serve-mcp
```

Danach kann ein kompatibler Client so konfiguriert werden, dass er den lokalen Server als Werkzeuganbieter nutzt.

## Sicherheitsprinzip

Der MCP-Server sollte nur Werkzeuge bereitstellen, die Sie bewusst lokal nutzen möchten. Besonders Werkzeuge mit Seiteneffekten, etwa Kalenderaktionen oder Anhänge speichern, sollten klar dokumentiert und im Client sichtbar sein.

## Typische Werkzeugarten

| Werkzeugart | Zweck | Seiteneffekt |
|---|---|---|
| Suche | lokale Dokumente und E-Mails finden | keiner |
| Zusammenfassung | lokale Inhalte verdichten | normalerweise keiner |
| Datenbankzugriff | Metadaten, Aliase und Personen laden | lesend oder schreibend je nach Werkzeug |
| Kalender | Termine vorbereiten oder anlegen | Outlook-/Kalenderänderung |
| E-Mail-Aktionen | Anhänge speichern oder Archivierung unterstützen | Dateiänderungen |

## Weiterführende Seiten

- [MCP Integration](../usage/mcp.md)  
- [MCP-Tools Referenz](../reference/mcp-tools.md)  
- [CLI-Referenz](../reference/cli.md)  
- [Datenschutz & Offline-First](../privacy.md)  
