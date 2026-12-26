# Optional global document search

## Current purpose

`mcp-uni index` builds the global document index at `data/indexes/qdrant/` from general folders in `config/folders.yaml`. The crawler parses files, generates LLM summaries, and predominantly indexes those summaries. It is exposed through:

- `mcp-uni search`;  
- the `search_documents` MCP tool;  
- the internal agent.  

## Scope

This index is **not** used to answer classified emails automatically. Narrower [Memory indexes](../knowledge/memory-index.md) serve that purpose. Global search is therefore not part of the primary onboarding path and is not required for email replies.

## When is it useful?

It can be useful for free, cross-class search across many local files through an MCP client or the CLI—for example, locating a project document or running agent research outside the email workflow.

## Why is it under review?

- It currently has no prominent dedicated search interface.  
- It duplicates parts of the Memory infrastructure.  
- Summaries rather than original chunks may answer detailed questions poorly.  
- The optional `qmd` layer searches a different collection than the local Qdrant path, complicating the mental model.  

Recommendation: retain it temporarily as an optional CLI/MCP feature, but do not present it as a core promise. Before removal, verify whether MCP clients or the internal agent actually use `search_documents`. If not, a separate change can remove the global crawler index, `mcp-uni search`, and `search_documents`, or redirect them to Memory indexes.
