# Training & Evaluierung

Dieser Abschnitt beschreibt, wie Modelle trainiert, validiert und getestet werden.

## Manuelle Zweitlabels als Vorbereitung auf Multilabel-Training

Der Klassifikator bleibt vorerst ein Single-Label-Klassifikator. In den aktiven NiceGUI-Oberflächen können Sie einer fachlich gemischten E-Mail jedoch ein optionales Zweitlabel geben. Die Originaldatei bleibt ausschließlich im Ordner der Hauptklasse; die bestätigte zweite Zugehörigkeit wird im zentralen Manifest `data/email_label_manifest.json` gespeichert.

Das Manifest identifiziert eine E-Mail über einen SHA-256-Hash ihres unveränderten Dateinamens. Der Verzeichnispfad fließt nicht in die ID ein. Dadurch bleibt die Annotation erhalten, wenn die E-Mail zwischen Quellarchiv, Trainingsdatensatz und Testdatensatz verschoben wird. Dateinamen müssen deshalb dauerhaft eindeutig und unverändert bleiben.

Zweitlabels können in zwei Arbeitsabläufen erfasst werden:

- `classifier_analysis_gui.bat`: Wählen Sie eine E-Mail aus und verwenden Sie **Zweitlabel festlegen**. Das vom Klassifikator vorhergesagte Label ist vorausgewählt, sofern es sich von der Hauptklasse unterscheidet; das Label kann dort geändert oder wieder entfernt werden. Mit **Im Explorer öffnen** können Sie die ausgewählte Datei außerdem direkt im Dateimanager anzeigen.  
- `process_sorted_mails.bat`: Im zweiten Tab **Detail & Verarbeitung** steht pro E-Mail das Feld **Optionales Zweitlabel** zur Verfügung. Gespeichert wird die Annotation erst nach erfolgreicher Archivierung.  

Die klassenbasierte NiceGUI aus `email_class_nice_gui.bat` berücksichtigt sowohl die physische Hauptklasse als auch das Zweitlabel. Manifestbasierte Treffer werden in der Spalte **Zuordnung** als **Zweitlabel** gekennzeichnet. Dadurch erscheint eine Mail mit Hauptklasse `BachelorThesis` und Zweitlabel `PraxisProjekt` in beiden Klassenansichten, obwohl nur eine physische Datei existiert.

Bei manifestbasierten Treffern sind `primary_label`, `direction` und `last_known_path` maßgeblich. Dadurch kann die GUI die physische Datei auch dann öffnen und anzeigen, wenn der Suchindex nach einer früheren Klassen- oder Pfadänderung noch einen veralteten Pfad enthält. Der Manifestpfad wird nur übernommen, wenn die dort angegebene Datei existiert.

Der E-Mail-Suchindex gleicht bei interaktiven Zugriffen alle konfigurierten Archiv-, Trainings- und Testpfade mit dem Dateisystem ab. Ist ein indexierter Pfad verschwunden, wird die E-Mail anhand ihres unveränderten Dateinamens gesucht. Bei genau einer Fundstelle werden Pfad, Hauptklasse und Richtung ohne erneutes Parsen der Mail korrigiert. Bei mehreren gleichnamigen Dateien wird nur ein passender Manifestpfad automatisch übernommen; andernfalls wird wegen der Mehrdeutigkeit nicht geraten. Klassenänderungen und Train/Test-Verschiebungen in der Klassifikatoranalyse aktualisieren den Suchcache zusätzlich unmittelbar.

Der Manifestpfad ist in `config/user.yaml` konfigurierbar und kann per Umgebungsvariable überschrieben werden:

```yaml
email_label_manifest_path: "data/email_label_manifest.json"
```

```powershell
$env:MCP_UNIVERSITY_EMAIL_LABEL_MANIFEST_PATH = "D:\Daten\email_label_manifest.json"
```

Das Manifest ist die manuell bestätigte Datenbasis für eine spätere Multilabel-Umstellung. Es verändert weder das aktuelle Training noch die Vorhersagen des Single-Label-Modells.

Die Analysetabelle zeigt ein vorhandenes Zweitlabel direkt hinter der Spalte **Vorhergesagt** an. Für E-Mails ohne manuelles Zweitlabel bleibt die Zelle leer; Änderungen über **Zweitlabel festlegen** werden unmittelbar in der Tabelle sichtbar.

## Modell trainieren (`train.py`)

Das Training erwartet eine Ordnerstruktur, in der Unterordner die Klassen repräsentieren. Innerhalb dieser Klassenordner sollten `Inbox` und `SentItems` liegen.

Wenn Klassenordner vor dem Training zu wenige Beispiele enthalten, kann `scripts/replenish_datasets.py` die Trainings- und Testordner aus den konfigurierten Original-E-Mail-Ordnern auffüllen. Das Skript verschiebt nur E-Mails, deren extrahiertes E-Mail-Datum älter als die mit `--min-age-days` konfigurierte Mindestanzahl an Tagen ist; standardmäßig sind dies 180 Tage. Details stehen in der [Skript-Referenz](../../reference/scripts.md#replenish-datasets-script).

**Befehl:**
```bash
python -m email_classifier.scripts.train /pfad/zu/trainingsdaten --mode combined --method xgboost
```

### Parameter:  
- `--mode`: `tfidf`, `embedding` oder `combined` (Standard: `combined`).  
- `--method`: `xgboost`, `randomforest` oder `transformer`.  
- `--model-path`: Optionaler Pfad zum Speichern des Modells.  
- `--epochs`: Anzahl der Epochen; Standard sind 20 für Ollama-Embeddings und 3 für Hugging-Face-Transformer.  
- `--learning-rate`: Lernrate; Standard sind `1e-3` beziehungsweise `2e-5`.  
- `--lr-scheduler`: Learning-Rate-Scheduler für das Transformer-Training: `none`, `step`, `cosine` oder `plateau` (Standard: `none`).  
- `--dropout-rate`: Dropout-Wahrscheinlichkeit zwischen `0` (inklusive) und `1` (exklusive).  
- `--early-stopping`: Aktiviert Early Stopping anhand des Validierungsverlusts.  
- `--early-stopping-patience`: Erlaubte Epochen ohne Verbesserung (Standard: 3).  
- `--early-stopping-min-delta`: Minimale Verlustverbesserung, die als Fortschritt zählt.  

Unter Windows reicht `train_classifier.bat` alle zusätzlichen Argumente weiter:

```bat
train_classifier.bat --epochs 30 --learning-rate 0.0005 --lr-scheduler cosine --dropout-rate 0.2 --early-stopping --early-stopping-patience 4
```

Die Batch-Datei bleibt lokal und wird nicht versioniert. Dieselbe Scheduler-Auswahl steht beim direkten Python-Aufruf zur Verfügung:

```bash
python -m email_classifier.scripts.train /pfad/zu/trainingsdaten --method transformer --epochs 30 --learning-rate 0.0005 --lr-scheduler cosine
```

### Learning-Rate-Scheduler

Scheduler passen die Lernrate nach jeder Epoche automatisch an. Sie werden sowohl beim Transformer-Fine-Tuning als auch beim Training des Klassifikationskopfs auf Ollama-Embeddings angewendet. Die jeweils neue Lernrate wird protokolliert.

| Wert | Verhalten | Geeignet für |
| --- | --- | --- |
| `none` | Behält die konfigurierte Lernrate über alle Epochen bei. | Rückwärtskompatibles Standardverhalten und kurze Vergleichsläufe. |
| `step` | Senkt die Lernrate nach jeweils ungefähr einem Drittel der geplanten Epochen um den Faktor `0.1`. | Training mit klaren, stufenweisen Verfeinerungsphasen. |
| `cosine` | Verringert die Lernrate über die gesamte Trainingsdauer gemäß einer Kosinuskurve. | Gleichmäßiges Fine-Tuning mit vorher bekannter Epochenzahl. |
| `plateau` | Halbiert die Lernrate, wenn sich der Validierungsverlust eine Epoche lang nicht verbessert. | Läufe, bei denen die Anpassung vom tatsächlichen Validierungsverlauf abhängen soll. |

`plateau` wertet den mittleren Validierungsverlust aus; `step` und `cosine` werden einmal am Ende jeder Epoche aktualisiert. Die Scheduler sind nur für `--method transformer` relevant. Für `xgboost` und `randomforest` bleibt das bestehende Training unverändert.

#### Wichtiger Hinweis zum Transformer-Modell:
Neben den klassischen Machine-Learning-Methoden (`xgboost`, `randomforest`) wird auch die Methode `transformer` unterstützt, die eine PyTorch-basierte feingetunte Transformer-Architektur trainiert. Details zu Aufbau, Datenfluss und Funktionsweise dieses Deep-Learning-Klassifikators finden Sie in der Dokumentation zur [Neuronalen Netzarchitektur](nn_architecture.md).

Das Training erstellt automatisch Diagramme zur Confusion Matrix und zum Trainingsverlauf (bei Transformer).

---

## Modell evaluieren (`evaluate.py`)

Berechnet detaillierte Metriken (Accuracy, Precision, Recall, F1) für ein existierendes Modell auf einem Testdatensatz.

**Befehl:**
```bash
python -m email_classifier.scripts.evaluate /pfad/zu/testdaten --mode combined
```

**Ergebnis:**  
- Konsolenausgabe des `classification_report`.  
- Ausgabe der fünf Klassen mit dem kleinsten F1-Wert.  
- Generierung einer Heatmap der Confusion Matrix als PNG.  
- Speicherung der Metriken in `test_metrics.md`.  

Bei Ollama-Embedding-Modellen nutzt die Evaluierung denselben persistenten Test-Cache wie die NiceGUI-Analyse. Ist der Cache noch nicht vorhanden, wird er beim Aufruf von `test_classifier.bat` erzeugt. Bei späteren Tests werden vorhandene Embeddings wiederverwendet und nur fehlende oder veränderte Texte neu berechnet.

## Feature-Modellierung (Merkmalsextraktion)

Der `EmailClassifier` unterstützt drei verschiedene Modi für die Merkmalsextraktion.

**Wichtiger Hinweis zur Merkmalsextraktion:**
Die im Folgenden beschriebenen Feature-Modellierungs- und Extraktionsschritte werden **ausschließlich für die klassischen ML-Modelle** (XGBoost und Random Forest) benötigt. Beim **Transformer-Modell** (`--method transformer`) wird der strukturierte Text direkt tokenisiert und dem neuronalen Netz übergeben; eine vorherige explizite Featureberechnung (wie TF-IDF oder separate Satz-Embeddings) entfällt hierbei.

1.  **TF-IDF (`tfidf`)**:  
    - **Funktionsweise:** Verwendet die Term Frequency-Inverse Document Frequency. Es werden Worthäufigkeiten gezählt und gewichtet.  
    - **Vorteile:** Schnell, gut interpretierbar, effektiv bei klar definierten Fachbegriffen.  
    - **Nachteile:** Ignoriert Wortreihenfolge und Semantik.  

2.  **Embeddings (`embedding`)**:  
    - **Funktionsweise:** Verwendet `Sentence-Transformers` (`BAAI/bge-m3`), um den Text in einen hochdimensionalen Vektorraum zu projizieren.  
    - **Vorteile:** Erfasst die semantische Bedeutung und Synonyme.  
    - **Nachteile:** Rechenintensiver, schwerer interpretierbar.  

3.  **Kombiniert (`combined`)**:  
    - **Funktionsweise:** Konkateniert die TF-IDF-Vektoren mit den Embedding-Vektoren.  
    - **Vorteile:** Kombiniert Präzision von Schlüsselwörtern mit tiefem semantischen Verständnis. Meist höchste Genauigkeit.  

### Modell-Benennung
Beim Training wird die gewählte Methode und der Modus automatisch an den Dateinamen angehängt (z.B. `email_classifier_transformer.pkl`), um eine Verwechslung der Modelle zu vermeiden.
