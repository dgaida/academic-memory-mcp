# Wissensbasis und Personen

Die Wissensbasis des MCP University Memory Systems verbindet Personen-Steckbriefe, E-Mail-Verläufe, Ordnerzusammenfassungen und einen lokalen Wissensgraphen. Dadurch kann das System nicht nur einzelne E-Mails oder Dateien finden, sondern Beziehungen zwischen Personen, Modulen, Abschlussarbeiten, Zuständigkeiten und bisherigen Absprachen berücksichtigen.

## Bestandteile

| Bestandteil | Zweck |
|---|---|
| Personen-Steckbriefe | Kompakte Profile zu Studierenden, Lehrenden und Kontakten. |
| E-Mail-Zusammenfassungen | Überblick über bisherige Kommunikation in einem Personen- oder Studierendenordner. |
| TH-Personaldatenbank | Lokale Datenbank mit Personen, Instituten, Fakultäten und Rollen. |
| Wissensgraph | Beziehungen zwischen Personen, Modulen, Prüfungsordnungen und Organisationseinheiten. |
| Ontologie und Aliase | Vereinheitlichung unterschiedlicher Schreibweisen und Begriffe. |

## Personen-Steckbriefe

Ein Steckbrief ist eine Markdown-Datei mit individuell relevanten Informationen über eine Person. Er dient als Kontext für E-Mail-Antworten, Terminvorbereitung und Agentenabfragen.

Typische Inhalte sind:

- Rolle und Zugehörigkeit,  
- bevorzugte Anrede (`Du` oder `Sie`),  
- bekannte E-Mail-Adressen,  
- erste und letzte Kontakte,  
- relevante Projekte, Abschlussarbeiten oder Module,  
- offene Punkte oder wiederkehrende Themen,  
- Hinweise zum Kommunikationsstil.  

Die Steckbriefe werden standardmäßig im konfigurierten Profilpfad gespeichert, z. B. unter `D:\Steckbriefe\<email>.md`.

## Erstellung und Aktualisierung

Steckbriefe können automatisch oder manuell erzeugt werden.

### Automatisch

Das System erzeugt oder aktualisiert Steckbriefe in mehreren Workflows:

- beim Verarbeiten einer E-Mail im [E-Mail Workflow](email-workflow.md),  
- beim Auswählen einer Person in der [Terminverwaltung](appointment-management.md),  
- in der E-Mail-Klassen-GUI, wenn ein Profil noch fehlt,  
- bei expliziter Aktualisierung über die CLI.  

Aus Performance- und Kontextgründen werden maximal die 100 neuesten E-Mails einer Person berücksichtigt. Bei bestehenden Steckbriefen werden bevorzugt neue E-Mails seit der letzten Aktualisierung verarbeitet.

### Manuell über CLI

Alle Profile aktualisieren:

```bash
mcp-uni profiles update
```

Ein bestimmtes Profil aktualisieren:

```bash
mcp-uni profiles update --email student@example.com
```

Mit Debug-Logging:

```bash
mcp-uni profiles update --email student@example.com --debug
```

## Bestimmung der Anrede

Die bevorzugte Anrede wird nicht nur aus einer einzelnen E-Mail geraten. Das System analysiert gezielt individuelle Direktkommunikation:

1. Die letzten vier direkt vom Nutzer an die Person gesendeten E-Mails.  
2. Die letzten vier direkt von der Person an den Nutzer gesendeten E-Mails.  
3. Sammelmails wie „Liebe Kolleg*innen“ oder „Hallo zusammen“ werden ignoriert.  
4. Wenn keine ausreichenden direkten Mails vorliegen, wird ein konservativer Fallback verwendet.  

Das Ergebnis wird im Steckbrief gespeichert und beim Generieren von Antworten berücksichtigt.

## TH-Personaldatenbank

Die lokale Personaldatenbank `th_personal.db` enthält Informationen über Personen und Organisationseinheiten der TH Köln. Sie dient als Grundlage für Zuständigkeiten, Rollen und institutionelle Zusammenhänge.

### Personaldaten crawlen

```bash
python -m th_personal_graph.scripts.crawl_th_koeln_persons --faculty "Fakultät für Informatik und Ingenieurwissenschaften"
```

Nützliche Optionen:

```bash
python scripts/crawl_th_koeln_persons.py --list-faculties
python scripts/crawl_th_koeln_persons.py --list-institutions
python scripts/crawl_th_koeln_persons.py --crawl-all both
```

### MOCOGI-Daten extrahieren

```bash
python -m th_personal_graph.scripts.extract_mocogi_data
```

Dieser Prozess importiert Studiengänge, Prüfungsordnungen, Module, Modulverantwortliche sowie Prüfende und verknüpft sie mit Personen im Graphen.

## Wissensgraph

Der Wissensgraph macht Beziehungen explizit, z. B.:

- Person lehrt Modul,  
- Person gehört zu Institut oder Fakultät,  
- Modul gehört zu Studiengang oder Prüfungsordnung,  
- Person ist Prüfer, Betreuer oder Ansprechpartner,  
- Alias verweist auf kanonischen Namen.  

Graph aufbauen:

```bash
mcp-uni graph build
```

Graph visualisieren:

```bash
mcp-uni graph visualize
```

Optional gefiltert:

```bash
mcp-uni graph visualize --filter "Informatik"
```

Weitere Details stehen im Paketbereich [TH Personal Graph](../packages/th-personal-graph/index.md).

## Zusammenspiel mit E-Mail und Terminen

```mermaid
graph TD
    A[E-Mail-Archiv] --> B[PersonProfiler]
    C[TH-Personaldatenbank] --> B
    D[Wissensgraph] --> B
    B --> E[Steckbrief]
    E --> F[E-Mail Antwort]
    E --> G[Terminvorbereitung]
    E --> H[MCP-Agent]
```

- Im E-Mail-Workflow liefern Steckbriefe Tonalität, Anrede und bisherige Absprachen.  
- In der Terminverwaltung helfen sie, Gesprächspartner schnell einzuordnen.  
- Der MCP-Server kann über Kontext-Tools auf gespeicherte Informationen zugreifen.  
- Die E-Mail-Suche kann Profile anzeigen oder generieren.  

## Tracking und Speicherorte

| Datei/Ort | Bedeutung |
|---|---|
| `D:\Steckbriefe\<email>.md` oder konfigurierter Profilpfad | Personen-Steckbrief. |
| `data/profiles_tracking.db` | Nachverfolgung, welche E-Mails für Profile verarbeitet wurden. |
| `data/th_koeln/` | gecrawlte Markdown-Dateien aus TH-Personaldaten. |
| `th_personal.db` | lokale Personaldatenbank. |
| `ontology.yaml` | erlaubte Knotentypen, Beziehungstypen und Prioritäten. |

## Qualitätshinweise

- Steckbriefe sind Hilfskontext, keine amtliche Quelle.  
- Sensible Daten sollten nur lokal verarbeitet werden.  
- Bei unklarer Anrede ist eine konservative Formulierung vorzuziehen.  
- Automatisch erzeugte Profile sollten bei wichtigen Vorgängen kurz geprüft werden.  
- Alias- und Ontologie-Regeln helfen, doppelte Personen- oder Modulnamen zu vermeiden.  

## Fehlerbehebung

| Problem | Lösung |
|---|---|
| Steckbrief wird nicht erzeugt | Prüfen, ob E-Mails zur Adresse in den konfigurierten Pfaden vorhanden sind. |
| Falsche Anrede | Direkte Einzelmails prüfen; Sammelmails werden ignoriert, können aber bei wenig Daten zu Unsicherheit führen. |
| Person doppelt im Graphen | Alias-Regeln in `ontology.yaml` bzw. Alias-Tabelle prüfen. |
| Graph-Visualisierung leer | Erst Personaldaten crawlen oder Graph mit `mcp-uni graph build` aufbauen. |
| Profil ist veraltet | `mcp-uni profiles update --email ...` ausführen. |

## Weiterführende Seiten

- [E-Mail Workflow](email-workflow.md)  
- [Terminverwaltung](appointment-management.md)  
- [E-Mail Suche](email-search.md)  
- [Ontology & Aliase](ontology-learning.md)  
- [TH Personal Graph](../packages/th-personal-graph/index.md)  
