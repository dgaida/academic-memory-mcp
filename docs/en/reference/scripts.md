# Script Reference

This page summarizes central helper scripts. Details may vary depending on your local configuration; if needed, use the respective `--help` output or the linked manual pages.

## Overview

| Script | Purpose | Typical command |
|---|---|---|
| `scripts/process_sorted_emails.py` | classify, sort, archive, and review email drafts | `python scripts/process_sorted_emails.py` |
| `scripts/email_search_gui.py` | quick local email search with a Gradio interface | `python scripts/email_search_gui.py` |
| `scripts/crawl_th_koeln_persons.py` | fetch TH Köln personnel data and responsibilities | `python scripts/crawl_th_koeln_persons.py --list-faculties` |

## `scripts/process_sorted_emails.py`

Central script for the email processing workflow.

```bash
python scripts/process_sorted_emails.py
```

Typical tasks:

- display classified emails.  
- generate or review draft replies.  
- save attachments.  
- execute archiving actions.  
- prepare appointments or tasks in the context of final submissions.  

See also: [Workflow: Reply to email](../workflows/email-reply.md).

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
