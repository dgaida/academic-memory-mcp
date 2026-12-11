# Email Search

Email Search is a fast local interface for finding archived `.msg` and `.eml` files. It is designed for situations where you quickly need context about a person, subject, email address, or archived case without manually searching Outlook.

!!! info "Scope"
    This page describes search in archived emails. To search arbitrary documents, PDFs, scripts, and memory folders, use [File Search](index.md#search-search).

## Starting the interfaces

!!! warning "Deprecated"
    `email_search_gui.py`, `email_class_gui.py` and `appointment_gui.py` (Gradio) are **deprecated** and no longer maintained. Use `email_class_gui_nicegui.py` instead.

For the compact Gradio quick search:

```bash
python scripts/email_search_gui.py
```

For topic-oriented search by email class with person profiles:

```bash
python scripts/email_class_gui.py
```

For the modern NiceGUI interface with class search, quick search, and appointment context:

```bash
python scripts/email_class_gui_nicegui.py
```

## Which interface should I use?

| Interface | Purpose | Typical use |
|---|---|---|
| `email_search_gui.py` | Fast full-text and metadata search across archived emails. | Search by name, email address, subject, or filename. |
| `email_class_gui.py` | Search within one email class. | Show all contacts and emails for `BachelorThesis`, `PAV_*`, `PraxisProjekt`, etc. |
| `email_class_gui_nicegui.py` | Extended interface for search, classes, profiles, and weekly appointments. | Find context before meetings or when a case is hard to classify. |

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

## NiceGUI extension

The NiceGUI interface combines several views:

- current email search,  
- email classes and contacts,  
- person profiles,  
- semantic email search,  
- weekly appointments with matching student or person folders.  

It is especially useful before a meeting when you quickly need the prior email history, the class of the case, and the person's profile.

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
