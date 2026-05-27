# HMScript LSP — Bedienungsanleitung

Sprach-Server für Homematic HMScript. Funktioniert mit jedem Editor, der
das Language Server Protocol spricht (Neovim, VS Code, Helix, Emacs,
Sublime Text …).

## Voraussetzungen

- **Python ≥ 3.10** (für `X | Y`-Typsyntax und moderne `dataclasses`-Features)
- Keine externen Pakete

Prüfen:

```sh
python3 --version
```

## Installation

Die Datei `hmscript_lsp.py` an einen festen Ort kopieren, z. B.:

```sh
mkdir -p ~/.local/bin
cp hmscript_lsp.py ~/.local/bin/
chmod +x ~/.local/bin/hmscript_lsp.py    # optional
```

Funktionstest:

```sh
python3 ~/.local/bin/hmscript_lsp.py
# Server wartet auf LSP-Nachrichten – Strg+C zum Beenden.
```

## Editor-Einbindung

### Neovim (mit `vim.lsp.start`)

```lua
-- in init.lua
vim.filetype.add({
  extension = { hms = "hmscript" },
})

vim.api.nvim_create_autocmd("FileType", {
  pattern = "hmscript",
  callback = function()
    vim.lsp.start({
      name = "hmscript-lsp",
      cmd  = { "python3", vim.fn.expand("~/.local/bin/hmscript_lsp.py") },
      root_dir = vim.fn.getcwd(),
    })
  end,
})
```

### VS Code

Minimales Extension-Gerüst (`extension.js`):

```js
const { LanguageClient } = require("vscode-languageclient/node");

let client;
function activate(context) {
  client = new LanguageClient(
    "hmscript-lsp",
    "HMScript LSP",
    { command: "python3", args: ["/pfad/zu/hmscript_lsp.py"] },
    { documentSelector: [{ scheme: "file", language: "hmscript" }] }
  );
  client.start();
}
function deactivate() { return client && client.stop(); }
module.exports = { activate, deactivate };
```

`package.json` braucht zusätzlich einen `contributes.languages`-Eintrag
für `hmscript` mit `extensions: [".hms"]`.

### Helix

In `~/.config/helix/languages.toml`:

```toml
[[language]]
name = "hmscript"
scope = "source.hmscript"
file-types = ["hms"]
roots = []
language-servers = ["hmscript-lsp"]

[language-server.hmscript-lsp]
command = "python3"
args = ["/pfad/zu/hmscript_lsp.py"]
```

### Emacs (eglot)

```elisp
(define-derived-mode hmscript-mode prog-mode "HMScript")
(add-to-list 'auto-mode-alist '("\\.hms\\'" . hmscript-mode))
(with-eval-after-load 'eglot
  (add-to-list 'eglot-server-programs
               '(hmscript-mode . ("python3" "/pfad/zu/hmscript_lsp.py"))))
```

## Funktionsübersicht

| Feature                    | Auslöser (Standardbelegungen)                          |
|----------------------------|--------------------------------------------------------|
| Completion                 | beim Tippen, oder `<C-Space>`                          |
| Hover-Doku                 | `K` (Neovim) / Hover-Tooltip (VS Code)                 |
| Go-to-Definition           | `gd` (Neovim) / `F12` (VS Code)                        |
| Find References            | `gr` (Neovim) / `Shift+F12` (VS Code)                  |
| Rename                     | `<leader>rn` (Neovim) / `F2` (VS Code)                 |
| Document Symbols (Outline) | Outline-Panel des Editors                              |
| Folding                    | Faltzeichen am Zeilenrand                              |
| Signature Help             | bei `(` oder `,` während eines Funktionsaufrufs        |
| Formatting                 | `:lua vim.lsp.buf.format()` / `Shift+Alt+F` (VS Code)  |

## Kontextabhängige Completion

Der Server unterscheidet beim Punkt-Trigger den Receiver:

- `dom.` → nur DOM-Methoden (`GetObject`, `RTUpdate`)
- `system.` → nur System-Methoden (`GetVar`, `SetVar`, `Date`, …)
- alles andere `.` → generische Objekt-Methoden (`State`, `Value`, …)

Ohne Punkt-Trigger werden Keywords, eingebaute Funktionen, ID-Konstanten
und alle im Dokument deklarierten Variablen vorgeschlagen.

## Was wird geprüft (Diagnostics)?

| Severity | Prüfung                                                             |
|----------|---------------------------------------------------------------------|
| Error    | Unbalancierte `( )` oder `{ }` im gesamten Dokument                 |
| Warning  | Möglicherweise nicht beendeter String in einer Zeile                |
| Warning  | Doppelte Variablendeklarationen (mit Verweis auf erste Fundstelle)  |

Strings und Kommentare werden vor der Klammerzählung maskiert, damit
`"text mit (("` keinen Fehlalarm auslöst.

## Bekannte HMScript-Konstrukte

Der Server kennt Hover-Dokumentation und Completion-Einträge zu:

- **Keywords:** `var integer real string boolean object time if else while foreach for in return break continue true false`
- **Globals:** `dom`, `system`
- **Funktionen:** `WriteLine`, `Write`, `Debug`, `Quote`
- **dom-Methoden:** `GetObject`, `RTUpdate`
- **system-Methoden:** `Date`, `GetVar`, `SetVar`, `Exec`, `Counter`, `LoadStringFromFile`, `SaveStringToFile`
- **Objekt-Methoden:** `State`, `Value`, `Variable`, `DataPoint`, `DPByHssDP`, `DPs`, `Channel`, `Channels`, `Devices`, `Name`, `ID`, `EnumUsedNames`, `EnumUsedIDs`, `ToString/Integer/Float`, `Timestamp`, `Operations`, `ValueUnit/Type/SubType`, `Interface`, `Address`, `HssType`, `Active`, `ProgramExecute`, `IsActive`
- **ID-Konstanten:** `ID_SYSTEM_VARIABLES`, `ID_PROGRAMS`, `ID_DEVICES`, `ID_CHANNELS`, `ID_DATAPOINTS`, `ID_USERS`, `ID_ROOMS`, `ID_FUNCTIONS`

`foreach`-Schleifenvariablen werden zusätzlich automatisch als lokale
String-Variable erkannt.

## Eigene Begriffe ergänzen

Die Sprachtabellen oben in `hmscript_lsp.py` ergänzen — Details siehe
`CONTEXT.md`, Abschnitt „Erweitern".

## Troubleshooting

**Editor meldet „Server stürzt ab":**
LSP-Logs öffnen — `:LspLog` (Neovim), Ausgabefenster „HMScript LSP"
(VS Code). Server-eigene Logs landen auf stderr.

**Keine Completion nach `dom.` oder `system.`:**
Der Receiver-Check liest das Wort direkt vor dem Punkt. Sicherstellen,
dass kein Leerzeichen dazwischen ist.

**Diagnostics verschwinden nicht:**
Datei schließen und wieder öffnen — `didClose` räumt sie auf.

**Falscher Python-Interpreter:**
Statt `python3` aus dem `PATH` lieber den absoluten Pfad in der
Editor-Konfiguration eintragen.

**Großes Skript reagiert träge:**
Der Server arbeitet mit voller Dokument-Synchronisation und
re-tokenisiert bei jedem `didChange`. Für typische HMScript-Dateien
(wenige hundert Zeilen) ist das unkritisch.
