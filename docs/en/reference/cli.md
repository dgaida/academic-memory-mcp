# CLI Reference

This page summarizes the most important command-line commands. The actual availability of individual options depends on the installed version; if needed, also check the help output of the respective command.

```bash
mcp-uni --help
```

## `mcp-uni index`

Builds or updates the local index.

```bash
mcp-uni index
```

Typical usage:

- after changing folder configuration.  
- after adding new documents.  
- before larger search or RAG workflows.  

Related pages:

- [Use local search](../workflows/local-search.md)  
- [Indexing details](../usage/indexing-details.md)  

## `mcp-uni search`

Searches the local knowledge base.

```bash
mcp-uni search "Bachelor thesis topic machine learning"
```

Good search queries combine person, topic, document type, or process term.

Examples:

```bash
mcp-uni search "colloquium final submission Master thesis"
mcp-uni search "exam regulations internship project deadline"
mcp-uni search "student asks about Bachelor thesis registration"
```

## `mcp-uni serve-mcp`

Starts the local MCP server.

```bash
mcp-uni serve-mcp
```

The server exposes tools for compatible MCP clients. Use this mode when an agent should access local search, metadata, or defined actions.

Related pages:

- [Connect an MCP agent](../workflows/mcp-agent.md)  
- [MCP integration](../usage/mcp.md)  
- [MCP tools](mcp-tools.md)  

## Help and diagnostics

Many commands support help output:

```bash
mcp-uni --help
mcp-uni index --help
mcp-uni search --help
mcp-uni serve-mcp --help
```

If a command fails, first check:

1. Is the correct Python or Conda environment active?  
2. Did `pip install -e .` complete successfully?  
3. Are configuration files present?  
4. Is Ollama running if an LLM is required?  
5. Are local paths in `config/*.yaml` correct?  

## Further reading

- [Quickstart](../quickstart.md)  
- [Configuration](../configuration.md)  
- [Troubleshooting](../troubleshooting.md)  
