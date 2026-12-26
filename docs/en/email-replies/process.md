# Email reply process

```mermaid
sequenceDiagram
    participant Mail as Incoming email
    participant Classifier
    participant Questions as Query LLM
    participant Memory as Memory index
    participant OKF
    participant Web as Web cache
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
    Reply-->>GUI: reply draft
```

`config/classifier_memory_paths.yaml` maps the topic class to an index name. Only `data/memory/<index-name>/` is opened for this Memory retrieval. Global document search is not involved.

Process traces persist all source queries and selected chunks and expose them in NiceGUI. This makes the information entering the reply context traceable.

For conflicting sources, the prompt prioritizes current official web sources, then OKF artifacts, then Memory chunks. The draft still requires review.
