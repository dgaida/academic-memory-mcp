# Automated Email Drafting and Processing

The email workflow describes the path from exported Outlook emails to classified, archived, and, if needed, answered cases. It combines local classification, person and student context, RAG search, Outlook integration, attachments, and calendar logic.

!!! info "Goal of the workflow"
    The workflow is designed to speed up recurring university communication without giving up expert control. The GUI suggests actions, displays context, and creates drafts; the final decision remains with the user.

## Overall process

```mermaid
graph TD
    A[Outlook export] --> B[Inbox / source folder]
    B --> C[NiceGUI]
    C --> D[Classification]
    D --> E[Determine archive path]
    E --> F[Load context]
    F --> G[Choose action]
    G --> H[Reply, archive, task, or appointment]
    H --> I[Reports and summaries]
```

## 1. Provide data from Outlook

The system works locally on exported files. Emails are saved as `.msg`; calendar data is exported as Markdown files.

Typical sources:

- emails from Outlook, usually in an inbox or export folder,  
- `data/appointments.md` for existing appointments,  
- `data/free_slots.md` for free time slots,  
- attachments such as theses, exposés, or forms.  

The Outlook macros are described under [Outlook Macros](outlook-macros.md).

## 2. Start the GUI

The central workflow runs through the NiceGUI interface. `process_sorted_mails.bat` starts the same interface:

Use **“Exit”** in the header to shut down the interface cleanly. Cancelling with Ctrl+C is also handled as a normal user cancellation without a Python traceback.

```bash
python scripts/process_sorted_emails.py
```

The GUI handles reading, classification, pre-sorting, detailed review, and execution of the selected actions. Manual pre-sorting scripts are normally not required.

After a reply process completes successfully, its detail card uses the new archive path for **“Open email”**. The card receives a green border and a **“Processed”** marker, while **“Start reply process”** is disabled. Once every detail card has been processed, the **“Process all emails in the detail tab”** batch action is disabled as well. Failed runs remain active so they can be retried.

## Live process graph and debugging

The **“Process graph”** tab displays the reply run as a directed graph in real time. A running step is blue, a completed step green, a skipped step gray, and a failed step red. Depending on the actual path taken, the graph includes:

- the input email, previous conversation, and person profile,  
- generated retrieval questions and returned Memory chunks,  
- OKF artifacts and content from configured websites,  
- LLM calls including their prompts and responses,  
- tool calls including `appointments.md` and `free_slots.md`,  
- the email draft and final Outlook draft or file fallback.  

Clicking a node or edge displays its input, output, or transported data in the JSON inspector below the graph. Runs are persisted in `data/process_traces/`. The run selector therefore allows both the email currently being processed and previously completed or failed reply processes to be inspected.

The **“Vector database”** node contains the index path, every individual query, `top_k`, hit count, hits with score, source, and complete chunk, plus the chunks actually selected for the LLM context. Unsuccessful queries are recorded with zero hits instead of producing an empty diagnostic node.

## 3. Automatic classification

During scanning, the system analyzes the email and assigns it to an email class. The class determines both the domain context and the target folder.

Examples of classes:

- `BachelorThesis`, `MasterThesis`, `PraxisProjekt`, `InformatikProjekt`,  
- `PAV_Prüfungsanmeldung`, `PAV_Nachteilsausgleich`, `PAV_PO-Wechsel`,  
- module-related classes such as `BA_DL_ML_KI`,  
- organizational classes such as `Campus-IT`, `Institutssitzung`, or `TH_Dekanat`.  

Target paths are defined in `config/classifier_paths.yaml`.

## 4. Determine names and archive paths

After classification, the matching person or student folder is determined. The system uses robust name extraction:

1. “On behalf of” headers are handled first.  
2. Display name and email local part are matched greedily.  
3. If needed, dot-separated email components are used.  
4. Names are normalized and returned in title case.  
5. SentItems are always archived and do not require a reply action.  

Archive structure:

```text
<Class>/<Semester>/<Lastname>/Inbox/<date> - <subject>.msg
<Class>/<Semester>/<Lastname>/SentItems/<date> - <subject>.msg
```

This person-based structure also applies to BA and MA module classes. If a matching student folder already exists below the configured class path, the system reuses it; otherwise, it creates one under `<Semester>/<Lastname>/`.

## 5. Tab 1: quick sorting

Tab 1 is intended for many emails where automatic classification is plausible.

Features:

- scan and classify without immediately moving files,  
- separate lists for Inbox and SentItems,  
- display all sorted emails so none are hidden,  
- open the email or folder directly from the GUI,  
- choose whether attachments should be saved,  
- bulk archive confirmed emails,  
- move individual emails to Tab 2 for detailed review.  

If “Save attachment” is enabled, attachments are stored in the student's main folder, one level above `Inbox` or `SentItems`.

## 6. Tab 2: detailed review and action selection

Tab 2 is intended for emails that require a reply, appointment logic, or closer inspection.

It displays:

- AI short summary of the current email,  
- similar previous emails from the archive,  
- target class and target folder,  
- possible actions,  
- instructions for the LLM,  
- option to save attachments.  

Instructions are useful when the reply should have a specific tone or content, for example “short and friendly”, “suggest Zoom appointments”, or “refer to the examination regulations”.

The **“Instructions”** field is visible only for **“1) Write reply”**. The skill selector is displayed exclusively for **“5) Use skill”**.

## 7. Context for reply generation

Before generating a reply, the system collects several local context sources:

| Context | Purpose |
|---|---|
| current email | understand the immediate request. |
| previous email history | consider agreements and history. |
| `.emails_summary.md` | compact summary of the person folder. |
| person profile | salutation, role, topics, and communication style. |
| skills and class documents | domain-specific rules and instructions. |
| RAG hits | relevant documents, examination regulations, or module information. |
| calendar data | conflict checking and appointment suggestions. |

The technical RAG flow is described under [RAG Process](rag-process.md).

## 8. Actions

The GUI suggests an action. You can change it before execution.

A manually selected action remains authoritative when using **“Process all emails in the detail tab”**. Immediately before batch processing, the GUI synchronizes the visible selection fields with its internal state, so rerendering cannot restore the automatic suggestion.

| Action | Purpose | Result |
|---|---|---|
| **1) Write reply** | Create a reply draft and optionally detect/book appointments. | Outlook draft or Markdown fallback; optional calendar appointment. |
| **2) Archive only** | No reply required. | Email is archived and documented as processed. |
| **3) Task “Read attachment”** | Track final submissions or important attachments. | Save attachments and create a calendar reminder for grading. |
| **4) Colloquium appointment** | Plan a final presentation. | Create appointment and update `config.json` in the student folder. |

Automatic archiving is suggested when an email is old, already answered, or located in `SentItems`.

Technical context sources are internal working material only. A generated email does not mention knowledge sources, retrieval, RAG, Memory chunks, or missing information in a database. If information cannot be established reliably, the draft expresses this naturally from the sender's perspective without disclosing the technical generation process.

## 9. Appointment logic in Action 1

When “Write reply” is selected, the system detects appointment requests and confirmations:

1. General request: suggest free slots from `data/free_slots.md`.  
2. Concrete proposal: check against `data/appointments.md`.  
3. Confirmation: book the appointment if the slot is free.  
4. Conflict: suggest alternatives.  

Calendar bookings are performed via `manage_calendar_appointment` in the `Europe/Berlin` timezone.

## 10. Generated files and reports

| File | Content |
|---|---|
| `sorted_emails.md` | Preliminarily classified emails. |
| `emails_to_process.md` | Emails for detailed processing. |
| `processed_emails.md` | Final report with status per email. |
| `.emails_summary.md` | Summary of previous communication in the person folder. |
| `*_reply.md` | Fallback reply if no Outlook draft could be created. |
| `process_emails.log` | Detailed processing log. |
| `data/process_traces/*.json` | Persisted nodes, edges, statuses, and diagnostic payloads for reply runs. |

## Typical workflow

1. Export Outlook emails.  
2. Start the GUI:  

```bash
python scripts/process_sorted_emails.py
```

3. Scan in Tab 1 and archive plausible emails.  
4. Move unclear or reply-relevant emails to Tab 2.  
5. Review context, choose action, and optionally add instructions.  
6. Select “Save & Execute”.  
7. Check Outlook draft, calendar appointment, saved attachments, and reports.  

## Troubleshooting

| Problem | Solution |
|---|---|
| GUI shows no emails | Check `process_emails.log` and make sure the source folder contains files. |
| Wrong class | Correct the target class in Tab 2; if repeated, review training data. |
| Attachments are missing | Check whether “Save attachment” was enabled in Tab 1 or Tab 2. |
| No reply generated | Check Ollama configuration and fallback file `*_reply.md`. |
| Appointment not booked | Check `data/appointments.md`, `data/free_slots.md`, and conflict logic. |
| SentItems appears as reply case | Check whether the path contains a recognized SentItems folder. |

## Related pages

- [Email Search](email-search.md)  
- [Appointment Management](appointment-management.md)  
- [Person Profiles](profiles.md)  
- [RAG Process](rag-process.md)  
- [Email Classification](../packages/email-classifier/index.md)  
- [Configuration](../configuration.md)  
