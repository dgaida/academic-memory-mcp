# Training & Evaluierung

Dieser Abschnitt beschreibt, wie Modelle trainiert, validiert und getestet werden.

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
- `--dropout-rate`: Dropout-Wahrscheinlichkeit zwischen `0` (inklusive) und `1` (exklusive).  
- `--early-stopping`: Aktiviert Early Stopping anhand des Validierungsverlusts.  
- `--early-stopping-patience`: Erlaubte Epochen ohne Verbesserung (Standard: 3).  
- `--early-stopping-min-delta`: Minimale Verlustverbesserung, die als Fortschritt zählt.  

Unter Windows reicht `train_classifier.bat` alle zusätzlichen Argumente weiter:

```bat
train_classifier.bat --epochs 30 --learning-rate 0.0005 --dropout-rate 0.2 --early-stopping --early-stopping-patience 4
```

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
