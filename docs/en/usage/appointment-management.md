# Appointment Preparation and Management

Appointment management is one of MCP University's main activities. It connects Outlook appointments with email histories, person profiles, student folders, and local documents, creating a shared and reviewable context before a meeting.

!!! tip "Quick start"  
    1. Export Outlook appointments and free time slots.  
    2. Start `python scripts/email_class_gui_nicegui.py`.  
    3. Open **“Weekly Appointments & Profile”** and select an appointment.  

## What appointment management provides

- A weekly overview of appointments exported from Outlook.  
- Participant identification and participant switching.  
- Mapping to the relevant email archive and student folder.  
- Recent emails, attachments, and `.emails_summary.md`.  
- Display and update of the person's profile.  
- Direct access to local folders and emails.  
- Appointment requests, conflict checks, and bookings within the email workflow.  
- Background suggestions for missing participants based on recent class emails.  

The current interface is `scripts/email_class_gui_nicegui.py`. The former separate Appointment/Gradio interfaces are not part of the supported workflow.

## Prerequisites and data sources

| Source | Purpose |
|---|---|
| `data/appointments.md` | exported Outlook appointments and weekly overview |
| `data/free_slots.md` | available slots for suggestions and conflict handling |
| `config/classifier_paths.yaml` | email-class and archive-path mapping |
| Student and person folders | emails, attachments, and summaries |
| Configured profile path | person profiles |
| `data/cache/appointment_participant_suggestions.json` | analyzed appointments, suggestions, and confirmed additions |

Exports are normally created with the [Outlook macros](outlook-macros.md). Paths and models are configuration-driven; local installations should not rely on fixed user-specific paths.

## Workflow for a selected appointment

```mermaid
flowchart TD
    Calendar[Outlook appointment] --> Participants[Extract participants]
    Participants --> Class[Determine archive class]
    Class --> Folder[Find person or student folder]
    Folder --> Context[Load emails, summary, and profile]
    Context --> Review[Prepare meeting and open local files]
```

The archive class is determined in this order:

1. A configured class name in the appointment title.  
2. The local email classifier.  
3. Validation that a matching participant folder exists in the selected class.  
4. A local Ollama fallback restricted to allowed classes.  
5. `Other` if no reliable mapping is possible.  

When several people are invited, the interface can switch between them. Summary, profile, and email lists are reloaded for the selected person. Name lookup follows the same rules as the email workflow: it first tries an unambiguous match between display name and email local part, then falls back to dot-separated local-part components.

## Appointments without participants

If an appointment has no participants yet, the Work Centre analyzes it in the background at low priority. It extracts a likely person name from the title, such as “Müller” from **“Bachelorarbeit Frau Müller”** or “Mustermann” from **“Schulung Hr. Mustermann”**. It then applies these rules:

1. The search is restricted to the folder of the appointment's already determined email class.  
2. Only emails from the last 31 days are considered.  
3. A matching name is not sufficient: at least one topical title term such as “Bachelorarbeit” or “Schulung” must also occur in an email involving that person.  
4. Matching people appear below the email lists on the left side of the appointment detail view.  
5. Outlook is changed only after clicking **“Add to appointment”**.  

Analyzed appointments, displayed suggestions, and successfully added people are stored locally in `data/cache/appointment_participant_suggestions.json`. This prevents the same appointment from being searched again whenever it is opened. The Outlook export includes `EntryID` and `StoreID` for this purpose; with an older export, the GUI requests a fresh export before making a change. Local analysis does not block the rest of the interface and does not send an invitation automatically.

An empty appointment export is no longer reported as an unconditional success: the Outlook macro displays either the number of exported appointments, a warning for zero matches, or a concrete error. The persistent UTF-8 log at `data/logs/appointment-export.log` lists the store, calendar paths, and every item returned by Outlook. The export works without `Restrict` and redundantly tries recurring views through `GetFirst`/`GetNext` and `For Each`, plus the raw collection without recurrence expansion. Sorted recurring routes stop at the end date, and duplicates are suppressed.

## Booking appointments from an email

Appointment management also includes the calendar logic of the **“Write reply”** action. The system can detect general requests, concrete proposals, and confirmations:

1. Existing appointments are checked for conflicts.  
2. If a slot is free, `manage_calendar_appointment` prepares or creates an Outlook appointment.  
3. For a general request or a conflict, free slots from `data/free_slots.md` are used.  
4. Past appointments are not booked again.  

Appointments use the `Europe/Berlin` timezone. The default duration is 30 minutes. A dedicated workflow may use a longer duration for colloquia; see [Colloquium appointment](actions/action-6-kolloquium-termin.md). Calendar changes remain actions that require human review.

## Common problems

| Problem | Check |
|---|---|
| No appointments visible | Re-export `data/appointments.md` from Outlook. |
| Wrong class | Check the title and `classifier_paths.yaml`. |
| No participant folder | Check email address, name normalization, and archive paths. |
| Missing summary or profile | Run the profile/summary update from the interface. |
| Booking did not occur | Check `data/appointments.md`, `data/free_slots.md`, and the conflict message. |

## Related pages

- [Email workflow](email-workflow.md)  
- [Email search](email-search.md)  
- [Person profiles](profiles.md)  
- [Outlook macros](outlook-macros.md)  
- [MCP tools: calendar](../reference/mcp-tools.md)  
