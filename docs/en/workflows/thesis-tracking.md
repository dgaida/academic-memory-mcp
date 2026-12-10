# Workflow: Track Theses

This workflow describes how MCP University supports student theses, final submissions, and colloquium appointments in the local working context.

## Goal

Theses should not be managed merely as individual files. The system connects emails, submissions, attachments, appointments, person profiles, and local folder structures into a traceable supervision history.

## Input data

- emails about Bachelor and Master theses.  
- final PDF submissions and attachments.  
- local student and semester folders.  
- ontology entries for persons, theses, and examination roles.  
- Outlook appointments for colloquia.  

## Process

```mermaid
flowchart TD
    Mail[Thesis-related email] --> Classifier[Email classification]
    Classifier --> Archive[Archive in matching student folder]
    Archive --> Metadata[Update metadata and ontology]
    Metadata --> Submission{Final submission?}
    Submission -- No --> Profile[Update profile]
    Submission -- Yes --> Calendar[Prepare colloquium appointment]
    Calendar --> Protocol[Protocol/form workflow]
```

## Typical actions

- classify an email as Bachelor or Master thesis related.  
- save attachments.  
- detect final submission.  
- create a task or calendar entry.  
- prepare a colloquium.  
- use external form or protocol tools.  

## Relevant commands

```bash
python scripts/process_sorted_emails.py
mcp-uni search "Bachelor thesis colloquium"
```

## Result

The workflow supports:

- consistent archiving of emails and attachments.  
- better overview of active theses.  
- preparation of colloquium appointments.  
- traceable linking of person, thesis, submission, and appointment.  

## Quality control

Check especially:

- whether the thesis was assigned to the correct person.  
- whether attachments were saved completely.  
- whether the email class is correct.  
- whether appointments use the correct timezone and duration.  
- whether external forms were pre-filled correctly.  

## Further reading

- [Action 3 - task for reading attachment](../usage/actions/action-5-aufgabe-kalender.md)  
- [Action 4 - colloquium appointment](../usage/actions/action-6-kolloquium-termin.md)  
- [Ontology & aliases](../usage/ontology-learning.md)  
- [Appointment management](../usage/appointment-management.md)  
