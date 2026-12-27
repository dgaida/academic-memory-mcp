# Thesis Tracking and Supervision

Supporting bachelor’s and master’s theses is a separate main goal of MCP University. The email workflow connects communication, final submissions, student folders, person profiles, calendar appointments, and downstream protocol or assessment processes.

## What is supported?

- Classify and archive emails about bachelor’s and master’s theses.  
- Save attachments, especially final PDF submissions, in the correct student folder.  
- Combine person and thesis context from email history, profiles, and local documents.  
- Create a reminder to read and assess a final submission.  
- Create or update a `config.json` in the student folder for a colloquium.  
- Connect the colloquium appointment with Outlook and downstream form or protocol tools.  

## Typical workflow

```mermaid
flowchart TD
    Mail[Thesis email] --> Class[Determine class]
    Class --> Archive[Archive email and attachments]
    Archive --> Context[Update person and thesis context]
    Context --> Submission{Final submission?}
    Submission -- No --> Followup[Continue supervision in email workflow]
    Submission -- Yes --> Reminder[Create assessment reminder]
    Reminder --> Config[Create colloquium configuration]
    Config --> Colloquium[Plan colloquium and prepare protocol]
```

## Relevant actions

### Final submission

The [“Read attachment” task](actions/action-5-aufgabe-kalender.md) saves the attachments, creates or updates the colloquium configuration, and creates a reminder for seven days later at 08:00. It can also create a receipt-confirmation draft.

### Colloquium

The [Colloquium appointment action](actions/action-6-kolloquium-termin.md) extracts date, time, and location details from the communication, writes them to `config.json`, and blocks the examination period in Outlook. General appointment management uses a 30-minute default; the colloquium workflow may use 60 minutes.

## Typical invocation

Processing takes place through the current NiceGUI workflow:

```bash
python scripts/process_sorted_emails.py
```

After classification, review the proposed action, person, target folder, and attachments. Automated suggestions require human review; in particular, verify the thesis assignment and any calendar action before executing them.

To search already archived information:

```bash
mcp-uni search "colloquium bachelor thesis Mustermann"
```

## Related pages

- [Email workflow](email-workflow.md)  
- [Appointment preparation and management](appointment-management.md)  
- [Person profiles](profiles.md)  
- [Final submission action](actions/action-5-aufgabe-kalender.md)  
- [Colloquium appointment action](actions/action-6-kolloquium-termin.md)  
- [colloquium-protocol-creator](https://dgaida.github.io/colloquium-protocol-creator/)  
