# Appointment Preparation and Management

Appointment management connects Outlook calendar data with the email histories, student folders, person profiles, and knowledge graph information stored in the MCP University Memory System. The goal is to quickly see who is attending, what the meeting is about, and which previous agreements are relevant.

## What is this feature for?

- Preparing meetings with students, thesis teams, or university contacts.  
- Quickly opening the matching student or person folder.  
- Displaying recent emails related to an appointment, separated into Inbox and SentItems.  
- Automatically or manually updating `.emails_summary.md`.  
- Displaying or creating person profiles.  
- Supporting appointment requests in the email workflow.  

## Data sources

| Source | Content | Used for |
|---|---|---|
| `data/appointments.md` | Exported Outlook appointments. | Weekly overview and appointment selection. |
| `data/free_slots.md` | Free time slots from Outlook. | Suggestions for appointment requests or conflicts. |
| `config/classifier_paths.yaml` | Email classes and archive paths. | Mapping appointments to topics and folders. |
| Student folders | Emails, attachments, summaries. | Context display and meeting preparation. |
| `D:\Steckbriefe\` or configured profile path | Person profiles. | Salutation, interests, previous topics. |

Calendar data is usually exported with the Outlook VBA macros. See [Outlook Macros](outlook-macros.md) for details.

## Starting the interfaces

### Classic Appointment GUI

```bash
python scripts/appointment_gui.py
```

The classic GUI focuses on weekly overview, student context, and direct file access.

### Extended NiceGUI interface

```bash
python scripts/email_class_gui_nicegui.py
```

The **“Weekly Appointments & Profile”** tab extends the classic view with participant switching, email classes, class-folder navigation, a larger summary display, and direct profile actions.

## NiceGUI workflow

```mermaid
graph TD
    A[Select appointment] --> B[Extract participants]
    B --> C[Determine email class]
    C --> D[Find matching person or student folder]
    D --> E[Load summary and recent emails]
    E --> F[Display or update profile]
    F --> G[Open folder, email, or class]
```

## Mapping an appointment to an email class

The NiceGUI interface uses a multi-stage logic:

1. **Direct class name in the appointment:** If the appointment title contains a configured class, that class is used directly.  
2. **Trained email classifier:** If there is no direct match, the local `EmailClassifier` classifies the appointment title.  
3. **Validation via participant folder:** The interface checks whether emails or folders for the participant exist in the predicted class.  
4. **Ollama fallback:** If no reliable class is found, the local Ollama model chooses from the allowed classes.  
5. **Fallback `Other`:** If no method succeeds, `Other` is used.  

This order prevents a semantically similar but incorrect appointment title from pointing to the wrong class folder.

## Finding participants and folders

For each invited person, name and email address are extracted from the appointment data. The lastname is handled using the same robust logic as in the email workflow:

- greedy matching between display name and email local part,  
- fallback to dot-separated email components,  
- normalization of umlauts and special characters,  
- prioritization of unambiguous folders in the detected class.  

If no matching folder exists in the detected class, the interface searches the other configured class paths. A student folder found there also corrects the displayed email class and class folder. The Inbox and SentItems lists then use this corrected class as well, ensuring that every part of the appointment view uses the same archive context.

## Displayed information

After selecting an appointment, the interface typically shows:

- detected email class and its class folder,  
- matching person or student folder,  
- `.emails_summary.md` for the folder,  
- recent emails in Inbox and SentItems,  
- existing or newly generated profile,  
- buttons for opening folders and emails directly.  

If several people are invited, a dropdown lets you switch the conversation partner. Summary, profile, and email lists are then reloaded for the selected person.

## Summary updates

If no `.emails_summary.md` exists or if it is older than the newest emails, the interface can update the summary. It reads the email history of the matched folder and uses the local LLM to condense it into a structured summary.

This summary is useful for meeting preparation and is also used as context in the [Email Workflow](email-workflow.md).

## Intelligent appointment booking in the email workflow

Appointment management is also integrated into the **“Write reply”** action of the email workflow:

1. The LLM detects general appointment requests, concrete meeting proposals, or confirmations.  
2. The system checks `data/appointments.md` for conflicts.  
3. If the slot is free, a calendar appointment is created via `manage_calendar_appointment`.  
4. If there is a conflict or the request is general, the system reads free slots from `data/free_slots.md`.  
5. The reply contains suitable suggestions or a confirmation.  

All appointments are processed in the `Europe/Berlin` timezone. The default duration is 30 minutes unless a specific workflow defines otherwise.

## Typical use

1. Export Outlook appointments and free slots.  
2. Start NiceGUI:  

```bash
python scripts/email_class_gui_nicegui.py
```

3. Open the **“Weekly Appointments & Profile”** tab.  
4. Select an appointment.  
5. If several people are involved, select the conversation partner.  
6. Review summary, recent emails, and profile.  
7. Open the folder or email directly if needed.  

## Troubleshooting

| Problem | Cause | Solution |
|---|---|---|
| No appointments visible | `data/appointments.md` is missing or outdated. | Run the Outlook export again. |
| Wrong class detected | Appointment title is ambiguous. | Mention the class explicitly in the title or check `classifier_paths.yaml`. |
| No student folder found | Name/email does not match the folder structure. | Check archive paths and name normalization. |
| Summary is missing | Not generated yet or outdated. | Update the summary from the interface. |
| Profile is missing | No profile exists for the email address yet. | Generate it from the interface or run `mcp-uni profiles update --email ...`. |

## Related pages

- [Email Workflow](email-workflow.md)  
- [Email Search](email-search.md)  
- [Person Profiles](profiles.md)  
- [Outlook Macros](outlook-macros.md)  
- [Configuration](../configuration.md)  
