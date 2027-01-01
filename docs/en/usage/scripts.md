# Helper Scripts

The system contains various useful scripts to assist with data preparation, migration, and database management.

---

## Directory Cleanup & Filesystem

### Remove Empty Folders
Recursively deletes all empty folders in a target directory.
```bash
python scripts/remove_empty_folders.py /path/to/data
```

### Flatten Directory
Flattens a folder structure by moving all files to the root directory (including automatic name collision checking).
```bash
python scripts/flatten_directory.py /path/to/data
```

---

## Email Management & Classification

### Email Quick Search (GUI)
Gradio interface for fast full-text searching across all archived emails.
```bash
python scripts/email_search_gui.py
```

### Email Search by Email Class (GUI)
Gradio interface for targeted searching of exchanged email addresses and emails per email class, including profile display and generation.
```bash
python scripts/email_class_gui.py
```

### Email & Appointment Center (NiceGUI)
The central work center combines the weekly calendar, TODOs, local message drafts,
cluster/tag navigation, a file tree, and the complete email workflow:

```bash
python scripts/email_class_gui_nicegui.py
```

The **“Folders & Files”** tab uses a two-column layout. The left column contains the file
tree; `*_summary.md` files are not shown as separate files. Selecting a folder displays its
complete folder summary in the right column. A preview of the first 100 characters is also
available as a tooltip on the folder name. Search covers the contents of these summaries in
addition to file and folder names.

Modern NiceGUI interface for email classes, quick search, and the **“Weekly Appointments & Profile”** tab. The appointment tab can switch between profiles when multiple people are invited, determines the matching email class from the appointment title (direct class name, trained classifier, local Ollama fallback), shows the class folder with a clickable top-level folder structure, and displays the matched person's `.emails_summary.md` in an enlarged view. See [Appointment Management](appointment-management.md) for details.
```bash
python scripts/email_class_gui_nicegui.py --legacy
```

The class-based view also considers manually confirmed secondary labels from `data/email_label_manifest.json`. These results physically remain in their primary class folder and are marked as **Secondary label** in the email tables. Secondary labels are maintained in the classifier analysis and in the second tab of the NiceGUI email-processing workflow; see [Training & Evaluation](../packages/email-classifier/training.md#manual-secondary-labels-in-preparation-for-multilabel-training) for details.

The **Select email class** dropdown uses the class labels of the currently loaded classifier. Historical classes that only remain in an older search index or archive-path configuration are therefore no longer offered. The currently configured archive classes are used only as a fallback when no classifier can be loaded.

### Fix Email Folder Structure
Migrates emails to the standard structure: `Semester/Lastname/Inbox|SentItems/`. This is particularly important for correct assignment within the system.
```bash
python scripts/fix_email_folders.py data/classifier_paths.yaml
```

**Options:**  
- `--dry-run`: Shows only detected errors without fixing them.  
- `--verify`: Recursively checks all emails in all subfolders for correct semester, name, and folder assignment.  

### Restructure Classifier Data
Restructures the classifier's training and test data to prepare it for training.
```bash
python scripts/restructure_classifier_data.py
```

### Replenish Datasets {#replenish-datasets}
Replenishes training and test data with older emails from the configured original directories if a minimum count is not met. This script is especially important before training the email classifier, because it can top up underrepresented class folders (`Inbox` and `SentItems`).

```bash
python scripts/replenish_datasets.py -n 100 --min-age-days 180
```

**What exactly happens?**

- The script reads the class source folders from `config/classifier_paths.yaml` (`class_paths`).  
- The training and test target folders come from `config/train_test_folders.yaml` (`train_path`, `test_path`).  
- For each class, the `Inbox` and `SentItems` subfolders in the training and test datasets are checked.  
- If a target folder contains fewer than `-n` emails, the script recursively searches the matching source directories for same-named `Inbox` or `SentItems` folders.  
- Only `.msg` and `.eml` files are moved, and only if their email date can be read successfully and is older than the minimum number of days configured with `--min-age-days`.  
- After moving files, the script cleans up empty source folders if they only contain summary files such as `.emails_summary.md`, `.Inbox_summary.md`, or `.SentItems_summary.md`.  

**Email age:**

An email is considered old enough if its extracted email date is more than the number of days configured with `--min-age-days` in the past. By default, the script uses **180 days**. The `-n` argument still only controls the desired minimum number of emails per target folder.

**Options:**

- `-n`: Minimum number of emails per `Inbox` or `SentItems` folder. Default: `100`.  
- `--min-age-days`: Minimum age of emails to move, in days. Default: `180`.  
- `--config-paths`: Path to `classifier_paths.yaml`. Default: `config/classifier_paths.yaml`.  
- `--config-folders`: Path to `train_test_folders.yaml`. Default: `config/train_test_folders.yaml`.  

**Note:** The script moves files from the source folders into the training and test folders; it does not copy them.

### Summarize Classes (Data Augmentation)
Analyzes training folders and creates LLM summaries for classes with limited data (<= 50 emails). These summaries include topics, style, and personnel identified from `th_personal.db`.
```bash
python scripts/summarize_classes.py
```

### Generate Synthetic Emails
Generates artificial emails based on the previously created class summaries to increase the size of the training dataset.
```bash
python scripts/generate_synthetic_emails.py
```

---

## Knowledge Graph & Personnel Database

These scripts have been refactored into the standalone `th_personal_graph` package and are invoked as executable modules.

- **TH Personnel Crawler (`python -m th_personal_graph.scripts.crawl_th_koeln_persons`):**  
  Crawls the TH Köln directory for contact details, faculties, and institutes.  
- **MOCOGI Data Extraction (`python -m th_personal_graph.scripts.extract_mocogi_data`):**  
  Extracts module information (coordinators, examiners) from the MOCOGI API and links them in the graph.  
- **Visualize Knowledge Graph (`python -m th_personal_graph.scripts.visualize_knowledge_graph`):**  
  Generates an interactive HTML visualization of the personnel database.

Detailed information on the usage and parameters of these scripts can be found on the **[Personnel Database & Person Profiles](profiles.md)** page as well as in the **[TH Personal Graph Package Documentation](../packages/th-personal-graph/index.md)**.

---

## Knowledge Base & Memory

### Index Memory (Crawler)
Indexes documents from the paths defined in the configuration into the vector database.
```bash
mcp-uni memory update
```
Or directly via the script:
```bash
python scripts/index_memory.py
```

### Summarize Lecture Slides
Searches for PDFs in a folder and generates compact Markdown summaries. Skips files that have already been processed.
```bash
python scripts/summarize_lectures.py /path/to/lectures
```

### Build Document Knowledge Graph
Builds the knowledge graph from extracted email summaries and other sources in `university.db`.
```bash
python scripts/build_knowledge_graph.py
```

### Visualize OKF bundles
Visualizes all configured `okf` directories that exist alongside a `Memory` directory as interactive HTML pages. The files are stored in `data/okf/`. On the first run, the official `reference-agent` is installed from the [OKF repository](https://github.com/open-knowledge-format/open-knowledge-format#visualize).
```text
visualize_all_okf.bat
```

---

## Appointments, Colloquia & Analytics

### Create Colloquium Configuration
Creates JSON configuration files for the `colloquium-protocol-creator`.
```bash
python scripts/create_colloquium_config.py "Candidate Name" --date "2023-10-27" --time "10:00" --location-type campus --room "R3.14"
```

### Visualize Embeddings
Creates a 2D visualization of email embeddings using t-SNE to analyze the separability of classes.
```bash
python scripts/visualize_embeddings.py
```
