# HMScript LSP — Projekt-Kontext

Dieses Dokument fasst alles zusammen, was zum Verstehen, Warten und
Erweitern des Servers nötig ist. Es ergänzt das `Manual.md` (das die
Bedienung aus Nutzersicht beschreibt).

## Zweck

Ein schlanker Language Server für die Skriptsprache **HMScript** der
Homematic CCU (Central Control Unit). Ziel: editor-unabhängige
Komfort-Features (Completion, Hover, Diagnostics, Rename …) ohne
externe Abhängigkeiten, damit das Ding auch auf einer Maschine läuft,
auf der man nichts installieren will.

## Tech-Stack

- **Sprache:** Python ≥ 3.10
- **Abhängigkeiten:** keine (nur Standardbibliothek)
- **Protokoll:** LSP über JSON-RPC 2.0 auf stdin/stdout, Content-Length-Header
- **Umfang:** eine einzige Datei `hmscript_lsp.py` (~1120 Zeilen)

## HMScript — die wichtigsten Fakten

HMScript ist eine kleine, dynamisch getypte Skriptsprache zur Steuerung
der CCU. Was der LSP wissen muss:

- **Kommentare:** einzeilig mit `!` bis Zeilenende
- **Strings:** doppelte Anführungszeichen `"..."`, Escapes mit `\`
- **Variablendeklaration:** `<typ> <name> = <wert>;`
  Typen: `var`, `integer`, `real`, `string`, `boolean`, `object`, `time`
- **Statements** terminieren mit `;`
- **Blöcke:** `{ ... }`
- **Kontrollfluss:** `if (..) { } else { }`, `while (..) { }`,
  `foreach(name; collection) { }`, `for` (grundlegende Schleife),
  `try { } catch { } endtry`.
  Bei `foreach` wird die Schleifenvariable implizit als `string`
  deklariert — das berücksichtigt der Analyzer.
- **Globale Objekte:**
  - `dom` — Domain Object Manager (`dom.GetObject(...)`, `dom.GetVariable(...)`, …)
  - `system` — System-Funktionen (`system.SetVar(...)`, `system.Date(...)`, `system.Log(...)`, …)
- **ID-Konstanten:** `ID_CHANNELS`, `ID_DATAPOINTS`, `ID_PROGRAMS`,
  `ID_DEVICES`, `ID_SYSTEM_VARIABLES`, `ID_USERS`, `ID_ROOMS`, `ID_FUNCTIONS`
- **Spezielle CCU-Variablen:** `$src$`, `$this$` … Identifier dürfen `$`
  enthalten (auch am Anfang/Ende)

## Architektur

Vier klar abgegrenzte Schichten, von unten nach oben:

```
+----------------+
| LSPServer      |  JSON-RPC, Lifecycle, alle on_*-Handler
+----------------+
| Document       |  lazy gecachte Tokens & Analyse pro URI
+----------------+
| Analyzer       |  analyze(tokens) -> Analysis(...)
| Tokenizer      |  tokenize(text)  -> list[Token]
+----------------+
| Sprachdaten    |  KEYWORDS, BUILTINS, DOM_METHODS, SYSTEM_METHODS, OBJECT_METHODS, ID_CONSTANTS, CCU_SPECIAL_VARS, SIGNATURES
+----------------+
```

### Sprachdaten (oben in der Datei)

Tabellen aller bekannten Bezeichner mit ihrer Doku. Hover und Completion
greifen direkt darauf zu. **Erweitern = Tabellen ergänzen, sonst nichts
ändern.**

### Tokenizer (`tokenize(text)`)

State-Machine-basiert, läuft einmal über den Text. Liefert Tokens mit
`(line, col, end_line, end_col)`. Verarbeitet Kommentare, Strings
(inkl. mehrzeilig), Zahlen, Identifier (inkl. `$..$`), Operatoren,
Interpunktion.

### Analyzer (`analyze(tokens)`)

Liefert eine `Analysis`-Dataclass mit:

- `declarations` — erstes Vorkommen pro Variable (für Go-to-Definition)
- `decl_list` — alle Deklarationen in Reihenfolge (für Outline)
- `references` — alle Vorkommen pro Identifier (für Find Refs & Rename)
- `folds` — Bereiche `(start_line, end_line)` für `{ }`-Blöcke
- `redeclarations` — doppelte Deklarationen (für Diagnostics)

Bewusst **kein vollständiger Parser/AST** — die Heuristik
„Typ-Keyword + Ident = Deklaration" reicht für HMScript und bleibt
robust gegenüber Syntaxfehlern im Editor.

### Document

Pro geöffnetem File ein `Document`-Objekt. Cached Tokens und Analyse
lazy, invalidiert beides bei jedem `didChange` über `update()`.

### LSPServer

Komplette Protokoll-Logik. `handle_message` dispatcht via Dict-Lookup
auf `on_<feature>`-Methoden. I/O über die binären stdin/stdout-Buffer,
Logging strikt nach stderr.

Notifications (ohne `id`) bekommen den Handler mit `(params)`,
Requests mit `(msg_id, params)`. Das ist im Dispatcher
unterschieden.

**Implementierte Handler:**

| Methode | Beschreibung |
|---------|-------------|
| `initialize` / `shutdown` | Lifecycle |
| `textDocument/didOpen/Change/Close` | Dokument-Synchronisation |
| `textDocument/completion` | Code-Vervollständigung (inkl. `.`-Dispatch) |
| `textDocument/hover` | Doku-Popup |
| `textDocument/definition` | Go-to-Definition |
| `textDocument/references` | Find References |
| `textDocument/prepareRename` / `rename` | Umbenennung mit Validierung |
| `textDocument/documentSymbol` | Outline |
| `textDocument/workspaceSymbol` | Dokument-übergreifende Symbol-Suche |
| `textDocument/foldingRange` | Block-Faltung |
| `textDocument/signatureHelp` | Parameter-Hinweise |
| `textDocument/formatting` | Auto-Einrückung |
| `textDocument/codeAction` | Quick-Fixes für Diagnostics |
| `textDocument/documentHighlight` | Alle Vorkommen hervorheben |

## Erweitern

### Neue HMScript-Funktion / Methode hinzufügen

1. Eintrag in der passenden Tabelle ergänzen:
   - Globale Funktion → `BUILTINS`
   - `dom.X` → `DOM_METHODS`
   - `system.X` → `SYSTEM_METHODS`
   - `obj.X` → `OBJECT_METHODS`
2. Wenn Signature Help erwünscht: Eintrag in `SIGNATURES`
   (`(label, [(param_label, param_doku), ...])`).

Hover und Completion funktionieren danach automatisch — beide ziehen
aus denselben Tabellen.

### Neue Diagnostic ergänzen

In `LSPServer.publish_diagnostics` einfügen. Eintragsformat:

```python
{"range": _range(line, col, end_col),
 "severity": 1,           # 1=Error, 2=Warning, 3=Info, 4=Hint
 "source": "hmscript-lsp",
 "message": "..."}
```

`doc.tokens` und `doc.analysis` liegen vor — keine eigene Parserei nötig.

### Neue LSP-Methode unterstützen

1. Capability in `on_initialize` ergänzen.
2. Handler-Methode `on_<feature>(msg_id, params)` schreiben.
3. Eintrag in die `handlers`-Map in `handle_message` aufnehmen.

## Bewusste Nicht-Features

| Feature           | Begründung                                                     |
|-------------------|---------------------------------------------------------------|
| Semantic Tokens   | Komplexes Encoding, geringer Mehrwert ggü. Editor-Highlighting |
| Inlay Hints       | Würde echte Typinferenz für `var` erfordern                   |
| Undefined-Var-Check | Zu viele False Positives (Methoden, Properties, CCU-Globals) |

## Bekannte Grenzen

- **Encoding:** LSP-Positionen werden als UTF-16-Code-Units
  interpretiert. Für reines ASCII (üblich in HMScript) ist das
  identisch mit Zeichen-Offsets. Bei Umlauten **in Strings/Kommentaren**
  können Editor-Anzeige und Server-Range theoretisch divergieren.
  Identifier sind in HMScript ohnehin ASCII.
- **Volle Document-Synchronisation** (kein incremental Sync) — kein
  Problem für typische HMScript-Skriptgrößen, könnte bei mehreren
  tausend Zeilen träger werden.
- **Formatter** ist eine einfache Brace-Tiefen-Einrückung, keine
  Statement-bezogene Formatierung. Bestehende Zeilenumbrüche werden
  respektiert; nur das Leading-Whitespace wird umgeschrieben.
- **Analyzer** kennt nur ein flaches Scope-Modell. Variablen aus
  `if`-Blöcken sind global im Dokument sichtbar. Für HMScript praktisch
  egal, aber technisch keine echte Scope-Auflösung.

## Dateistruktur

```
hmscript-lsp/
├── hmscript_lsp.py     # Der Server
├── Manual.md           # Nutzer-Doku
├── README.md           # Kurzbeschreibung mit Links
├── CONTEXT.md          # Dieses Dokument
└── .gitignore          # Git-Ignorier-Regeln
```

## Versionierung

- **0.1.0** — Erste Version: Completion, Hover, einfache Diagnostics
- **0.2.0** — Tokenizer + Analyzer, Definition, References, Rename,
  Document Symbols, Folding, Signature Help, Formatting, erweiterte
  Vocabular & Diagnostics
- **0.3.0** — Aktueller Stand: Code Actions, Workspace Symbols,
  Document Highlight, CCU-Spezialvariablen ($src$, $this$, …),
  erweiterte Sprachdaten (30+ Builtins, 40+ Object-Methoden),
  zusätzliche Diagnostics (fehlende Semikolons, ungenutzte Variablen)
