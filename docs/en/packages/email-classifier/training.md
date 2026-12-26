# Training & Evaluation

This section describes how models are trained, validated, and tested.

## Manual Secondary Labels in Preparation for Multilabel Training

The classifier remains a single-label classifier for now. In the active NiceGUI interfaces, however, you can assign an optional secondary label to an email that covers two subjects. The original file remains exclusively in the primary class folder; the confirmed second association is stored in the central `data/email_label_manifest.json` manifest.

The manifest identifies an email using a SHA-256 hash of its unchanged file name. The directory path is not part of the ID. The annotation therefore remains valid when an email is moved between the source archive, training dataset, and test dataset. File names must consequently remain unique and unchanged.

Secondary labels can be captured in two workflows:

- `classifier_analysis_gui.bat`: Select an email and use **Set secondary label**. The classifier's predicted label is preselected when it differs from the primary class; the label can be changed or removed there. **Open in Explorer** also reveals the selected file directly in the file manager.  
- `process_sorted_mails.bat`: The second **Detail & Processing** tab provides an **Optional secondary label** field for every email. The annotation is stored only after successful archiving.  

The class-based NiceGUI started by `email_class_nice_gui.bat` considers both the physical primary class and the secondary label. Manifest-based results are marked as **Secondary label** in the **Assignment** column. An email with primary class `BachelorThesis` and secondary label `PraxisProjekt` therefore appears in both class views although only one physical file exists.

For manifest-based results, `primary_label`, `direction`, and `last_known_path` are authoritative. This allows the GUI to open and display the physical file even when the search index still contains an outdated path after an earlier class or location change. The manifest path is used only when the referenced file exists.

On interactive access, the email search index reconciles all configured archive, training, and test paths with the file system. If an indexed path has disappeared, the email is located by its unchanged file name. With exactly one match, its path, primary class, and direction are corrected without parsing the email again. When several files share the same name, only a matching manifest path is accepted automatically; otherwise the system does not guess. Class changes and train/test moves in the classifier analysis additionally update the search cache immediately.

The manifest path can be configured in `config/user.yaml` and overridden through an environment variable:

```yaml
email_label_manifest_path: "data/email_label_manifest.json"
```

```powershell
$env:MCP_UNIVERSITY_EMAIL_LABEL_MANIFEST_PATH = "D:\Data\email_label_manifest.json"
```

The manifest is the manually confirmed data source for a future multilabel migration. It does not change the current training process or the predictions of the single-label model.

The analysis table displays an existing secondary label immediately after the **Predicted** column. The cell remains empty for emails without a manual secondary label; changes made through **Set secondary label** appear in the table immediately.

## Train Model (`train.py`)

Training expects a folder structure where subfolders represent classes. Within these class folders, there should be `Inbox` and `SentItems`.

If class folders contain too few examples before training, `scripts/replenish_datasets.py` can top up the training and test folders from the configured original email folders. The script only moves emails whose extracted email date is older than the minimum number of days configured with `--min-age-days`; by default this is 180 days. Details are available in the [script reference](../../reference/scripts.md#replenish-datasets-script).

**Command:**
```bash
python -m email_classifier.scripts.train /path/to/train_data --mode combined --method xgboost
```

### Parameters:  
- `--mode`: `tfidf`, `embedding`, or `combined` (Default: `combined`).  
- `--method`: `xgboost`, `randomforest`, or `transformer`.  
- `--model-path`: Optional path to save the model.  
- `--epochs`: Number of epochs; defaults to 20 for Ollama embeddings and 3 for Hugging Face transformers.  
- `--learning-rate`: Learning rate; defaults to `1e-3` and `2e-5`, respectively.  
- `--lr-scheduler`: Learning-rate scheduler for Transformer training: `none`, `step`, `cosine`, or `plateau` (default: `none`).  
- `--dropout-rate`: Dropout probability from `0` (inclusive) to `1` (exclusive).  
- `--early-stopping`: Enables early stopping based on validation loss.  
- `--early-stopping-patience`: Allowed epochs without improvement (default: 3).  
- `--early-stopping-min-delta`: Minimum loss improvement that counts as progress.  

On Windows, `train_classifier.bat` forwards all additional arguments:

```bat
train_classifier.bat --epochs 30 --learning-rate 0.0005 --lr-scheduler cosine --dropout-rate 0.2 --early-stopping --early-stopping-patience 4
```

The batch file remains local and is not versioned. The same scheduler selection is available when invoking Python directly:

```bash
python -m email_classifier.scripts.train /path/to/train_data --method transformer --epochs 30 --learning-rate 0.0005 --lr-scheduler cosine
```

### Learning-Rate Schedulers

Schedulers automatically adjust the learning rate after each epoch. They are applied both when fine-tuning a Transformer and when training the classification head on Ollama embeddings. Each updated learning rate is written to the log.

| Value | Behavior | Suitable for |
| --- | --- | --- |
| `none` | Keeps the configured learning rate for all epochs. | Backward-compatible default behavior and short comparison runs. |
| `step` | Reduces the learning rate by a factor of `0.1` after approximately each third of the planned epochs. | Training with distinct, stepwise refinement phases. |
| `cosine` | Decreases the learning rate across the entire training run according to a cosine curve. | Smooth fine-tuning with a known number of epochs. |
| `plateau` | Halves the learning rate when validation loss has not improved for one epoch. | Runs where adjustment should depend on actual validation progress. |

`plateau` evaluates the mean validation loss; `step` and `cosine` are updated once at the end of each epoch. The schedulers are relevant only to `--method transformer`. Existing training behavior remains unchanged for `xgboost` and `randomforest`.

#### Important Note on the Transformer Model:
In addition to classical machine learning methods (`xgboost`, `randomforest`), the training script also supports the `transformer` method. This trains a PyTorch-based, fine-tuned Transformer model. For detailed information regarding its design, data flow, and operation, please refer to the [Neural Network Architecture](nn_architecture.md) documentation.

Training automatically creates diagrams for the confusion matrix and training progress (for Transformer).

---

## Evaluate Model (`evaluate.py`)

Calculates detailed metrics (accuracy, precision, recall, f1) for an existing model on a test dataset.

**Command:**
```bash
python -m email_classifier.scripts.evaluate /path/to/test_data --mode combined
```

**Result:**  
- Console output of the `classification_report`.  
- Output of the five classes with the lowest F1 score.  
- Generation of a heatmap of the confusion matrix as PNG.  
- Storage of metrics in `test_metrics.md`.  

For Ollama embedding models, evaluation uses the same persistent test cache as the NiceGUI analysis. If the cache does not exist yet, running `test_classifier.bat` creates it. Subsequent tests reuse existing embeddings and calculate only missing or changed texts.

## Feature Modeling (Feature Extraction)

The `EmailClassifier` supports three different modes for feature extraction.

**Important Note on Feature Extraction:**
The feature modeling and extraction steps described below are **exclusively required for classical machine learning models** (XGBoost and Random Forest). For the **Transformer model** (`--method transformer`), the structured text is tokenized directly and fed into the neural network; there is no prior explicit feature calculation step (such as TF-IDF or separate sentence embeddings).

1.  **TF-IDF (`tfidf`)**:  
    - **Mechanism:** Uses Term Frequency-Inverse Document Frequency. Word frequencies are counted and weighted.  
    - **Advantages:** Fast, well-interpretable, effective with clearly defined technical terms.  
    - **Disadvantages:** Ignores word order and semantics.  

2.  **Embeddings (`embedding`)**:  
    - **Mechanism:** Uses `Sentence-Transformers` (`BAAI/bge-m3`) to project the text into a high-dimensional vector space.  
    - **Advantages:** Captures semantic meaning and synonyms.  
    - **Disadvantages:** More computationally intensive, harder to interpret.  

3.  **Combined (`combined`)**:  
    - **Mechanism:** Concatenates TF-IDF vectors with embedding vectors.  
    - **Advantages:** Combines the precision of keywords with deep semantic understanding. Usually highest accuracy.  

### Model Naming
During training, the chosen method and mode are automatically appended to the file name (e.g., `email_classifier_transformer.pkl`) to avoid confusing models.
