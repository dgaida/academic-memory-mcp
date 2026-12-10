# Workflow: Prepare a Meeting

This workflow shows how MCP University combines appointments, person profiles, email histories, and local documents so that meetings and office hours can be prepared efficiently.

## Goal

Before a meeting, you should quickly see:

- who participates.  
- which previous emails and topics are relevant.  
- which documents, theses, or tasks belong to the meeting.  
- whether open questions, deadlines, or next steps are known.  

## Input data

- Outlook appointments and participants.  
- local email archives.  
- person profiles and dossiers.  
- thesis and project documents.  
- metadata from SQLite and local search results.  

## Process

```mermaid
flowchart TD
    Calendar[Outlook appointment] --> Attendees[Identify participants]
    Attendees --> Profiles[Load person profiles]
    Profiles --> MailHistory[Search email history]
    Profiles --> Documents[Find relevant documents]
    MailHistory --> Briefing[Meeting briefing]
    Documents --> Briefing
    Briefing --> User[User preparation]
```

## Typical usage

1. Export or update Outlook data and email archives.  
2. Update the index.  
3. Create or update person profiles.  
4. Review appointment-related information in profiles or search.  

```bash
mcp-uni index
python scripts/email_search_gui.py
```

## Result

The workflow provides a compact briefing with:

- known contact data and roles.  
- recent relevant emails.  
- active theses or projects.  
- potential open points.  
- links to local files and emails.  

## Notes

- Bulk emails should not be overvalued when determining individual salutation preferences.  
- Person profiles should be updated regularly, but only with locally available and authorized data.  
- Before sensitive meetings, automatically generated summaries should be reviewed manually.  

## Further reading

- [Appointment management](../usage/appointment-management.md)  
- [Person profiles](../usage/profiles.md)  
- [Email search](../usage/email-search.md)  
- [Privacy & Offline-First](../privacy.md)  
