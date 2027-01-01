# Automatic updates with the Watchdog

## Purpose

The Watchdog keeps domain Memory indexes current. It monitors Memory folders from `config/classifier_memory_paths.yaml` and processes supported files after a short debounce period.

```bash
mcp-uni watch --gui
```

The interface is available at `http://127.0.0.1:8088` by default.

## Processing a file change

```mermaid
flowchart LR
    A[File change] --> B[Parser]
    B --> C[768/128 token chunks]
    C --> D[BGE-M3]
    D --> E[Qdrant]
    C --> F[BM25]
    E --> G[Watchdog GUI]
    F --> G
    A --> H[OKF for PDF]
```

For changes, the Watchdog replaces all old chunks belonging to the source file. File or directory deletions remove the affected chunks. At startup it checks every configured Memory folder, catching changes made while it was offline. It compares each file's SHA-256 content hash with the hash stored in the index. Unchanged files are not parsed, chunked, or embedded again. Existing indexes without hash metadata are updated once on the first start after this change.

Due recursive folder summaries and persistent Memory indexing run in parallel in
two separate workers. Summarization uses the configured Ollama service, while
Memory indexing independently uses the parser, embedding model, Qdrant, and
BM25. The subsequent OKF rebuild intentionally remains separate so that it does
not access the same source documents at the same time as Memory indexing. The
GUI can display both concurrently running tasks.

## Student folders and semesters

At startup and before every processing cycle, the Watchdog checks every `Inbox`
and `SentItems` folder of the configured email classes. For each person, it
determines the oldest message across both directions; either physical folder may
be absent. The semester of that oldest message determines the location of the
complete person folder. If the current semester differs, the Watchdog moves the
person folder and its `.Person_summary.md` into the correct semester, both
forward and backward. For example, `2025_SoSe/Valentin/SentItems` is corrected
to `2026_27_WS/Valentin/SentItems` when its oldest message is from November  
2026. Empty obsolete semester folders can then be detected by  
`suggest_temp_file_cleanup`.

The student's `.emails_summary.md`, `.Inbox_summary.md`, and
`.SentItems_summary.md` include matching messages from the configured training
and test folders in addition to messages still present in the archive. Only
messages whose mail date is no more than 365 days old are included. The
Watchdog logs the search and the number of matching messages found and included.
Matching is based on mail addresses: `Inbox` uses the sender, while `SentItems`
uses direct recipients (`To` and `Cc`). A JSON address index is maintained next
to each dataset class folder for every dataset, class, and mail folder.
At student level, the Watchdog always checks both directions consecutively,
regardless of whether the physical subfolders exist. Real or virtual messages
in both `Inbox` and `SentItems` produce `.emails_summary.md`. Only when the
opposite direction is also empty in the training/test index does it create only
`.Inbox_summary.md` or `.SentItems_summary.md`, respectively.

## Consolidated TODO overview per email class

In addition, the Watchdog creates and updates a `.todos_overview.md` file in
each configured email class folder:

- It scans only the current semester folder (e.g., `2026_27_WS`) and the  
  previous semester folder (e.g., `2026_SoSe`).  
- Only `*_summary.md` files located **directly** inside those two semester  
  folders are read (no deeper subdirectories).  
- Open entries are extracted from every `Offene Aufgaben` section and passed to  
  the local LLM (`Summarizer.consolidate_todos`).  
- The LLM removes duplicates, keeps only tasks assigned to the configured tool  
  owner (`config.user.name`), and moves any recognized deadline or date to the  
  beginning of the task in `YYYY-MM-DD: ...` format.  
- The Watchdog then sorts deterministically by urgency: tasks with the earliest  
  date appear at the top, followed by tasks without a date.  
- The summarization prompts in `Summarizer` instruct the model to always attach  
  the deadline or—if unknown—the date of the source email or document in
  `YYYY-MM-DD` format as well as the responsible person (`[Zuständig: <Name>]`)  
  to open tasks.  
- Writes to `.todos_overview.md` itself do not re-trigger the Watchdog.  
- An existing `.todos_overview.md` is regenerated only when it is older than  
  the newest included `*_summary.md`. This avoids unchanged LLM consolidation
  runs when the Watchdog starts.

## Email tagging (suggestions & approval)

In addition, the Watchdog invokes `scripts/tag_emails.py` for the configured
email classes from `config/classifier_paths.yaml`:

1. It iterates through all emails (`.eml` and `.msg`) from the last 6 months  
   per email class (configurable via `--months`).  
2. For each email, the local LLM proposes three German tags that are stored  
   **temporarily** in `data/metadata/email_tags.db`.  
3. After processing a class, duplicates are merged and counted. The local LLM  
   consolidates the list into class tags and returns an equivalence list
   `Class tag -> [temporary tags]`.  
4. Class suggestions, equivalence mappings, and raw counts are written without  
   checkboxes to `<class-folder>/.tags_suggestions.md`. Users do not approve
   these files directly. If a file is older than two weeks, the LLM may freely
   change all class tags when regenerating it.  
5. The LLM then combines every class tag in a cluster, including its frequency,  
   into 20 tags suitable for the complete cluster. The reviewable file is
   `<cluster-slug>.tags_suggestions.md` under `data/cache/` and contains the
   mapping `Cluster tag -> Class :: Class tag`.  
6. Changing a class file refreshes its cluster. If cluster membership changes,  
   the cluster taxonomy is rebuilt completely. Otherwise, cluster tags approved
   with `[x]` and their mappings remain unchanged; unchecked suggestions may be
   changed, and the LLM may add at most one genuinely necessary new tag.  
7. After reviewing and approving the cluster tags, the second script replaces  
   temporary SQLite tags through both mapping levels with deduplicated final
   cluster tags:

```bash
python scripts/apply_email_tags.py
```

If two temporary tags of an email map to the same final tag, the email stores
only two final tags instead of three.

## What does the GUI display?

The GUI displays only successful persistent indexing results:

- source file and target index;  
- `indexed` or `deleted` status;  
- path below `data/memory/<index-name>`;  
- embedding model;  
- chunk size and overlap;  
- Qdrant and BM25 persistence status;  
- count and contents of actually stored chunks;  
- processing time.  

Displayed chunks are not separate previews. They are the same texts searched as Qdrant payloads and through BM25's `corpus.json`.

## OKF updates

For PDF changes, the Watchdog also rebuilds the adjacent OKF bundle. OKF and the Memory index are separate sources: the Memory index preserves original passages, whereas OKF extracts structured terms, rules, and tables.

`suggest_temp_file_cleanup` recommends generated `.*_summary.md` files for
deletion only if they have not been modified for at least one year.
