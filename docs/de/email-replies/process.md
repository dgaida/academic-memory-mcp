# Ablauf einer E-Mail-Antwort

Das System erstellt nicht einfach aus dem Text einer einzelnen E-Mail eine Antwort. Es versucht zuerst, das Anliegen zu verstehen, zieht passende Hintergrundinformationen heran und berücksichtigt bei Terminfragen auch den Kalender. Das Ergebnis ist ein Entwurf, den Sie in NiceGUI prüfen und bei Bedarf ändern.

```mermaid
sequenceDiagram
    participant Mail as Eingehende E-Mail
    participant Classifier as Klassifikator
    participant Questions as Suchfragen-LLM
    participant Memory as Memory-Index
    participant OKF
    participant Web as Web-Cache
    participant Calendar as Kalender
    participant Reply as Antwort-LLM
    participant GUI as NiceGUI

    Mail->>Classifier: Betreff, Text, Anhänge
    Classifier-->>Questions: Themenklasse
    Questions-->>Memory: bis zu 3 Fragen
    Questions-->>OKF: dieselben Fragen
    Questions-->>Web: dieselben Fragen
    Memory-->>Reply: bis zu 3 eindeutige Chunks
    OKF-->>Reply: strukturierte Treffer
    Web-->>Reply: aktuelle Treffer
    Classifier-->>Calendar: bei Terminbezug prüfen
    Calendar-->>Reply: Termine oder freie Zeitfenster
    Reply-->>GUI: Antwortentwurf
```

## Was zeigt das Diagramm?

1. **E-Mail verstehen:** Betreff, Nachrichtentext und Anhänge helfen dabei, das Anliegen einer Themenklasse zuzuordnen. So erkennt das System beispielsweise, ob es um eine Prüfung, eine Abschlussarbeit oder eine Terminanfrage geht.  
2. **Passendes Wissen suchen:** Aus dem Anliegen werden wenige konkrete Fragen abgeleitet. Damit sucht das System nur in den fachlich passenden Wissensquellen nach relevanten Informationen.  
3. **Kalender bei Bedarf berücksichtigen:** Enthält die Nachricht einen Terminwunsch, einen konkreten Vorschlag oder eine Zusage, werden bestehende Termine beziehungsweise freie Zeitfenster einbezogen.  
4. **Antwort entwerfen:** Die eingegangene E-Mail, der bisherige Kontext, geeignete Fundstellen und gegebenenfalls Kalenderinformationen werden zu einem Antwortentwurf zusammengeführt.  
5. **Entwurf prüfen:** Der Entwurf erscheint in NiceGUI. Sie entscheiden, ob er übernommen, geändert oder verworfen wird. Eine automatisch erzeugte Antwort wird nicht ungeprüft versendet.  

## Wie wird der Kalender berücksichtigt?

Die Kalenderprüfung wird relevant, sobald sich die E-Mail auf einen Termin bezieht:

- **Allgemeine Terminanfrage:** Wenn noch kein Zeitpunkt genannt wurde, kann die Antwort passende freie Zeitfenster vorschlagen.  
- **Konkreter Terminwunsch:** Ein genanntes Datum mit Uhrzeit wird mit den vorhandenen Kalendereinträgen abgeglichen.  
- **Terminbestätigung:** Ist der bestätigte Zeitpunkt frei, kann der Termin entsprechend der gewählten Aktion und Konfiguration vorbereitet oder in Outlook eingetragen werden.  
- **Terminkonflikt:** Ist der gewünschte Zeitpunkt bereits belegt, nennt der Entwurf verfügbare Alternativen, statt den Termin einfach zu bestätigen.  

Damit stimmt die formulierte Antwort mit der tatsächlichen Terminlage überein. Kalenderänderungen sind dabei mehr als reine Texterzeugung: Prüfen Sie deshalb vor dem Abschluss sowohl den Antwortentwurf als auch einen eventuell vorbereiteten Kalendereintrag.

## Ergebnis

Am Ende steht eine Antwort, die möglichst vier Perspektiven zusammenführt:

- das konkrete Anliegen aus der neuen E-Mail,  
- frühere Absprachen und den bekannten Personenkontext,  
- fachlich relevante und möglichst aktuelle Informationen,  
- bei Terminfragen die tatsächliche Verfügbarkeit im Kalender.  

Die verwendeten Informationen und Verarbeitungsschritte bleiben in den Process Traces nachvollziehbar. So können Sie bei einem unpassenden Entwurf prüfen, welche Quellen oder Kalenderinformationen berücksichtigt wurden.

## Technische Vertiefung

??? info "Technische Details anzeigen"
    Die Themenklasse wird über `config/classifier_memory_paths.yaml` einem Indexnamen zugeordnet. Nur `data/memory/<Indexname>/` wird für diesen Memory-Abruf geöffnet. Die globale Dokumentensuche ist nicht beteiligt.

    Alle Quellabrufe und ausgewählten Chunks werden in den Process Traces gespeichert und in der NiceGUI-Oberfläche sichtbar gemacht. So lässt sich nachvollziehen, welche Information in den Antwortkontext gelangte.

    Bei widersprüchlichen Quellen gilt für den Prompt: aktuelle amtliche Webquelle vor OKF-Artefakt vor Memory-Chunk. Der Entwurf bleibt dennoch prüfpflichtig.

Weitere Einzelheiten finden Sie unter [Retrieval und RAG](retrieval.md), [E-Mail-Workflow](../usage/email-workflow.md) und [Terminverwaltung](../usage/appointment-management.md).
