# Domain-grounded email replies

The email workflow combines classification, domain retrieval, and human review. Its primary purpose is not general file search, but selecting relevant original passages for a specific message.

1. Parse and classify the email.  
2. Generate up to three domain questions.  
3. Search the class-specific [Memory index](../knowledge/memory-index.md), OKF bundle, and optional web sources.  
4. Add the best evidence to the prompt.  
5. Generate and review the reply draft in NiceGUI.  

Continue with [Reply process](process.md) and [Retrieval and RAG](retrieval.md).
