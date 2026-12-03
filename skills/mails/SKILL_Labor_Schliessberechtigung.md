# SKILL: Labor-Schließberechtigung

Dieser Skill erzeugt eine E-Mail an den zuständigen TH-Köln-Mitarbeiter, um Studierenden eine Schließberechtigung für das Labor/Raum **1.242** mit **Transponder 66** einzurichten.

## Konfiguration

- Standard-Empfänger: `TODO_MITARBEITER_EMAIL`  
- Standard-Anrede: `Guten Tag Herr X,`  
- Raum: `1.242`  
- Transponder: `66`  

## Auslöser

Nutze diesen Skill, wenn eine eingehende E-Mail sinngemäß um eine Schließberechtigung, Zutrittsberechtigung, Laborberechtigung, Raumfreischaltung oder Transponderfreischaltung für das Labor von Daniel Gaida bittet.

Typische Formulierungen:

- „Ich benötige eine Schließberechtigung für Ihr Labor.“  
- „Könnten Sie mich für Raum 1.242 freischalten lassen?“  
- „Bitte geben Sie folgenden Studierenden eine Schließberechtigung …“  
- „Für das Projekt benötigen wir Zugang zum Labor.“  

## Ziel der Antwort

Erstelle **keine Antwort an die Studierenden**, sondern eine neue E-Mail an den zuständigen Mitarbeiter der TH Köln.

Die Studierenden, für die die Schließberechtigung beantragt wird, müssen in **CC** gesetzt werden.

## Ermittlung der Studierenden

1. Analysiere die aktuelle E-Mail vollständig.  
2. Ermittle alle Studierenden, für die eine Schließberechtigung beantragt wird:  
   - Wenn nur der Absender fragt und keine andere Person genannt wird, ist der Absender die betroffene Person.  
   - Wenn eine einzelne andere Person genannt wird, ist diese Person aufzunehmen.  
   - Wenn mehrere Studierende mit Namen und/oder E-Mail-Adressen genannt werden, sind alle aufzunehmen.  
3. Nutze erkennbare Namen und E-Mail-Adressen aus:  
   - Absenderadresse,  
   - Mailtext,  
   - Signatur,  
   - Listen/Aufzählungen,  
   - CC-Feld der ursprünglichen Mail, sofern dort Studierende genannt sind.  
4. Setze alle bekannten studentischen E-Mail-Adressen in CC.  
5. Wenn für eine genannte Person keine E-Mail-Adresse erkennbar ist, nenne den Namen trotzdem im Mailtext, aber setze keine erfundene Adresse in CC.  
6. Erfinde keine Studierenden, Matrikelnummern oder E-Mail-Adressen.  

## Stil und Ton

- Sprache: Deutsch.  
- Kurz, sachlich und höflich.  
- Keine ausführliche Begründung.  
- Keine Analyse oder Meta-Kommentare im Mailtext.  
- Signatur nur mit Grußformel; die Outlook-Signatur wird später automatisch ergänzt.  

## Gewünschter Mailtext

Verwende möglichst exakt dieses Muster:

```text
Guten Tag Herr X,

bitte geben Sie den Studierenden [Namen der Studierenden] auch eine Schließberechtigung für den Raum 1.242 (Transponder 66). Danke!

Viele Grüße,
```

Wenn nur eine Person betroffen ist, verwende:

```text
Guten Tag Herr X,

bitte geben Sie [Name der/des Studierenden] auch eine Schließberechtigung für den Raum 1.242 (Transponder 66). Danke!

Viele Grüße,
```

## Ausgabeformat für die Automatisierung

Wenn dieser Skill durch die GUI-Aktion „Nutze Skill“ ausgeführt wird, liefere ausschließlich folgendes maschinenlesbare Format:

```text
TO: TODO_MITARBEITER_EMAIL
CC: student1@smail.th-koeln.de; student2@smail.th-koeln.de
BETREFF: Schließberechtigung Raum 1.242
TEXT:
Guten Tag Herr X,

bitte geben Sie den Studierenden Max Mustermann und Erika Musterfrau auch eine Schließberechtigung für den Raum 1.242 (Transponder 66). Danke!

Viele Grüße,
```

Regeln für das Ausgabeformat:

- `TO:` enthält genau die Mitarbeiteradresse aus der Konfiguration.  
- `CC:` enthält eine Semikolon-getrennte Liste der Studierenden-E-Mail-Adressen; leer lassen, wenn keine Adresse ermittelbar ist.  
- `BETREFF:` soll kurz sein, bevorzugt `Schließberechtigung Raum 1.242`.  
- Nach `TEXT:` folgt ausschließlich der fertige Mailtext.  
