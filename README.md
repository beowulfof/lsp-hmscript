# HMScript LSP

Sprach-Server für **HMScript** – die Skriptsprache der Homematic CCU.

Bietet Code-Completion, Hover-Dokumentation, Go-to-Definition, Find References,
Rename, Diagnostics, Folding, Formatting, Signature Help, Code Actions,
Workspace Symbols, Document Highlight und mehr – ohne externe Abhängigkeiten.

## Links

- [EQ-3 / Homematic](https://www.eq-3.com/) – Hersteller der Homematic CCU
- [HMScript Referenz (CCU3)](https://homematic-forum.de/forum/viewtopic.php?t=57708) – Inoffizielle Referenz im Homematic-Forum
- [HMScript Doku (CCU2)](https://www.eq-3.de/Downloads/eq3/download%20bereich/hm_web_ui/Dokumentation/HMScript_Dokumentation.pdf) – Offizielle PDF-Dokumentation
- [Homematic Wiki](https://homematic-forum.de/forum/) – Homematic-Forum & Wiki

## Installation

Kopie der Datei `hmscript_lsp.py` an einen festen Ort:

```sh
cp hmscript_lsp.py ~/.local/bin/
chmod +x ~/.local/bin/hmscript_lsp.py
```

Danach im Editor als LSP-Server registrieren (siehe `Manual.md`).

## Lizenz

MIT
