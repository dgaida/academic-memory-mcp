# Script Reference

This page summarizes central helper scripts. Details may vary depending on your local configuration; if needed, use the respective `--help` output or the linked manual pages.

## Overview

| Script | Purpose | Typical command |
|---|---|---|
| `scripts/process_sorted_emails.py` | start NiceGUI for classification, archiving, drafts, and the live process graph | `python scripts/process_sorted_emails.py` |
| `scripts/academic_memory_dashboard.py` | start the central work center for weekly overview, message drafts, clusters, tags, files, and workflow | `python scripts/academic_memory_dashboard.py` |
| `scripts/email_search_gui.py` | quick local email search with a Gradio interface | `python scripts/email_search_gui.py` |
| `scripts/generate_email_class_gui_nicegui.py` | generate synthetic emails for an email class as Outlook MSG files | `python scripts/generate_email_class_gui_nicegui.py` |
| `scripts/replenish_datasets.py` | top up training and test datasets with older emails from class source folders | `python scripts/replenish_datasets.py -n 100 --min-age-days 180` |
| `scripts/crawl_th_koeln_persons.py` | fetch TH Köln personnel data and responsibilities | `python scripts/crawl_th_koeln_persons.py --list-faculties` |

## `scripts/process_sorted_emails.py`

Central script for the email processing workflow.

```bash
python scripts/process_sorted_emails.py
```

The NiceGUI includes an interactive process graph. Clicking nodes and edges reveals their runtime data; current and previous runs are loaded from `data/process_traces/`.

Typical tasks:

- display classified emails.  
- generate or review draft replies.  
- save attachments.  
- execute archiving actions.  
- prepare appointments or tasks in the context of final submissions.  

See also: [Email workflow](../usage/email-workflow.md).

## `scripts/email_search_gui.py`

Starts a Gradio interface for quick search in archived emails.

```bash
python scripts/email_search_gui.py
```

Typical tasks:

- search by person, subject, attachments, or full text.  
- display search results.  
- open emails in Outlook or File Explorer.  

See also: [Email search](../usage/email-search.md).

## `scripts/generate_email_class_gui_nicegui.py`

Starts a NiceGUI interface that generates synthetic German-language emails for a freely named email class. The model configuration is taken entirely from the `okf` section in `config/models.yaml` (`provider`, `model`, `base_url`, `temperature`, and `max_tokens`). Personal details are anonymized by the local Ollama model before a cloud request and restored locally after the response.

```bash
python scripts/generate_email_class_gui_nicegui.py
# optional desktop window
python scripts/generate_email_class_gui_nicegui.py --native --no-reload
```

The email class is selected through a searchable dropdown. Its entries are the keys below `class_paths` in `config/classifier_paths.yaml`. The interface also accepts the topic, student name and email address, and a value of `k` from 1 through 5. **Inbox** and **SentItems** can be selected independently. If both are enabled, the application generates `k` messages per direction, for a total of `2k`.

The default output directory is `Documents` and can be changed through a native folder picker. Files are stored under:

```text
<output directory>/<email class>/<student name>/Inbox/
<output directory>/<email class>/<student name>/SentItems/
```

Filenames follow the Outlook macro convention `YYYYMMDD_HHMMSS - Subject.msg`. Creating genuine `.msg` files requires Windows, `pywin32`, and an installed Microsoft Outlook desktop application. Files are saved locally only and are not sent.

## `scripts/replenish_datasets.py` {#replenish-datasets-script}

Tops up the email classifier's training and test folders with older emails from the class source folders configured in `config/classifier_paths.yaml`.

```bash
python scripts/replenish_datasets.py -n 100
```

Important properties:

- Both training and test datasets are processed (`train_path` and `test_path` from `config/train_test_folders.yaml`).  
- For each class, `Inbox` and `SentItems` are checked.  
- `-n` defines the minimum number of emails per target folder, not the age threshold.  
- Only `.msg` and `.eml` files are moved, and only if their extracted email date is older than the minimum number of days configured with `--min-age-days`.  
- `--min-age-days` defaults to `180`.  
- The script moves files out of the source folders and does not copy them.  

Options:

- `-n`: Minimum number per `Inbox` or `SentItems` target folder, default `100`.  
- `--min-age-days`: Minimum age of emails to move, in days, default `180`.  
- `--config-paths`: Path to `classifier_paths.yaml`, default `config/classifier_paths.yaml`.  
- `--config-folders`: Path to `train_test_folders.yaml`, default `config/train_test_folders.yaml`.  

See also: [Helper scripts: Replenish Datasets](../usage/scripts.md#replenish-datasets).

## `scripts/crawl_th_koeln_persons.py`

Fetches personnel data, institutions, or faculties and stores them locally for further use.

```bash
python scripts/crawl_th_koeln_persons.py --list-faculties
python scripts/crawl_th_koeln_persons.py --list-institutions
```

For filters containing umlauts, the environment should support UTF-8.

See also: [Person profiles](../usage/profiles.md) and [TH Personal Graph](../packages/th-personal-graph/index.md).

## Execution notes

- Run scripts from the repository root directory.  
- Activate the appropriate environment first, for example `conda activate mcp-university`.  
- Check paths in `config/*.yaml`.  
- Close files that are still open in Windows or Outlook before they are moved.  

## Further reading

- [Helper scripts](../usage/scripts.md)  
- [Configuration](../configuration.md)  
- [Troubleshooting](../troubleshooting.md)  
