# Konfiguration

Das MCP University Memory System wird über Konfigurationsdateien im Verzeichnis `config/` sowie Umgebungsvariablen gesteuert. Diese Seite dient als zentrale Referenz für alle Einstellungen.

---

## 1. user.yaml
Definiert die persönlichen Daten des Benutzers (meist des Professors oder Institutsleiters). Diese Daten werden für verschiedene Kernfunktionen des Systems genutzt:

- **`name`**: Vollständiger Name des Benutzers (z. B. `"Daniel Gaida"`). Dieser Name wird verwendet für:  
  - Die automatische Erstellung und Platzierung von E-Mail-Signaturen und Grußformeln in Antwort-Entwürfen.  
  - Die Anonymisierung von personenbezogenen Daten, falls Cloud-basierte LLMs verwendet werden.  
- **`email`**: Die **primäre Hochschul-E-Mail-Adresse** (z. B. `"daniel.gaida@th-koeln.de"`). Diese Angabe ist **absolut essenziell**, da das Outlook-Makro und die Backend-Skripte diese Adresse verwenden, um Ihr Outlook-Postfach auf dem System zu lokalisieren, um E-Mails daraus zu exportieren und zu verarbeiten. Ohne die korrekte primäre Adresse kann das Postfach in Outlook nicht identifiziert werden.  
- **`emails`**: Eine Liste all Ihrer E-Mail-Adressen und Aliase (z. B. `["daniel.gaida@th-koeln.de", "daniel.gaida@fh-koeln.de"]`). Das System nutzt diese Liste, um:  
  - Zu erkennen, welche E-Mails von Ihnen selbst gesendet wurden (z. B. im `SentItems`-Ordner).  
  - Eigene gesendete E-Mails von eingehenden E-Mails zu unterscheiden, um Endlosschleifen bei der Verarbeitung zu verhindern.  
  - Sicherzustellen, dass E-Mails an alternative Aliase ebenfalls korrekt Ihrem Profil zugeordnet und verarbeitet werden.  

| Option | Beschreibung | Beispiel |
|---|---|---|
| `name` | Vollständiger Name für Signaturen, Anonymisierung und Vorlagen | `"Daniel Gaida"` |
| `email` | Primäre Hochschul-E-Mail-Adresse (wichtig für die Outlook-Postfach-Erkennung) | `"daniel.gaida@th-koeln.de"` |
| `emails` | Liste aller eigenen E-Mail-Adressen und Aliase (zur Absender-Erkennung) | `["daniel.gaida@th-koeln.de", "prof.gaida@..."]` |

**Beispiel (`config/user.yaml`):**
```yaml
name: "Daniel Gaida"
email: "daniel.gaida@th-koeln.de"
emails:
  - "daniel.gaida@th-koeln.de"
```

### Konfigurierbare Pfade (optional)
Über `user.yaml` lassen sich außerdem Dateisystempfade überschreiben, die zuvor fest im Code standen. Die Standardwerte bleiben unverändert. Jeder Wert kann zusätzlich per Umgebungsvariable `MCP_UNIVERSITY_<NAME>` (z. B. `MCP_UNIVERSITY_PROFILES_DIR`) überschrieben werden; diese hat Vorrang vor `user.yaml`.

| Option | Beschreibung | Standard |
|---|---|---|
| `profiles_dir` | Speicherort der Personen-Steckbriefe | `D:\Steckbriefe` |
| `training_data_dir` | Mail-Trainingsdaten | `D:\TH_Koeln\MailTrainingData` |
| `email_label_manifest_path` | Manifest der manuell bestätigten E-Mail-Zweitlabels | `data/email_label_manifest.json` |
| `manual_reply_inbox_dir` | Zielordner für manuell zu beantwortende Mails | `D:\TH_Koeln\StudentMails2\manuell beantworten` |
| `manual_reply_sent_dir` | Zielordner für manuell beantwortete Mails | `D:\TH_Koeln\StudentMails2\manuell beantwortet` |
| `future_others_dir` | Zukünftige Trainingsdaten der Klasse `Others` | `D:\TH_Koeln\MailTrainingDataFuture\Others` |
| `po_wechsel_pdf` | PDF, das Antworten der Klasse `PO-Wechsel` angehängt wird | `D:\TH_Koeln\PAV\Studierende\PO-Wechsel\InfosPOWechselHärtefall.pdf` |
| `okf_bundle_dir` | Fallback-OKF-Bundle für `PAV_PO-Wechsel` | `D:/PAV/okf` |

---

## 2. folders.yaml
Definiert, welche lokalen Verzeichnisse vom Crawler (`mcp-uni index`) überwacht und indiziert werden sollen.

| Option | Beschreibung | Standard |
|---|---|---|
| `folders` | Liste absoluter Pfade zu den indizierten Dokumenten/Ordnern. | `[]` |
| `exclude_patterns` | Glob-Muster für auszuschließende Dateien/Ordner. | `[.git, node_modules, ...]` |
| `supported_extensions` | Zu verarbeitende Dateiendungen. | `[.pdf, .docx, .md, .txt, .msg, .eml]` |

**Beispiel (`config/folders.yaml`):**
```yaml
folders:
  - "D:/TH_Koeln/Lehre/Module"
  - "D:/TH_Koeln/PAV/Studierende"
exclude_patterns:
  - "**/tmp/*"
  - "**/*.bak"
supported_extensions:
  - ".pdf"
  - ".docx"
  - ".md"
  - ".msg"
```

---

## 3. models.yaml
Konfiguriert das lokale Antwort-LLM, das separate OKF-Extraktionsmodell, Embeddings, Reranking und Kalender-Verhalten.

### LLM (Ollama)
| Option | Beschreibung | Standard |
|---|---|---|
| `model` | Name des verwendeten Ollama-Modells | `gemma4:e2b` |
| `temperature` | Kreativität des Modells (0 = deterministisch) | `0` |
| `base_url` | URL zum lokalen Ollama-Server | `http://localhost:11434` |
| `num_ctx` | Kontextfenster-Größe | `32768` |

### OKF-Extraktion

| Option | Beschreibung | Standard |
|---|---|---|
| `okf.provider` | Provider der OKF-Wissensextraktion (`kiconnect` oder beispielsweise `ollama`) | `kiconnect` |
| `okf.model` | Modellkennung beim ausgewählten Provider | `openai-gpt-5.6-sol` |
| `okf.base_url` | Optionale Serveradresse, insbesondere für lokales Ollama | `null` |

!!! warning "Cloud-Verarbeitung"
    Die Standardeinstellung überträgt vollständige Memory-Dokumentinhalte an KI Connect. Für private, personenbezogene oder geheime Inhalte muss `provider: "ollama"` mit einem lokalen Modell konfiguriert werden.

### Embeddings & Reranker
| Option | Beschreibung | Standard |
|---|---|---|
| `embeddings.model` | HuggingFace Modellname für Text-Vektoren | `BAAI/bge-m3` |
| `embeddings.chunk_size` | Maximale Größe eines Memory-Abschnitts in Tokens | `768` |
| `embeddings.chunk_overlap` | Anzahl der Tokens, die benachbarte Memory-Abschnitte überlappen | `128` |
| `reranker.model` | HuggingFace Modellname für Reranking | `BAAI/bge-reranker-v2-m3` |

`chunk_overlap` muss kleiner als `chunk_size` sein. Änderungen an Modell oder
Chunking wirken sich nur auf neu aufgebaute Indizes aus; bestehende
Memory-Vektorindizes müssen danach neu erstellt werden. Die Werte gelten für
die tokenbasierte Aufteilung durch `scripts/index_memory.py`. Das davon
unabhängige Zeichen-Chunking des PDF-Watchdogs verwendet eigene Grenzwerte.

### Kalender (Calendar)
| Option | Beschreibung | Standard |
|---|---|---|
| `send_invitations_automatically` | Bestimmt, ob Kalendereinladungen sofort an den Studenten gesendet werden (`true`) oder nur als Entwurf in Outlook gespeichert werden (`false`). | `false` |

**Beispiel (`config/models.yaml`):**
```yaml
llm:
  model: "gemma4:e2b"
  temperature: 0
  base_url: "http://localhost:11434"
  num_ctx: 32768

okf:
  provider: "kiconnect"
  model: "openai-gpt-5.6-sol"
  base_url: null

embeddings:
  model: "BAAI/bge-m3"
  chunk_size: 768
  chunk_overlap: 128

reranker:
  model: "BAAI/bge-reranker-v2-m3"

calendar:
  send_invitations_automatically: false
```

---

## 4. classifier_paths.yaml
Ordnet den E-Mail-Klassen (Kategorien aus dem ML-Klassifikator) die jeweiligen physischen Zielpfade auf der Festplatte zu, in die E-Mails einsortiert/archiviert werden sollen.

**Beispiel (`config/classifier_paths.yaml`):**
```yaml
class_paths:
  BachelorThesis: "D:/TH_Koeln/PAV/Studierende/Bachelorarbeit"
  MasterThesis: "D:/TH_Koeln/PAV/Studierende/Masterarbeit"
  PraxisProjekt: "D:/TH_Koeln/PAV/Studierende/Praxisprojekt"
  InformatikProjekt: "D:/TH_Koeln/PAV/Studierende/Informatikprojekt"
  WASP: "D:/TH_Koeln/PAV/Studierende/WASP"
  Other: "D:/TH_Koeln/PAV/Studierende/OtherMails"
```

---

## 5. train_test_folders.yaml
Konfiguriert die Quellordner für das Training und die Evaluierung des E-Mail-Klassifizierers.

**Beispiel (`config/train_test_folders.yaml`):**
```yaml
train_path: "data/classifier/train"
test_path: "data/classifier/test"
```

---

## 6. ontology.yaml
Definiert das Schema des semantischen Wissensgraphen (Knotentypen, Beziehungstypen und Kantenprioritäten). Dies steuert, wie Alias-Namen gelernt und Edge-Konflikte (z.B. Überschreiben einer "angefragt" Beziehung durch eine "schreibt" Beziehung) aufgelöst werden.

*   `node_types`: Gültige Entitätstypen (z.B. Studierende, Modul, Fakultät).  
*   `edge_types`: Gültige Beziehungstypen (z.B. schreibt Bachelorarbeit, ist Erstprüfer).  
*   `edge_priorities`: Definiert die Priorität von Kanten, sodass höherwertige Beziehungen (z.B. "hat Bachelorarbeit abgeschlossen") geringerwertige Vorgängerbeziehungen ("schreibt Bachelorarbeit") im Graphen automatisch überschreiben oder ersetzen dürfen.  

---

## 7. secrets.env und .env (Umgebungsvariablen)
Einige sensible Einstellungen und System-Schalter werden über Umgebungsvariablen gesteuert, die im Hauptverzeichnis in einer `.env` oder `secrets.env` Datei abgelegt werden können:

| Variable | Beschreibung | Beispiel |
|---|---|---|
| `HF_TOKEN` | Hugging Face Access Token für den Zugriff auf private Modelle oder zur Erhöhung von Ratelimits | `hf_xyz...` |
| `DEBUG` | Aktiviert detailliertes Logging (True/False) | `True` |
| `CONFIG_DIR` | Ändert den Pfad zum Konfigurationsverzeichnis | `./config` |

---

## Zurück zur Einrichtung
Zurück zur Installationsanleitung gelangen Sie auf der Seite **[Einrichtung der Software](setup.md)**.
