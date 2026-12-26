# Optionale globale Dokumentensuche

## Aktueller Zweck

Der globale Dokumentindex unter `data/indexes/qdrant/` wird durch `mcp-uni index` aus den allgemeinen Ordnern in `config/folders.yaml` aufgebaut. Der Crawler parst Dateien, erzeugt LLM-Zusammenfassungen und indexiert überwiegend diese Zusammenfassungen. Zugriff bieten:

- `mcp-uni search`,  
- das MCP-Tool `search_documents`,  
- der interne Agent.  

## Abgrenzung

Dieser Index wird **nicht** zur automatischen Beantwortung klassifizierter E-Mails verwendet. Dafür existieren die enger abgegrenzten [Memory-Indizes](../knowledge/memory-index.md). Er gehört deshalb nicht zum primären Einstieg und ist keine Voraussetzung für den E-Mail-Workflow.

## Wann ist er sinnvoll?

Er kann sinnvoll sein, wenn Sie über einen MCP-Client oder die CLI eine freie, klassenübergreifende Suche über viele lokale Dateien benötigen. Beispiele sind das Wiederfinden eines Projektdokuments oder eine agentenbasierte Recherche außerhalb des E-Mail-Workflows.

## Warum steht er auf dem Prüfstand?

- Es gibt derzeit keine prominente eigene Suchoberfläche dafür.  
- Er dupliziert Teile der Memory-Infrastruktur.  
- Zusammenfassungen statt Originalchunks können Detailfragen schlechter beantworten.  
- Die optionale `qmd`-Vorschaltung besitzt einen anderen Suchbestand als der lokale Qdrant-Pfad und erschwert das mentale Modell.  

Empfehlung: Die Funktion vorerst als optionale CLI-/MCP-Funktion behalten, aber nicht als Kernversprechen dokumentieren. Vor einem Rückbau sollte geprüft werden, ob `search_documents` tatsächlich von MCP-Clients oder dem internen Agenten genutzt wird. Falls nicht, können globaler Crawler-Index, `mcp-uni search` und `search_documents` in einem eigenen Änderungsvorhaben entfernt oder auf die Memory-Indizes umgestellt werden.
