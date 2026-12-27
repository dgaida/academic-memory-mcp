# Email reply process

The system does not generate a reply solely from the text of one email. It first tries to understand the request, consults suitable background information, and also considers the calendar for appointment-related messages. The result is a draft that you review and, if necessary, edit in NiceGUI.

```mermaid
sequenceDiagram
    participant Mail as Incoming email
    participant Classifier
    participant Questions as Query LLM
    participant Memory as Memory index
    participant OKF
    participant Web as Web cache
    participant Calendar
    participant Reply as Reply LLM
    participant GUI as NiceGUI

    Mail->>Classifier: subject, body, attachments
    Classifier-->>Questions: topic class
    Questions-->>Memory: up to 3 questions
    Questions-->>OKF: same questions
    Questions-->>Web: same questions
    Memory-->>Reply: up to 3 unique chunks
    OKF-->>Reply: structured hits
    Web-->>Reply: current hits
    Classifier-->>Calendar: check when appointment-related
    Calendar-->>Reply: appointments or free time slots
    Reply-->>GUI: reply draft
```

## What does the diagram show?

1. **Understand the email:** The subject, message body, and attachments help assign the request to a topic class. For example, the system can recognize whether the message concerns an examination, a thesis, or an appointment request.  
2. **Find suitable knowledge:** The system derives a few focused questions from the request and uses them to search only the relevant domain sources.  
3. **Consider the calendar when needed:** If the message contains an appointment request, a concrete proposal, or a confirmation, existing appointments or available time slots are included.  
4. **Draft the reply:** The incoming email, previous context, suitable evidence, and calendar information where relevant are combined into a reply draft.  
5. **Review the draft:** The draft appears in NiceGUI. You decide whether to accept, edit, or discard it. An automatically generated reply is not sent without review.  

## How is the calendar considered?

Calendar handling becomes relevant when the email refers to an appointment:

- **General appointment request:** If no time has been specified, the reply can suggest suitable available slots.  
- **Concrete appointment proposal:** A stated date and time are checked against existing calendar entries.  
- **Appointment confirmation:** If the confirmed time is available, the appointment can be prepared or entered in Outlook according to the selected action and configuration.  
- **Scheduling conflict:** If the requested time is already occupied, the draft offers available alternatives instead of simply confirming it.  

This keeps the written reply consistent with the actual calendar situation. Calendar changes are more than text generation, so review both the reply draft and any prepared calendar entry before completing the process.

## Result

The final reply aims to combine four perspectives:

- the specific request in the new email,  
- previous agreements and known information about the person,  
- relevant and preferably current domain information,  
- actual calendar availability for appointment-related messages.  

The information used and processing steps remain traceable in the process traces. If a draft is unsuitable, you can therefore inspect which sources or calendar information were considered.

## Technical details

??? info "Show technical details"
    `config/classifier_memory_paths.yaml` maps the topic class to an index name. Only `data/memory/<index-name>/` is opened for this Memory retrieval. Global document search is not involved.

    Process traces persist all source queries and selected chunks and expose them in NiceGUI. This makes the information entering the reply context traceable.

    For conflicting sources, the prompt prioritizes current official web sources, then OKF artifacts, then Memory chunks. The draft still requires review.

For more detail, see [Retrieval and RAG](retrieval.md), [Email workflow](../usage/email-workflow.md), and [Appointment management](../usage/appointment-management.md).
