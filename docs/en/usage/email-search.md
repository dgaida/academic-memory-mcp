# Email Search

Email Search is a fast local interface for finding exported and archived `.msg` and `.eml` files. It is designed for situations where you quickly need context about a person, subject, email address, or archived case without manually searching the local archive folders.

!!! info "Scope"
    This page describes search in archived emails. To search arbitrary documents, PDFs, scripts, and memory folders, use [File Search](index.md#search-search).

## Starting the interfaces

!!! warning "Deprecated"
    `email_search_gui.py`, `email_class_gui.py` and `appointment_gui.py` (Gradio) are **deprecated** and no longer maintained. Use `email_class_gui_nicegui.py` instead.

Start the central Academic Memory work center with its dedicated launcher:

```bash
academic_memory_dashboard.bat
```

The home view combines appointments and dated tasks for the next seven days, a local
context-assisted message draft, exactly all email clusters defined in
`data/cache/email_class_clusters.json`, and the ten most frequent tags of the previous six
months. The workflow button counts emails below `StudentMails/Inbox`
and `StudentMails/SentItems`; after the processing GUI closes, it runs
`replenish_datasets.py` and `suggest_temp_file_cleanup.py` in sequence.

The work center is launched automatically through the current user's Windows Startup
folder. The **Open email search** button next to the workflow button starts the previous
legacy search in an independent process and a new browser tab. The work center therefore
remains usable at the same time.

For the **Email** channel, the generated text is additionally opened as an Outlook draft
with its subject, To recipients, and CC recipients, provided Outlook is already running.
If Outlook is closed, the text remains available in the work center. Drafts for
**Discord** and **ILU** are only displayed in the enlarged text area for editing and
copying. The **Exit** button in the header shuts down the work center cleanly.
In addition to suggestions from the local address database, the recipient fields accept freely
entered email addresses. Unknown addresses apply only to the current draft and are not stored
in `email_addresses.db`. After a cluster or class has been selected, the interface displays the
planned search context. Below the completed draft, it lists the local source files actually used.

Clicking an appointment on the home page opens the previous appointment/profile view with
participant emails, person and class folders, the profile, and the folder summary. The redundant
“Appointments this week” list is omitted in this detail view; **Back** returns to the home page.
The corresponding tab is hidden in the separate legacy GUI.

The cluster view provides separate Inbox and SentItems lists, tag filters, an
Explorer-style tree, class-specific appointments and tasks, and a search across email
metadata and paths. Checking a task updates its `.todos_overview.md` file directly. Cluster
definitions are used unchanged from `data/cache/email_class_clusters.json`; clusters are
not merged.
Without a class dropdown, the **Persist tags** tab displays the 20 suggestions for the
complete cluster from `data/cache/<cluster-slug>.tags_suggestions.md`. These cluster tags can
be approved through checkboxes, and every change is written immediately to the same file.
The tab also shows the ten most frequent class tags together with their source classes.
Clicking a frequent tag opens the cluster in which that tag occurs most often. Files and
folders in the tree view can be opened with the Windows-registered default application by
double-clicking them. When a folder is selected, the additional **Open folder in Windows
Explorer** button is enabled. Below the tree, the work center displays websites configured
in `config/web_sources.yaml` for the active class or all classes in the cluster. Clicking a
link opens it in a new browser tab.

The previous legacy interface with person, assessment, and profile features continues to
start through `email_class_nice_gui.bat`. Technically, it is also available through the
legacy switch:

```bash
python scripts/email_class_gui_nicegui.py --legacy
```

## One interface for the complete email archive

`email_class_gui_nicegui.py` is the central interface for working with exported emails. Switching between several search applications is no longer necessary. The selected email class provides shared context for the different views.

The separate legacy application combines five visible work areas:

1. **Latest emails in the class:** Shows the 50 latest messages from both `Inbox` and `SentItems` for the selected class, providing an immediate overview of recent communication.  
2. **By email address & profile:** Groups messages by contact, separates received and sent email, and displays an existing person profile. If no profile exists, it can be generated directly.  
3. **Email quick search:** Searches across classes by name, address, subject, filename, and path. Results can be read in the interface or opened as a local file or folder.  
4. **Archive topic search:** Researches a freely worded topic within the selected email archive. It first evaluates summaries and then inspects relevant original messages.  
5. **Grade projects and theses:** Finds matching student folders, displays submitted documents and grading configurations, and starts the integrated creation of grading materials.  

The **Weekly appointments & profile** view remains fully functional, but it is opened through an
appointment in the work center rather than displayed as a dedicated legacy tab.

The watchdog automatically transfers tags approved by the user with `[x]` in the cluster
`.tags_suggestions.md` to the tag database as soon as the cache file is newer than the last
stored processing state for that cluster. Class files contain no checkboxes and only serve as
input for cluster consolidation.

When `data/cache/email_class_clusters.json` is regenerated,
`scripts/cluster_email_classes.py` additionally reads the tool owner's profile from the
configured `profiles_dir` and every `.Memory_summary.md` file within each email class folder.
Documented functions such as examination-board chair or dean provide role context, while
Memory summaries add the class's domain content. Both favor suitable subject clusters
without automatically merging classes.

The short descriptions of the individual email classes used for this process are stored
separately in `data/cache/email_class_descriptions.json`. Subsequent clustering runs reuse this
cache unchanged. The script rebuilds it only when it is at least 60 days old or when the set of
classes configured in `config/classifier_paths.yaml` has changed. The local
`cluster_email_classes.bat` file starts clustering directly with the configured Ollama LLM. Use
the `--summary-cache` option if a different cache path is required.

The NiceGUI interface therefore covers the former quick and class search features while adding person, appointment, research, and grading functions.

## Quick search features

- **Fuzzy search:** Finds matches despite spelling variants, hyphens, spaces, or special characters.  
- **Autocomplete:** Suggests names, email addresses, and frequent search terms while typing.  
- **Inbox/SentItems separation:** Displays received and sent emails separately.  
- **Preview:** Opens the email content directly in the interface.  
- **Outlook and Explorer integration:** Opens the found email or its folder directly.  
- **Recipient search for SentItems:** Sent emails are found via recipients and paths, not only via sender.  

## Data sources

The search indexes local email files from configured archive paths:

- `config/classifier_paths.yaml`: main source for email classes and target folders.  
- `config/train_test_folders.yaml`: optional training and test data paths.  

The search does not read live data directly from Outlook. It works on exported and archived files, so new emails must first be exported or archived.

### Scoped archive topic search in NiceGUI

The additional **“Archive topic search (EMailArchiv only)”** tab deliberately uses a narrower scope than the general quick search:

1. Select an email class at the top.  
2. The interface uses only the associated `class_paths` entry from `config/classifier_paths.yaml`.  
3. Enter a topic such as `make-up exam`, `grading`, or `room reservation`.  
4. The search loads `.opencode/skills/emailarchiv-themenrecherche/SKILL.md` and passes these instructions to the local Ollama model configured in `config/models.yaml` (`gemma4:e4b` in the default configuration).  
5. Ollama evaluates the Markdown summaries in batches, uses them to narrow down relevant folders, and then semantically checks the original `.msg` and `.eml` files in those folders.  

The evaluated files include `.emails_summary.md`, `.Inbox_summary.md`, `.SentItems_summary.md`, and hierarchical files such as `.<folder-name>_summary.md`. The result contains an explained research report and a list of relevant original emails with date, subject, relative archive path, and relevance reasoning. Clicking an email displays its complete content.

!!! warning "No training or test data"
    The archive topic search does not include paths from `config/train_test_folders.yaml`. It searches neither training nor test data folders, even when the same email class exists there. This restriction is shown in the tab, status message, and result view.

The research runs locally through Ollama and follows the multi-stage procedure of an OpenCode agent: read the skill, narrow down the archive hierarchically, inspect original sources, and formulate an evidence-based answer. For large archives, all summaries are processed in multiple model batches instead of silently truncating the context.

## Cache files

The GUI uses local cache files in `data/cache/` so searches do not have to scan the complete file system every time.

### `data/cache/email_search_cache.json`

Contains a list of indexed emails with metadata such as:

- `subject`: subject line,  
- `from`: sender address,  
- `from_name`: sender display name,  
- `to`: recipients with name and address,  
- `date`: date in ISO format,  
- `path`: absolute path to the email file,  
- `filename`: file name,  
- `folder`: detected folder area, usually `Inbox` or `SentItems`.  

The cache is updated on startup when new or changed email files are detected.

### `data/cache/suggestions_cache.json`

Contains search suggestions as a flat list of strings. The cache is built from names, email addresses, and new search queries. This makes autocomplete very fast.

## How matching works

The search logic normalizes both queries and email fields:

1. Text is converted to lowercase.  
2. Spaces, hyphens, and special characters are removed.  
3. The query is matched against subject, sender, recipients, filename, and path.  

Example: searching for `Campus IT`, `campus-it`, or `campusit` can find the same address `support@campus-it.th-koeln.de`.

## SentItems detection

Sent emails are special because the sender is usually the tool user. To still find emails sent to students, the search combines three signals:

1. Recipients (`To`) are fully indexed.  
2. The file path is searched because it often contains the student folder.  
3. Folder names such as `SentItems`, `Sent Items`, `Gesendete Elemente`, `Gesendete Objekte`, or `Sent` are automatically recognized as sent items.  

## Search by email class

If you do not remember the name but remember the topic, use class search. Select a class such as `BachelorThesis`, `MasterThesis`, `PraxisProjekt`, `WASP`, or a `PAV_*` class. The interface then shows:

- all known email addresses for that class,  
- amount and direction of communication,  
- separate lists for Inbox and SentItems,  
- preview of the selected email,  
- existing or generatable person profiles.  

### Grading projects and theses

The **“Grade projects and theses”** tab integrates
[`colloquium-protocol-creator`](https://dgaida.github.io/colloquium-protocol-creator/)
directly into the NiceGUI interface:

1. The class menu contains only entries from `config/classifier_paths.yaml` whose target path is located below `BachelorMasterThesen`.  
2. After selection, the interface checks only student folders at recursion depth 2 (`class/semester/student`). It lists student folders directly containing at least one `.pdf` or `.docx` file but no `bewertung_*.tex` file yet. Deeper subfolders are neither checked nor displayed.  
3. Clicking a folder displays its files; clicking a file opens it with the default application.  
4. Existing `config_*.json` files are displayed as individual input fields. Changes are written to the JSON file immediately.  
5. If the configuration is missing, the GUI creates it from the class-specific original template in the installed `colloquium-protocol-creator` dependency's `config_templates` folder. Thesis classes use the campus colloquium template, `WASP` uses the WASP1 template, and other project classes use the general project template.  
6. **“Open folder”** opens the selected student folder directly in File Explorer.  
7. `pdf.filename` is a dropdown containing all PDF and DOCX files (PDF first). `task` is restricted to `colloquium`, `project`, and `review`. Changing the task immediately loads the corresponding original template structure, removes fields that do not belong to the new task, and preserves as many values present in the new schema as possible, especially PDF, LLM, and output settings. The GUI then displays only fields belonging to the selected task. Every dropdown or text-field change is written to the JSON file immediately. `project.mark` and its supported alias `project.grade` are dropdowns with the supported grades from `1.0` through `5.0`. JSON fields containing Boolean values are displayed as `True`/`False` dropdowns and saved as actual JSON Booleans.  
8. `colloquium.time` accepts only a valid time in `HH:MM` format, while `colloquium.date` accepts only a valid date in `DD.MM.YYYY` format. Invalid or incomplete values are not saved.  
9. **“Create grading”** starts the installed generator pipeline in a separate Python process explicitly configured for UTF-8. This supports Unicode status output on Windows and keeps the GUI active even if the generator reports an error.  

When Outlook drafts are created, nested or duplicate recipient representations are automatically reduced to unique email addresses. This prevents invalid values such as `'Name <mail@example.com>' <Name <mail@example.com>>`.

The entire GUI logs startup and shutdown, user actions, search and selection operations, configuration changes, background operations, and errors with tracebacks to `data/logs/email-class-gui.log`. The file rotates at 5 MB and five older log files are retained. Messages from all project modules used by the GUI are routed through the same root logger into this file as well.

The dependency is installed from the tagged GitHub release through `pyproject.toml`. The GUI directly uses the templates maintained there, avoiding divergent copies in the Academic Memory project.

## Typical search examples

| Goal | Query |
|---|---|
| Find a contact | `max.mustermann` |
| Find a sent email | `Mustermann colloquium Zoom` |
| Find a Campus IT case | `Campus IT certificate` |
| Search a thesis case | `Expose bachelor thesis Mustermann` |
| Find an email with attachment | `final submission pdf` |

## Troubleshooting

| Problem | Solution |
|---|---|
| New email does not appear | Check whether the file is located in a configured archive path; restart the GUI or let the cache update. |
| Sent email is missing | Check whether the folder name is recognized as SentItems and whether recipient information exists in the `.msg`/`.eml`. |
| Suggestions look outdated | `data/cache/suggestions_cache.json` can be deleted; it will be rebuilt. |
| Search is slow | Check whether very large unneeded archive paths are included. |
| Opening in Outlook fails | Check whether Outlook is installed and the file path still exists. |

## Related pages

- [Email Workflow](email-workflow.md)  
- [Appointment Management](appointment-management.md)  
- [Person Profiles](profiles.md)  
- [File Search](index.md#search-search)  
