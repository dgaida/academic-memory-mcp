# Wissensquellen für E-Mail-Antworten

Der `EmailController` kann für eine klassifizierte E-Mail mehrere Wissensquellen kombinieren. Die Quellen ersetzen einander nicht: Sie erfüllen unterschiedliche Aufgaben und werden gemeinsam als zusätzlicher Kontext an das Antwort-LLM übergeben.

## Quellen und Zweck

| Quelle | Konfiguration/Speicherort | Retrieval | Geeignet für |
|---|---|---|---|
| OKF-Bundle | `config/classifier_memory_paths.yaml`, benachbarter Ordner `okf/` | BM25 über Definitionen, Konzepte, Tabellen, Entitäten und Quelldokumente | kompakte Regeln, Definitionen, Tabellen und nachvollziehbare Provenienz |
| Memory-Vektorindex | Memory-Pfade in `config/classifier_memory_paths.yaml`; Index unter `data/memory/<Index>` | drei LLM-generierte Fragen, semantische Suche, Top-3-Chunks | offene Formulierungen, Synonyme und Detailstellen aus Originaldokumenten |
| Webquelle | `config/web_sources.yaml`; Cache unter `data/cache/web_sources/<Klasse>/cache.json` | BM25 über gecrawlte Seiten und verlinkte PDFs | aktuelle amtliche oder öffentliche Informationen |
| Konversations- und Personenkontext | E-Mail-Archiv, Ordnerzusammenfassungen, Persona und Skills | direkter Prompt-Kontext | Gesprächsverlauf, Anrede, Ton und Workflowregeln |

Trainings- und Testdaten des Klassifizierers sind keine fachliche Wissensquelle für den Antworttext. Sie dienen der Zuordnung einer E-Mail zu einer Klasse.

## Reihenfolge und Konflikte

Die technische Abrufreihenfolge lautet:

1. OKF,  
2. Memory-Vektorindex,  
3. Web-Cache.  

Alle erfolgreichen Treffer werden kombiniert. Die Abrufreihenfolge ist **kein Autoritätsrang**. Bei widersprüchlichen fachlichen Angaben weist der Prompt folgende Priorität an:

1. aktuelle amtliche Webquelle,  
2. OKF-Artefakt,  
3. ursprünglicher Memory-Chunk.  

Diese Regel setzt voraus, dass in `web_sources.yaml` tatsächlich eine vertrauenswürdige amtliche Quelle konfiguriert ist. Antwortentwürfe bleiben prüfpflichtig.

## Konfiguration

### Memory und OKF

```yaml
# config/classifier_memory_paths.yaml
class_paths:
  PAV_Divers: "D:/TH_Koeln/PAV/Memory"
  PAV_Anerkennung: "D:/TH_Koeln/PAV/okf"
```

Beide Schreibweisen bezeichnen dieselbe Wissenssammlung. Aus `.../Memory` wird das Ziel `.../okf` abgeleitet; aus `.../okf` wird die Quelle `.../Memory` abgeleitet. Mehrere Klassen dürfen dieselben Ordner nutzen.

Der Vektorindex wird mit folgendem Befehl erzeugt:

```bash
mcp-uni memory update
```

### Webquellen

```yaml
# config/web_sources.yaml
PAV_Divers:
  url: "https://recht.nrw.de/taxonomy/term/31126"
  name: "Hochschulgesetz NRW"
```

Beim ersten Abruf wird die Seite einschließlich einer begrenzten Zahl von Unterseiten und PDFs gecrawlt. Danach wird standardmäßig der lokale Cache verwendet.

## OKF-Modell und Datenschutz

Die OKF-Erzeugung verwendet standardmäßig den **Cloud-Provider KI Connect** mit dem Modell `openai-gpt-5.6-sol` (GPT-5.6 Sol). Dabei werden die vollständigen Inhalte der verarbeiteten Memory-Dokumente zur Wissensextraktion an KI Connect übertragen. Legen Sie daher nur Dokumente im Memory-Ordner ab, deren Cloud-Verarbeitung zulässig ist. Personenbezogene, private, geheime oder anderweitig vertrauliche Inhalte dürfen ohne passende Rechtsgrundlage und Freigabe nicht mit dieser Standardeinstellung verarbeitet werden.

Provider, Modell und eine optionale Serveradresse werden zentral in `config/models.yaml` konfiguriert:

```yaml
okf:
  provider: "kiconnect"
  model: "openai-gpt-5.6-sol"
  base_url: null
```

Für rein lokale Verarbeitung kann auf Ollama umgestellt werden:

```yaml
okf:
  provider: "ollama"
  model: "gemma4:e2b"
  base_url: "http://localhost:11434"
```

Der integrierte Watchdog und das manuelle Erzeugungsskript verwenden beide diesen `okf`-Abschnitt. Umgebungsvariablen können die YAML-Werte für einen einzelnen manuellen Lauf überschreiben:

```powershell
$env:OKF_API_CHOICE = "ollama"
$env:OKF_LLM = "gemma4:e2b"
$env:OKF_OLLAMA_HOST = "http://localhost:11434"
python packages/okf/src/okf/scripts/create_okf_from_memory.py
```

Der Wert `generated_by` in OKF-Artefakten dokumentiert das verwendete Modell, nicht zwingend dessen Betriebsort. Ob eine Verarbeitung lokal oder in der Cloud erfolgt, ergibt sich verbindlich aus `okf.provider`.

## Warum Vektorindex und OKF behalten?

- Der Vektorindex bewahrt Detailpassagen und findet semantisch ähnliche Formulierungen.  
- OKF verdichtet Wissen in nachvollziehbare Definitionen, Konzepte und Tabellen.  
- OKF-Erzeugung kann Informationen auslassen oder durch das Extraktions-LLM fehlerhaft strukturieren.  
- Ausschließlich OKF zu verwenden würde deshalb die Abdeckung der Originalquellen reduzieren.  

Empfehlung: beide lokalen Quellen verwenden. Für kleine, klar strukturierte Regelwerke kann OKF den wichtigsten Kontext liefern; bei umfangreichen oder heterogenen Dokumenten bleibt der Vektorindex besonders wertvoll.

## Watchdog

```bash
mcp-uni watch
```

Für eine lokale Live-Ansicht der Warteschlange, der aktuellen Aufgabe und der persistent indexierten Memory-Chunks starten Sie den Watchdog mit NiceGUI:

```bash
mcp-uni watch --gui
```

Die Oberfläche ist standardmäßig unter `http://127.0.0.1:8088` erreichbar. Mit `--host`, `--port` und `--no-open-browser` lassen sich Bind-Adresse, Port und automatisches Öffnen des Browsers steuern. Sie zeigt rekursive Zusammenfassungsaufgaben, Memory-Indexierungen und OKF-Neuerzeugungen. Für seit dem Start verarbeitete Memory-Dateien zeigt sie genau die Chunks, die unter `data/memory/<Indexname>/` in Qdrant und BM25 gespeichert wurden, einschließlich Modell, Chunkgröße, Overlap, Zielindex und Status. Die GUI erzeugt keine separaten Vorschau-Chunks.

Der Watchdog überwacht alle eindeutigen Memory-Ordner aus `classifier_memory_paths.yaml`. Neue und geänderte unterstützte Dateien ersetzen ihre bisherigen Chunks im klassenspezifischen Memory-Index; Löschungen entfernen sie. Bei PDF-Änderungen wird zusätzlich nach einer kurzen Debounce-Zeit das betroffene OKF-Bundle vollständig neu erzeugt. Eine vollständige OKF-Neuerzeugung ist beabsichtigt, weil die aktuelle OKF-Pipeline keine verlässliche inkrementelle Löschung und Aktualisierung einzelner Artefakte unterstützt.

Beim Start meldet der Watchdog grob die Anzahl der überwachten Ordner, Memory-Ordner und bereits vorhandenen OKF-Bundles. Weitere Meldungen zeigen erkannte Änderungen, Start, Erfolg oder Fehler einer Aktualisierung.

Beim ersten Start werden außerdem fehlende OKF-Bundles automatisch vorgemerkt, wenn ein konfigurierter `Memory`-Ordner mindestens eine PDF enthält und `okf/index.md` noch nicht existiert. Die Erzeugung erfolgt nach der normalen Debounce-Zeit.

!!! note "Derzeitige Dateitypen"
    OKF verarbeitet derzeit PDF-Dateien. Andere von der Vektorsuche unterstützte Memory-Dateitypen erzeugen noch keine OKF-Artefakte.
