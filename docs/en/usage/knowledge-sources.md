# Knowledge sources for email replies

The `EmailController` can combine multiple knowledge sources for a classified email. They do not replace one another: each serves a different purpose, and all retrieved context is passed to the reply LLM.

## Sources and purpose

| Source | Configuration/storage | Retrieval | Best suited for |
|---|---|---|---|
| OKF bundle | `config/classifier_memory_paths.yaml`, adjacent `okf/` folder | BM25 over definitions, concepts, tables, entities, and source documents | concise rules, definitions, tables, and traceable provenance |
| Memory vector index | Memory paths in `config/classifier_memory_paths.yaml`; index in `data/memory/<Index>` | three LLM-generated questions, semantic search, top-three chunks | paraphrases, synonyms, and details from original documents |
| Web source | `config/web_sources.yaml`; cache in `data/cache/web_sources/<Class>/cache.json` | BM25 over crawled pages and linked PDFs | current official or public information |
| Conversation and person context | email archive, folder summaries, persona, and skills | direct prompt context | conversation continuity, form of address, tone, and workflow rules |

Classifier training and test data is not a factual source for reply text. It only helps assign an email class.

## Order and conflicts

The technical retrieval order is OKF, Memory vector index, then web cache. All successful results are combined. Retrieval order is **not** authority order. For conflicting facts, the prompt specifies:

1. current official web source,  
2. OKF artifact,  
3. original Memory chunk.  

This assumes that `web_sources.yaml` contains a trustworthy official source. Draft replies still require human review.

## Configuration

```yaml
# config/classifier_memory_paths.yaml
class_paths:
  PAV_Divers: "D:/TH_Koeln/PAV/Memory"
  PAV_Anerkennung: "D:/TH_Koeln/PAV/okf"
```

Both forms identify the same knowledge collection. `.../Memory` implies `.../okf`, and `.../okf` implies `.../Memory`. Multiple classes may share a collection. Build the vector index with `mcp-uni memory update`.

### Web sources

```yaml
# config/web_sources.yaml
PAV_Divers:
  url: "https://recht.nrw.de/taxonomy/term/31126"
  name: "Higher Education Act NRW"
```

The first request crawls the page and a limited number of subpages and PDFs. Subsequent requests normally use the local cache.

## OKF model and privacy

OKF generation defaults to the **KI Connect cloud provider** using `openai-gpt-5.6-sol` (GPT-5.6 Sol). The complete contents of processed Memory documents are sent to KI Connect for knowledge extraction. Only place documents in Memory whose cloud processing is permitted. Personal, private, secret, or otherwise confidential content must not be processed with this default unless the necessary legal basis and approval exist.

Configure the provider, model, and optional endpoint in `config/models.yaml`:

```yaml
okf:
  provider: "kiconnect"
  model: "openai-gpt-5.6-sol"
  base_url: null
```

For local-only processing, select Ollama instead:

```yaml
okf:
  provider: "ollama"
  model: "gemma4:e2b"
  base_url: "http://localhost:11434"
```

The watchdog and manual generation script both use this section. `OKF_API_CHOICE`, `OKF_LLM`, and `OKF_OLLAMA_HOST` can temporarily override the YAML settings. The OKF `generated_by` field records the model but does not prove where it ran; `okf.provider` determines whether processing is local or cloud-based.

## Why retain both vector search and OKF?

- Vector search preserves detailed passages and finds semantic paraphrases.  
- OKF condenses knowledge into traceable definitions, concepts, and tables.  
- OKF extraction can omit information or structure it incorrectly.  
- Using only OKF would therefore reduce source coverage.  

Recommendation: use both local sources. OKF is especially useful for small structured rule sets, while vector search remains valuable for large or heterogeneous collections.

## Watchdog

Run `mcp-uni watch`. For a local live view of the queue, current task, and persistently indexed Memory chunks, start the NiceGUI interface:

```bash
mcp-uni watch --gui
```

The interface is available at `http://127.0.0.1:8088` by default. Use `--host`, `--port`, and `--no-open-browser` to control its bind address, port, and automatic browser launch. It displays recursive summary tasks, Memory indexing operations, and OKF rebuilds. For Memory files processed since startup, it shows exactly the chunks stored in Qdrant and BM25 below `data/memory/<index-name>/`, including model, chunk size, overlap, target index, and status. The GUI creates no separate preview chunks.

The Watchdog monitors every unique Memory folder in `classifier_memory_paths.yaml`. New and changed supported files replace their previous chunks in the class-specific Memory index; deletions remove them. A PDF change additionally triggers a complete rebuild of the affected OKF bundle after debouncing. A rebuild is intentional because the current OKF pipeline cannot reliably update and delete individual artifacts incrementally.

At startup, the watchdog prints coarse counts for monitored folders, Memory folders, and existing OKF bundles. Further messages report detected changes and update outcomes.

On the first start, missing OKF bundles are also queued automatically when a configured `Memory` folder contains at least one PDF and `okf/index.md` does not exist yet. The build runs after the normal debounce period.

!!! note "Current file types"
    OKF currently processes PDF files. Other Memory file types supported by vector search do not yet produce OKF artifacts.
