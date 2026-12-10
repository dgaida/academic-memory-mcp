# Schnellstart: In 15 Minuten zum ersten Ergebnis

Diese Seite führt Sie vom lokalen Checkout bis zur ersten Suche und zum lokalen MCP-Server. Sie ist als kompakter Einstieg gedacht; Detailfragen werden in den verlinkten Handbuchseiten behandelt.

## Ziel

Am Ende dieses Schnellstarts können Sie:

- MCP University lokal installieren.  
- eine minimale Konfiguration anlegen.  
- einen ersten Dokumentordner indexieren.  
- die lokale Suche ausführen.  
- den MCP-Server für kompatible KI-Clients starten.  

## Voraussetzungen

- Python 3.10 oder neuer.  
- Eine aktivierte Python-Umgebung, empfohlen: Conda-Umgebung `mcp-university`.  
- Lokal laufendes Ollama mit dem Standardmodell `gemma4:e2b` oder einem in `config/models.yaml` eingetragenen Modell.  
- Zugriff auf lokale Dokumentordner mit PDF-, DOCX-, Markdown-, Text-, MSG- oder EML-Dateien.  
- Optional: Outlook auf Windows, wenn E-Mail-Export, Makros und Kalenderfunktionen genutzt werden sollen.  

## Schritt 1: Repository vorbereiten

```bash
git clone https://github.com/dgaida/academic-memory-mcp.git
cd academic-memory-mcp
```

Wenn Sie mit Conda arbeiten:

```bash
conda env create -f environment.yml
conda activate mcp-university
```

Alternativ kann eine bestehende Python-Umgebung verwendet werden.

## Schritt 2: Paket lokal installieren

```bash
pip install -e .
```

Damit stehen die Python-Pakete und die CLI `mcp-uni` lokal zur Verfügung.

## Schritt 3: Konfiguration anlegen

Kopieren Sie die Beispielkonfigurationen und passen Sie die Pfade an Ihre lokale Umgebung an.

```bash
cp config/user.yaml.example config/user.yaml
cp .env.example .env
```

Öffnen Sie danach mindestens `config/user.yaml` und tragen Sie Ihren Namen, Ihre primäre Hochschuladresse und Ihre E-Mail-Aliase ein. Prüfen Sie außerdem die Ordnerkonfiguration in `config/folders.yaml` oder der von Ihnen verwendeten Konfigurationsdatei.

Weitere Details: [Konfiguration](configuration.md).

## Schritt 4: Ollama prüfen

Starten Sie Ollama und laden Sie das Standardmodell, falls es noch nicht vorhanden ist.

```bash
ollama pull gemma4:e2b
curl http://localhost:11434/api/tags
```

Wenn Sie ein anderes Modell verwenden, tragen Sie es in `config/models.yaml` ein.

## Schritt 5: Ersten Index bauen

```bash
mcp-uni index
```

Der Indexlauf durchsucht die konfigurierten Ordner, parst unterstützte Dateitypen, aktualisiert Metadaten und baut die lokale Suchbasis auf.

## Schritt 6: Erste Suche ausführen

```bash
mcp-uni search "Themenvorschlag Bachelorarbeit Machine Learning"
```

Wenn keine Treffer erscheinen, prüfen Sie zuerst die Ordnerpfade, die unterstützten Dateiendungen und ob der Indexlauf erfolgreich abgeschlossen wurde.

## Schritt 7: MCP-Server starten

```bash
mcp-uni serve-mcp
```

Der Server stellt lokale Werkzeuge für kompatible MCP-Clients bereit. Typische Werkzeuge betreffen Suche, Datenbankzugriff, Zusammenfassungen, Kalender- und E-Mail-nahe Aktionen.

## Optional: E-Mail-GUI starten

Für die lokale E-Mail-Schnellsuche:

```bash
python scripts/email_search_gui.py
```

Für das Sortieren, Klassifizieren und Bearbeiten vorsortierter E-Mails:

```bash
python scripts/process_sorted_emails.py
```

## Was als Nächstes?

<div class="grid cards" markdown>

-   :material-email-fast:{ .lg .middle } __E-Mail-Workflow__  

    Lernen Sie, wie eingehende E-Mails klassifiziert, archiviert und beantwortet werden.

    [:octicons-arrow-right-24: E-Mail-Workflow](usage/email-workflow.md)

-   :material-magnify:{ .lg .middle } __Lokale Suche__  

    Verstehen Sie Indexierung, hybride Suche und RAG-Ablauf.

    [:octicons-arrow-right-24: Indexierung im Detail](usage/indexing-details.md)

-   :material-shield-lock:{ .lg .middle } __Datenschutz__  

    Sehen Sie, welche Daten lokal bleiben und wie Offline-First umgesetzt ist.

    [:octicons-arrow-right-24: Datenschutz & Offline-First](privacy.md)

-   :material-tools:{ .lg .middle } __Referenz__  

    Finden Sie zentrale CLI-Befehle, Skripte und MCP-Werkzeuge.

    [:octicons-arrow-right-24: CLI-Referenz](reference/cli.md)

</div>
