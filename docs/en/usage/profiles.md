# Knowledge Base and People

The knowledge base of the MCP University Memory System connects person profiles, email histories, folder summaries, and a local knowledge graph. This allows the system to consider not only individual emails or files, but also relationships between people, modules, theses, responsibilities, and previous agreements.

## Components

| Component | Purpose |
|---|---|
| Person profiles | Compact profiles for students, faculty, and contacts. |
| Email summaries | Overview of previous communication in a person or student folder. |
| TH personnel database | Local database with people, institutes, faculties, and roles. |
| Knowledge graph | Relationships between people, modules, examination regulations, and organizational units. |
| Ontology and aliases | Normalization of different spellings and terms. |

## Person profiles

A profile is a Markdown file containing individually relevant information about a person. It provides context for email replies, appointment preparation, and agent queries.

Typical contents include:

- role and affiliation,  
- preferred salutation (`Du` or `Sie`),  
- known email addresses,  
- first and latest contacts,  
- relevant projects, theses, or modules,  
- open points or recurring topics,  
- notes on communication style.  

Profiles are stored in the configured profile path by default, for example under `D:\Steckbriefe\<email>.md`.

## Creation and updates

Profiles can be created automatically or manually.

### Automatic creation

The system creates or updates profiles in several workflows:

- when processing an email in the [Email Workflow](email-workflow.md),  
- when selecting a person in [Appointment Management](appointment-management.md),  
- in the email class GUI when a profile is missing,  
- during explicit updates via the CLI.  

For performance and context-size reasons, at most the 100 newest emails of a person are considered. For existing profiles, the system preferably processes new emails since the last update.

### Manual CLI updates

Update all profiles:

```bash
mcp-uni profiles update
```

Update one specific profile:

```bash
mcp-uni profiles update --email student@example.com
```

With debug logging:

```bash
mcp-uni profiles update --email student@example.com --debug
```

## Determining salutation

The preferred salutation is not guessed from a single email. The system analyzes targeted individual direct communication:

1. The last four emails sent directly from the user to the person.  
2. The last four emails sent directly from the person to the user.  
3. Bulk emails such as “Liebe Kolleg*innen” or “Hallo zusammen” are ignored.  
4. If there are not enough direct emails, a conservative fallback is used.  

The result is stored in the profile and considered when generating replies.

## TH personnel database

The local personnel database `th_personal.db` contains information about people and organizational units at TH Köln. It provides the foundation for responsibilities, roles, and institutional context.

### Crawling personnel data

```bash
python -m th_personal_graph.scripts.crawl_th_koeln_persons --faculty "Fakultät für Informatik und Ingenieurwissenschaften"
```

Useful options:

```bash
python scripts/crawl_th_koeln_persons.py --list-faculties
python scripts/crawl_th_koeln_persons.py --list-institutions
python scripts/crawl_th_koeln_persons.py --crawl-all both
```

### Extracting MOCOGI data

```bash
python -m th_personal_graph.scripts.extract_mocogi_data
```

This process imports study programs, examination regulations, modules, module coordinators, and examiners, and links them with people in the graph.

## Knowledge graph

The knowledge graph makes relationships explicit, for example:

- person teaches module,  
- person belongs to institute or faculty,  
- module belongs to study program or examination regulation,  
- person is examiner, supervisor, or contact,  
- alias points to canonical name.  

Build the graph:

```bash
mcp-uni graph build
```

Visualize the graph:

```bash
mcp-uni graph visualize
```

Optionally filtered:

```bash
mcp-uni graph visualize --filter "Informatik"
```

More details are available in the [TH Personal Graph](../packages/th-personal-graph/index.md) package section.

## Interaction with email and appointments

```mermaid
graph TD
    A[Email archive] --> B[PersonProfiler]
    C[TH personnel database] --> B
    D[Knowledge graph] --> B
    B --> E[Profile]
    E --> F[Email reply]
    E --> G[Appointment preparation]
    E --> H[MCP agent]
```

- In the email workflow, profiles provide tone, salutation, and previous agreements.  
- In appointment management, they help quickly understand conversation partners.  
- The MCP server can access stored information through context tools.  
- Email search can display or generate profiles.  

## Tracking and storage locations

| File/location | Meaning |
|---|---|
| `D:\Steckbriefe\<email>.md` or configured profile path | Person profile. |
| `data/profiles_tracking.db` | Tracks which emails were processed for profiles. |
| `data/th_koeln/` | Crawled Markdown files from TH personnel data. |
| `th_personal.db` | Local personnel database. |
| `ontology.yaml` | Allowed node types, relation types, and priorities. |

## Quality notes

- Profiles are helpful context, not an official source.  
- Sensitive data should remain local.  
- If salutation is unclear, prefer a conservative wording.  
- Automatically generated profiles should be briefly reviewed for important cases.  
- Alias and ontology rules help prevent duplicate person or module names.  

## Troubleshooting

| Problem | Solution |
|---|---|
| Profile is not generated | Check whether emails for the address exist in the configured paths. |
| Wrong salutation | Check direct individual emails; bulk emails are ignored, but little data can still cause uncertainty. |
| Person appears twice in the graph | Check alias rules in `ontology.yaml` or the alias table. |
| Graph visualization is empty | Crawl personnel data first or build the graph with `mcp-uni graph build`. |
| Profile is outdated | Run `mcp-uni profiles update --email ...`. |

## Related pages

- [Email Workflow](email-workflow.md)  
- [Appointment Management](appointment-management.md)  
- [Email Search](email-search.md)  
- [Ontology & Aliases](ontology-learning.md)  
- [TH Personal Graph](../packages/th-personal-graph/index.md)  
