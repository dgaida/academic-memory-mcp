# Quickstart: First Result in 15 Minutes

This page takes you from a local checkout to your first search and local MCP server. It is intended as a compact entry point; detailed topics are covered in the linked manual pages.

## Goal

At the end of this quickstart, you can:

- install MCP University locally.  
- create a minimal configuration.  
- index a first document folder.  
- run local search.  
- start the MCP server for compatible AI clients.  

## Prerequisites

- Python 3.10 or newer.  
- An activated Python environment, preferably the Conda environment `mcp-university`.  
- A local Ollama instance with the default model `gemma4:e2b` or another model configured in `config/models.yaml`.  
- Access to local document folders containing PDF, DOCX, Markdown, text, MSG, or EML files.  
- Optional: Outlook on Windows if you want to use email export, macros, and calendar functions.  

## Step 1: Prepare the repository

```bash
git clone https://github.com/dgaida/academic-memory-mcp.git
cd academic-memory-mcp
```

If you use Conda:

```bash
conda env create -f environment.yml
conda activate mcp-university
```

Alternatively, you can use an existing Python environment.

## Step 2: Install the package locally

```bash
pip install -e .
```

This makes the Python packages and the `mcp-uni` CLI available locally.

## Step 3: Create the configuration

Copy the example configuration files and adapt the paths to your local environment.

```bash
cp config/user.yaml.example config/user.yaml
cp .env.example .env
```

Then open at least `config/user.yaml` and enter your name, primary university email address, and email aliases. Also check the folder configuration in `config/folders.yaml` or the configuration file you use.

More details: [Configuration](configuration.md).

## Step 4: Check Ollama

Start Ollama and pull the default model if it is not available yet.

```bash
ollama pull gemma4:e2b
curl http://localhost:11434/api/tags
```

If you use a different model, configure it in `config/models.yaml`.

## Step 5: Build the first index

```bash
mcp-uni index
```

The indexing run scans the configured folders, parses supported file types, updates metadata, and builds the local search base.

## Step 6: Run your first search

```bash
mcp-uni search "Bachelor thesis topic machine learning"
```

If no results appear, first check the folder paths, supported file extensions, and whether the indexing run completed successfully.

## Step 7: Start the MCP server

```bash
mcp-uni serve-mcp
```

The server exposes local tools for compatible MCP clients. Typical tools support search, database access, summaries, calendar actions, and email-related workflows.

## Optional: Start an email GUI

For local quick email search:

```bash
python scripts/email_search_gui.py
```

For sorting, classifying, and reviewing pre-sorted emails:

```bash
python scripts/process_sorted_emails.py
```

## What next?

<div class="grid cards" markdown>

-   :material-email-fast:{ .lg .middle } __Email workflow__  

    Learn how incoming emails are classified, archived, and answered.

    [:octicons-arrow-right-24: Email workflow](usage/email-workflow.md)

-   :material-magnify:{ .lg .middle } __Local search__  

    Understand indexing, hybrid search, and the RAG process.

    [:octicons-arrow-right-24: Indexing details](usage/indexing-details.md)

-   :material-shield-lock:{ .lg .middle } __Privacy__  

    See which data stays local and how offline-first processing is implemented.

    [:octicons-arrow-right-24: Privacy & Offline-First](privacy.md)

-   :material-tools:{ .lg .middle } __Reference__  

    Find central CLI commands, scripts, and MCP tools.

    [:octicons-arrow-right-24: CLI reference](reference/cli.md)

</div>
