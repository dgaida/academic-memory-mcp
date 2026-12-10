# Workflow: Reply to Email

This workflow describes how MCP University processes incoming emails, generates context-aware draft replies, and leaves the final decision to the human user.

## Goal

Incoming emails should not be viewed in isolation. The system connects the message with previous emails, student information, theses, attachments, local documents, and known workflows.

## Input data

- MSG or EML files from Outlook.  
- sender, recipients, subject, timestamp, and attachments.  
- local training and classification data for the email classifier.  
- person profiles and ontology entries.  
- relevant documents from the local search index.  

## Components involved

- `mcp_university/parser/` for email and attachment extraction.  
- email classifier for action and topic classes.  
- person profiler for background information.  
- local summarizer via Ollama.  
- Gradio GUI for review, correction, and sending decisions.  

## Process

```mermaid
sequenceDiagram
    participant Outlook
    participant Parser
    participant Classifier
    participant Profiler
    participant LLM
    participant GUI
    participant User

    Outlook->>Parser: provide MSG/EML file
    Parser->>Classifier: extract text, subject, and attachments
    Classifier->>Profiler: determine person and context
    Profiler->>LLM: pass relevant history and documents
    LLM->>GUI: suggest draft reply and action
    GUI->>User: review, correct, archive, or send
```

## Typical command

```bash
python scripts/process_sorted_emails.py
```

## Result

Depending on classification and user decision, the workflow produces:

- a draft reply.  
- an archived email.  
- saved attachments.  
- updated person profiles.  
- optional calendar or task actions.  

## Quality control

Draft replies are suggestions. Always check:

- factual correctness.  
- tone and salutation.  
- personal data.  
- attached or referenced files.  
- whether archiving or replying is appropriate.  

## Common problems

| Symptom | Likely cause | Solution |
|---|---|---|
| Email is classified incorrectly | training data incomplete or class ambiguous | check training data and manually correct the classification |
| Attachments are missing | export or path configuration incomplete | check Outlook macro and target folders |
| Reply is too generic | context not indexed or person unknown | update index and check person profile |

## Further reading

- [Email workflow in the manual](../usage/email-workflow.md)  
- [Email search](../usage/email-search.md)  
- [Action 1 - Write reply](../usage/actions/action-1-antwort-schreiben.md)  
- [Email classifier](../packages/email-classifier/index.md)  
