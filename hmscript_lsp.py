#!/usr/bin/env python3
"""
Language Server für Homematic HMScript.
Nur Python-Standardbibliothek, keine externen Abhängigkeiten.

Features
--------
  * Hover-Dokumentation für Builtins, dom.*, system.*, obj.*, ID-Konstanten
  * Kontextabhängige Code-Completion (dom.* / system.* / obj.*)
  * Go-to-Definition für lokale Variablen
  * Find References & Rename (mit prepareRename-Validierung)
  * Document Symbols (Outline)
  * Workspace Symbols (über alle offenen Dokumente)
  * Folding Ranges (Block-Faltung)
  * Signature Help (Parameter-Hinweise) für bekannte Funktionen
  * Document Formatting (einfache Auto-Einrückung)
  * Document Highlight (alle Vorkommen einer Variable)
  * Code Actions (Quick Fixes für Diagnostics)
  * Diagnostics: nicht beendete Strings, unbalancierte Klammern,
    doppelte Variablendeklarationen, fehlende Semikolons,
    ungenutzte Variablen, CCU-Spezialvariablen ($src$, $this$ …)

Aufruf
------
    python3 hmscript_lsp.py
"""

from __future__ import annotations

import json
import logging
import sys
from dataclasses import dataclass, field

logging.basicConfig(
    level=logging.INFO,
    stream=sys.stderr,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("hmscript-lsp")


# ============================================================================
# Sprachwissen
# ============================================================================

KEYWORDS = [
    "var", "integer", "real", "string", "boolean", "object", "time",
    "if", "else", "while", "foreach", "in", "for",
    "return", "break", "continue",
    "true", "false",
    "function", "endfunction",
    "try", "catch", "endtry",
]
KEYWORDS_SET = set(KEYWORDS)
TYPE_KEYWORDS = {"var", "integer", "real", "string", "boolean", "object", "time"}

BUILTINS = {
    "WriteLine": "WriteLine(value)\n\nGibt einen Wert mit Zeilenumbruch aus.",
    "Write":     "Write(value)\n\nGibt einen Wert ohne Zeilenumbruch aus.",
    "Debug":     "Debug(value)\n\nSchreibt in das Debug-Log der CCU.",
    "Trace":     "Trace(value)\n\nSchreibt eine Trace-Meldung ins Log.",
    "Assert":    "Assert(condition, message)\n\nPrüft eine Bedingung und loggt bei Fehlschlag.",
    "Quote":     "Quote(s)\n\nUmschließt einen String mit Anführungszeichen.",
    "Length":    "Length(s)\n\nGibt die Länge eines Strings zurück.",
    "Substr":    "Substr(s, start[, length])\n\nExtrahiert einen Teilstring.",
    "StrContains": "StrContains(s, needle)\n\nPrüft, ob ein String einen Teilstring enthält.",
    "StrFind":   "StrFind(s, needle[, start])\n\nFindet die Position eines Teilstrings.",
    "StrFormat": "StrFormat(fmt, ...)\n\nFormatiert einen String mit Platzhaltern.",
    "StrReplace":"StrReplace(s, old, new)\n\nErsetzt alle Vorkommen eines Teilstrings.",
    "StrUpper":  "StrUpper(s)\n\nWandelt einen String in Großbuchstaben.",
    "StrLower":  "StrLower(s)\n\nWandelt einen String in Kleinbuchstaben.",
    "StrTrim":   "StrTrim(s)\n\nEntfernt führende und folgende Leerzeichen.",
    "ToInteger": "ToInteger(value)\n\nKonvertiert einen Wert in eine Ganzzahl.",
    "ToFloat":   "ToFloat(value)\n\nKonvertiert einen Wert in eine Fließkommazahl.",
    "ToString":  "ToString(value)\n\nKonvertiert einen Wert in einen String.",
    "TypeOf":    "TypeOf(value)\n\nGibt den Datentyp eines Werts zurück.",
    "Abs":       "Abs(x)\n\nGibt den Absolutbetrag einer Zahl zurück.",
    "Max":       "Max(a, b)\n\nGibt den größeren zweier Werte zurück.",
    "Min":       "Min(a, b)\n\nGibt den kleineren zweier Werte zurück.",
    "Round":     "Round(x[, decimal])\n\nRundet eine Zahl.",
    "Sqrt":      "Sqrt(x)\n\nGibt die Quadratwurzel zurück.",
    "Pi":        "Pi\n\nGibt den Wert Pi (π) zurück.",
    "Wait":      "Wait(seconds)\n\nPausiert die Ausführung für eine angegebene Zeit.",
    "dom":       "dom\n\nDomain Object Manager – Zugriff auf alle CCU-Objekte.",
    "system":    "system\n\nSystem-Objekt für allgemeine CCU-Funktionen.",
}

DOM_METHODS = {
    "GetObject":        "dom.GetObject(name_or_id)\n\nGibt ein Objekt anhand Name oder ID zurück.",
    "GetObjectByHssDP": "dom.GetObjectByHssDP(hssDP)\n\nGibt ein Objekt anhand HSS-Datenpunkt-ID zurück.",
    "GetProgram":       "dom.GetProgram(name)\n\nGibt ein Programm-Objekt zurück.",
    "GetRegexp":        "dom.GetRegexp(pattern)\n\nGibt Objekte, die auf ein Regex-Muster passen.",
    "GetVariable":      "dom.GetVariable(name)\n\nGibt eine Systemvariable als Objekt zurück.",
    "BrowseChannels":   "dom.BrowseChannels()\n\nListet alle Kanäle auf.",
    "BrowseDevices":    "dom.BrowseDevices()\n\nListet alle Geräte auf.",
    "BrowseDatapoints": "dom.BrowseDatapoints()\n\nListet alle Datenpunkte auf.",
    "RTUpdate":         "dom.RTUpdate(bWait)\n\nAktualisiert die Laufzeitdaten der CCU.",
}

SYSTEM_METHODS = {
    "Date":               "system.Date(format)\n\nGibt das aktuelle Datum/Uhrzeit formatiert zurück.",
    "GetVar":             "system.GetVar(name)\n\nLiest eine Systemvariable.",
    "SetVar":             "system.SetVar(name, value)\n\nSetzt eine Systemvariable.",
    "Exec":               "system.Exec(cmd[, stdout, stderr])\n\nFührt einen Shell-Befehl aus.",
    "Counter":            "system.Counter(name)\n\nGibt den Zähler einer Systemvariablen zurück.",
    "Log":                "system.Log(level, message)\n\nSchreibt eine Log-Nachricht (level: 0=Info,1=Warning,2=Error).",
    "Shell":              "system.Shell(command)\n\nFührt einen Shell-Befehl aus (vereinfacht).",
    "Update":             "system.Update(url[, file])\n\nLädt ein Update von einer URL.",
    "Web":                "system.Web(url)\n\nFührt einen HTTP-Aufruf aus.",
    "Delay":              "system.Delay(milliseconds)\n\nVerzögert die Ausführung.",
    "Timer":              "system.Timer(id, interval, method)\n\nStartet einen Timer.",
    "Script":             "system.Script(filename)\n\nFührt ein Skript aus einer Datei aus.",
    "Reconnect":          "system.Reconnect()\n\nBaut die Verbindung zur CCU neu auf.",
    "LoadStringFromFile": "system.LoadStringFromFile(path)\n\nLädt eine Textdatei.",
    "SaveStringToFile":   "system.SaveStringToFile(path, content)\n\nSpeichert eine Textdatei.",
}

OBJECT_METHODS = {
    "State":          "obj.State([newValue])\n\nLiest oder setzt den Zustand.",
    "Value":          "obj.Value()\n\nGibt den Wert des Objekts zurück.",
    "Variable":       "obj.Variable(name)\n\nGibt eine Systemvariable zurück.",
    "DataPoint":      "obj.DataPoint(name)\n\nGibt einen Datenpunkt zurück.",
    "DPByHssDP":      "obj.DPByHssDP(hssDP)\n\nGibt einen Datenpunkt per HSS-DP-Name zurück.",
    "DPs":            "obj.DPs()\n\nGibt alle Datenpunkte eines Kanals zurück.",
    "Channel":        "obj.Channel()\n\nGibt den Kanal eines Datenpunkts zurück.",
    "Channels":       "obj.Channels()\n\nGibt eine Liste aller Kanäle zurück.",
    "Devices":        "obj.Devices()\n\nGibt eine Liste aller Geräte zurück.",
    "Name":           "obj.Name()\n\nGibt den Namen des Objekts zurück.",
    "ID":             "obj.ID()\n\nGibt die ID des Objekts zurück.",
    "EnumUsedNames":  "obj.EnumUsedNames()\n\nGibt eine Liste verwendeter Namen zurück.",
    "EnumUsedIDs":    "obj.EnumUsedIDs()\n\nGibt eine Liste verwendeter IDs zurück.",
    "ToString":       "obj.ToString()\n\nKonvertiert in einen String.",
    "ToInteger":      "obj.ToInteger()\n\nKonvertiert in eine Ganzzahl.",
    "ToFloat":        "obj.ToFloat()\n\nKonvertiert in eine Fließkommazahl.",
    "Timestamp":      "obj.Timestamp()\n\nZeitstempel der letzten Wertänderung.",
    "Operations":     "obj.Operations()\n\nGibt unterstützte Operationen zurück.",
    "ValueUnit":      "obj.ValueUnit()\n\nGibt die Einheit eines Datenpunkts zurück.",
    "ValueType":      "obj.ValueType()\n\nGibt den Werttyp zurück.",
    "ValueSubType":   "obj.ValueSubType()\n\nGibt den Wert-Subtyp zurück.",
    "Interface":      "obj.Interface()\n\nGibt das Interface eines Geräts zurück.",
    "Address":        "obj.Address()\n\nGibt die Adresse eines Geräts zurück.",
    "HssType":        "obj.HssType()\n\nGibt den Hss-Typ zurück.",
    "Favorite":       "obj.Favorite()\n\nGibt den Favoritenstatus zurück.",
    "Room":           "obj.Room()\n\nGibt den zugeordneten Raum zurück.",
    "Func":           "obj.Func()\n\nGibt die zugeordnete Gewerk-Funktion zurück.",
    "Visible":        "obj.Visible()\n\nGibt zurück, ob das Objekt sichtbar ist.",
    "Active":         "obj.Active([bActive])\n\nLiest oder setzt den Aktiv-Status eines Programms.",
    "ProgramExecute": "obj.ProgramExecute()\n\nFührt ein Programm aus.",
    "IsActive":       "obj.IsActive()\n\nGibt zurück, ob ein Programm aktiv ist.",
    "User":           "obj.User()\n\nGibt den Benutzer des Objekts zurück.",
    "Service":        "obj.Service()\n\nGibt den Dienst eines Geräts zurück.",
    "Master":         "obj.Master()\n\nGibt das Master-Gerät zurück.",
    "Slave":          "obj.Slave()\n\nGibt die Slave-Geräte zurück.",
}

ID_CONSTANTS = {
    "ID_SYSTEM_VARIABLES": "ID-Bereich für Systemvariablen.",
    "ID_PROGRAMS":         "ID-Bereich für Programme.",
    "ID_DEVICES":          "ID-Bereich für Geräte.",
    "ID_CHANNELS":         "ID-Bereich für Kanäle.",
    "ID_DATAPOINTS":       "ID-Bereich für Datenpunkte.",
    "ID_USERS":            "ID-Bereich für Benutzer.",
    "ID_ROOMS":            "ID-Bereich für Räume.",
    "ID_FUNCTIONS":        "ID-Bereich für Gewerke.",
}

CCU_SPECIAL_VARS = {
    "$src$":  "$src$\n\nEnthält die ID des auslösenden Geräts/Kanals.",
    "$this$": "$this$\n\nVerweist auf das aktuelle Objekt im Kontext.",
    "$dst$":  "$dst$\n\nEnthält die Ziel-ID (bei Direktverknüpfungen).",
    "$msg$":  "$msg$\n\nEnthält die auslösende Nachricht.",
}

ALL_DOCS = {**BUILTINS, **DOM_METHODS, **SYSTEM_METHODS, **OBJECT_METHODS, **ID_CONSTANTS, **CCU_SPECIAL_VARS}

# Signaturen für Signature Help. Schlüssel = Funktionsname (ohne Receiver).
SIGNATURES: dict[str, tuple[str, list[tuple[str, str]]]] = {
    "WriteLine": ("WriteLine(value)", [("value", "Auszugebender Wert.")]),
    "Write":     ("Write(value)",     [("value", "Auszugebender Wert.")]),
    "Debug":     ("Debug(value)",     [("value", "Debug-Ausgabe.")]),
    "Quote":     ("Quote(s)",         [("s", "String zum Quoten.")]),
    "GetObject": ("GetObject(name_or_id)", [("name_or_id", "Name oder ID.")]),
    "GetVar":    ("GetVar(name)", [("name", "Name der Systemvariable.")]),
    "SetVar":    ("SetVar(name, value)", [
        ("name", "Name der Systemvariable."),
        ("value", "Neuer Wert."),
    ]),
    "Variable":  ("Variable(name)",  [("name", "Name der Variable.")]),
    "DataPoint": ("DataPoint(name)", [("name", "Name des Datenpunkts.")]),
    "State":     ("State([newValue])", [("newValue", "Optional: neuer Zustand.")]),
    "Date":      ("Date(format)", [("format", "Format-String (z. B. \"%d.%m.%Y %H:%M\").")]),
    "StrContains": ("StrContains(s, needle)", [
        ("s",      "Zu durchsuchender String."),
        ("needle", "Gesuchter Teilstring."),
    ]),
    "StrFind":   ("StrFind(s, needle[, start])", [
        ("s",      "Zu durchsuchender String."),
        ("needle", "Gesuchter Teilstring."),
        ("start",  "Optionale Startposition."),
    ]),
    "StrReplace":("StrReplace(s, old, new)", [
        ("s",   "Original-String."),
        ("old", "Zu ersetzender Teilstring."),
        ("new", "Ersatz-String."),
    ]),
    "Substr":    ("Substr(s, start[, length])", [
        ("s",      "Quell-String."),
        ("start",  "Startposition (0-basiert)."),
        ("length", "Optionale Länge."),
    ]),
    "Assert":    ("Assert(condition, message)", [
        ("condition", "Zu prüfende Bedingung."),
        ("message",   "Fehlermeldung bei Fehlschlag."),
    ]),
    "Log":       ("Log(level, message)", [
        ("level",   "Log-Level (0=Info, 1=Warning, 2=Error)."),
        ("message", "Log-Nachricht."),
    ]),
    "Delay":     ("Delay(milliseconds)", [
        ("milliseconds", "Verzögerung in Millisekunden."),
    ]),
    "Exec":      ("Exec(cmd[, stdout, stderr])", [
        ("cmd",    "Auszuführender Befehl."),
        ("stdout", "Optional: Variable für stdout."),
        ("stderr", "Optional: Variable für stderr."),
    ]),
}


# ============================================================================
# Tokenizer
# ============================================================================

@dataclass
class Token:
    type: str   # 'keyword' | 'ident' | 'string' | 'number' | 'punct' | 'op' | 'comment'
    value: str
    line: int
    col: int
    end_line: int
    end_col: int


_PUNCT = set("(){};,.[]")
_OPCH  = set("+-*/<>=!&|%")


def tokenize(text: str) -> list[Token]:
    """Tokenisiert HMScript-Quelltext. (line, col) sind 0-basiert."""
    out: list[Token] = []
    i, line, col, n = 0, 0, 0, len(text)
    while i < n:
        c = text[i]
        if c == "\n":
            line += 1; col = 0; i += 1
            continue
        if c.isspace():
            i += 1; col += 1
            continue
        # Kommentar (bis Zeilenende)
        if c == "!":
            sc = col
            while i < n and text[i] != "\n":
                i += 1; col += 1
            out.append(Token("comment", "", line, sc, line, col))
            continue
        # String-Literal
        if c == '"':
            sl, sc = line, col
            i += 1; col += 1
            while i < n and text[i] != '"':
                if text[i] == "\\" and i + 1 < n:
                    if text[i + 1] == "\n":
                        i += 2; line += 1; col = 0
                    else:
                        i += 2; col += 2
                elif text[i] == "\n":
                    i += 1; line += 1; col = 0
                else:
                    i += 1; col += 1
            if i < n:
                i += 1; col += 1
            out.append(Token("string", "", sl, sc, line, col))
            continue
        # Zahl
        if c.isdigit():
            sc, s = col, i
            while i < n and (text[i].isdigit() or text[i] == "."):
                i += 1; col += 1
            out.append(Token("number", text[s:i], line, sc, line, col))
            continue
        # Identifier (inkl. $var$-Schreibweise)
        if c.isalpha() or c == "_" or c == "$":
            sc, s = col, i
            while i < n and (text[i].isalnum() or text[i] in "_$"):
                i += 1; col += 1
            val = text[s:i]
            tt = "keyword" if val in KEYWORDS_SET else "ident"
            out.append(Token(tt, val, line, sc, line, col))
            continue
        if c in _PUNCT:
            out.append(Token("punct", c, line, col, line, col + 1))
            i += 1; col += 1
            continue
        if c in _OPCH:
            sc, s = col, i
            while i < n and text[i] in _OPCH:
                i += 1; col += 1
            out.append(Token("op", text[s:i], line, sc, line, col))
            continue
        # Unbekanntes Zeichen → überspringen
        i += 1; col += 1
    return out


# ============================================================================
# Analyzer (leichte AST-Auswertung)
# ============================================================================

@dataclass
class SymbolDecl:
    name: str
    kind: str           # 'variable' | 'foreach_var'
    type_name: str | None
    line: int
    col: int
    end_col: int


@dataclass
class Analysis:
    declarations: dict[str, SymbolDecl] = field(default_factory=dict)
    decl_list: list[SymbolDecl]         = field(default_factory=list)
    references: dict[str, list[tuple[int, int, int]]] = field(default_factory=dict)
    folds: list[tuple[int, int]]        = field(default_factory=list)
    redeclarations: list[SymbolDecl]    = field(default_factory=list)


def analyze(tokens: list[Token]) -> Analysis:
    a = Analysis()
    block_stack: list[int] = []
    i = 0
    while i < len(tokens):
        t = tokens[i]

        # Variable declaration: <type> <ident>
        if t.type == "keyword" and t.value in TYPE_KEYWORDS:
            if i + 1 < len(tokens) and tokens[i + 1].type == "ident":
                nt = tokens[i + 1]
                decl = SymbolDecl(
                    name=nt.value,
                    kind="variable",
                    type_name=t.value if t.value != "var" else None,
                    line=nt.line, col=nt.col, end_col=nt.end_col,
                )
                a.decl_list.append(decl)
                if nt.value in a.declarations:
                    a.redeclarations.append(decl)
                else:
                    a.declarations[nt.value] = decl
                a.references.setdefault(nt.value, []).append((nt.line, nt.col, nt.end_col))
                i += 2
                continue

        # foreach(name; ...) – implizite String-Variable
        if t.type == "keyword" and t.value == "foreach":
            if (i + 2 < len(tokens)
                    and tokens[i + 1].type == "punct" and tokens[i + 1].value == "("
                    and tokens[i + 2].type == "ident"):
                nt = tokens[i + 2]
                if nt.value not in a.declarations:
                    decl = SymbolDecl(
                        name=nt.value, kind="foreach_var", type_name="string",
                        line=nt.line, col=nt.col, end_col=nt.end_col,
                    )
                    a.decl_list.append(decl)
                    a.declarations[nt.value] = decl
            # Referenz fällt durch in den ident-Pfad unten

        if t.type == "ident":
            a.references.setdefault(t.value, []).append((t.line, t.col, t.end_col))
        elif t.type == "punct":
            if t.value == "{":
                block_stack.append(t.line)
            elif t.value == "}" and block_stack:
                start = block_stack.pop()
                if t.line > start:
                    a.folds.append((start, t.line))
        i += 1
    return a


# ============================================================================
# Document
# ============================================================================

class Document:
    __slots__ = ("uri", "text", "version", "_tokens", "_analysis")

    def __init__(self, uri: str, text: str, version: int = 0):
        self.uri = uri
        self.text = text
        self.version = version
        self._tokens: list[Token] | None = None
        self._analysis: Analysis | None = None

    def update(self, text: str, version: int) -> None:
        self.text = text
        self.version = version
        self._tokens = None
        self._analysis = None

    @property
    def lines(self) -> list[str]:
        return self.text.splitlines()

    @property
    def tokens(self) -> list[Token]:
        if self._tokens is None:
            self._tokens = tokenize(self.text)
        return self._tokens

    @property
    def analysis(self) -> Analysis:
        if self._analysis is None:
            self._analysis = analyze(self.tokens)
        return self._analysis


# ============================================================================
# Utilities
# ============================================================================

def _range(line: int, col: int, end_col: int) -> dict:
    return {"start": {"line": line, "character": col},
            "end":   {"line": line, "character": end_col}}


def _location(uri: str, line: int, col: int, end_col: int) -> dict:
    return {"uri": uri, "range": _range(line, col, end_col)}


def word_at(doc: Document, line: int, char: int) -> tuple[str, int, int]:
    """Liefert (Wort, Start-Spalte, End-Spalte) an Position."""
    lines = doc.lines
    if line >= len(lines):
        return "", char, char
    l = lines[line]
    start, end = char, char
    while start > 0 and (l[start - 1].isalnum() or l[start - 1] in "_$"):
        start -= 1
    while end < len(l) and (l[end].isalnum() or l[end] in "_$"):
        end += 1
    return l[start:end], start, end


def token_before(doc: Document, line: int, char: int) -> Token | None:
    """Letztes Token, das vor (line, char) endet."""
    last = None
    for t in doc.tokens:
        if (t.end_line, t.end_col) <= (line, char):
            last = t
        else:
            break
    return last


def mask_strings_comments(text: str) -> str:
    """Ersetzt Inhalte von Strings/Kommentaren durch Leerzeichen
    (für korrekte Klammer-Zählung)."""
    out: list[str] = []
    for line in text.splitlines():
        buf: list[str] = []
        in_str = False
        i = 0
        while i < len(line):
            c = line[i]
            if c == '"' and (i == 0 or line[i - 1] != "\\"):
                in_str = not in_str
                buf.append(" ")
            elif not in_str and c == "!":
                break
            elif in_str:
                buf.append(" ")
            else:
                buf.append(c)
            i += 1
        out.append("".join(buf))
    return "\n".join(out)


def format_document(text: str, indent: str = "  ") -> str:
    """Einfache Auto-Einrückung anhand der {/}-Verschachtelung."""
    lines = text.splitlines()
    out: list[str] = []
    depth = 0
    for raw in lines:
        stripped = raw.strip()
        starts_close = stripped.startswith("}")
        line_depth = max(depth - (1 if starts_close else 0), 0)
        out.append(indent * line_depth + stripped if stripped else "")
        masked = mask_strings_comments(stripped)
        depth += masked.count("{") - masked.count("}")
        depth = max(depth, 0)
    result = "\n".join(out)
    if text.endswith("\n"):
        result += "\n"
    return result


# ============================================================================
# LSP Server
# ============================================================================

class LSPServer:
    def __init__(self) -> None:
        self.documents: dict[str, Document] = {}
        self.shutdown_requested = False

    # --- I/O ----------------------------------------------------------------

    def read_message(self) -> dict | None:
        headers: dict[str, str] = {}
        while True:
            raw = sys.stdin.buffer.readline()
            if not raw:
                return None
            line = raw.decode("ascii").rstrip("\r\n")
            if line == "":
                break
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip()] = v.strip()
        length = int(headers.get("Content-Length", 0))
        if length <= 0:
            return None
        body = sys.stdin.buffer.read(length).decode("utf-8")
        return json.loads(body)

    def write_message(self, message: dict) -> None:
        body = json.dumps(message).encode("utf-8")
        header = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
        sys.stdout.buffer.write(header + body)
        sys.stdout.buffer.flush()

    def send_response(self, msg_id, result=None, error=None) -> None:
        msg = {"jsonrpc": "2.0", "id": msg_id}
        if error is not None:
            msg["error"] = error
        else:
            msg["result"] = result
        self.write_message(msg)

    def send_notification(self, method: str, params: dict) -> None:
        self.write_message({"jsonrpc": "2.0", "method": method, "params": params})

    # --- Hauptloop ----------------------------------------------------------

    def run(self) -> None:
        log.info("HMScript-LSP gestartet")
        while not self.shutdown_requested:
            msg = self.read_message()
            if msg is None:
                break
            try:
                self.handle_message(msg)
            except Exception:
                log.exception("Fehler beim Verarbeiten der Nachricht")
        log.info("HMScript-LSP beendet")

    def handle_message(self, msg: dict) -> None:
        method = msg.get("method")
        params = msg.get("params") or {}
        msg_id = msg.get("id")

        handlers = {
            "initialize":                    self.on_initialize,
            "shutdown":                      self.on_shutdown,
            "textDocument/didOpen":          self.on_did_open,
            "textDocument/didChange":        self.on_did_change,
            "textDocument/didClose":         self.on_did_close,
            "textDocument/completion":       self.on_completion,
            "textDocument/hover":            self.on_hover,
            "textDocument/definition":       self.on_definition,
            "textDocument/references":       self.on_references,
            "textDocument/rename":           self.on_rename,
            "textDocument/prepareRename":    self.on_prepare_rename,
            "textDocument/documentSymbol":   self.on_document_symbol,
            "textDocument/foldingRange":     self.on_folding_range,
            "textDocument/signatureHelp":    self.on_signature_help,
            "textDocument/formatting":       self.on_formatting,
            "textDocument/codeAction":       self.on_code_action,
            "textDocument/documentHighlight":self.on_document_highlight,
            "workspace/symbol":              self.on_workspace_symbol,
        }

        if method == "initialized":
            return
        if method == "exit":
            sys.exit(0 if self.shutdown_requested else 1)

        handler = handlers.get(method)
        if handler is None:
            if msg_id is not None:
                self.send_response(msg_id, None)
            return

        # Notifications (kein msg_id) und Requests trennen
        if msg_id is None:
            handler(params)
        else:
            handler(msg_id, params)

    # --- Lifecycle ----------------------------------------------------------

    def on_initialize(self, msg_id, params) -> None:
        self.send_response(msg_id, {
            "capabilities": {
                "textDocumentSync": 1,  # voll
                "completionProvider":         {"triggerCharacters": [".", "(", "$"]},
                "hoverProvider":              True,
                "definitionProvider":         True,
                "referencesProvider":         True,
                "renameProvider":             {"prepareProvider": True},
                "documentSymbolProvider":     True,
                "foldingRangeProvider":       True,
                "signatureHelpProvider":      {"triggerCharacters": ["(", ","]},
                "documentFormattingProvider": True,
                "codeActionProvider":         True,
                "workspaceSymbolProvider":    True,
                "documentHighlightProvider":  True,
            },
            "serverInfo": {"name": "hmscript-lsp", "version": "0.3.0"},
        })

    def on_shutdown(self, msg_id, params) -> None:
        self.shutdown_requested = True
        self.send_response(msg_id, None)

    # --- Synchronisierung ---------------------------------------------------

    def on_did_open(self, params) -> None:
        td = params["textDocument"]
        doc = Document(td["uri"], td["text"], td.get("version", 0))
        self.documents[doc.uri] = doc
        self.publish_diagnostics(doc)

    def on_did_change(self, params) -> None:
        uri = params["textDocument"]["uri"]
        changes = params.get("contentChanges") or []
        if uri in self.documents and changes:
            self.documents[uri].update(
                changes[-1]["text"],
                params["textDocument"].get("version", 0),
            )
            self.publish_diagnostics(self.documents[uri])

    def on_did_close(self, params) -> None:
        uri = params["textDocument"]["uri"]
        self.documents.pop(uri, None)
        # Diagnostics löschen
        self.send_notification("textDocument/publishDiagnostics",
                               {"uri": uri, "diagnostics": []})

    # --- Completion ---------------------------------------------------------

    def on_completion(self, msg_id, params) -> None:
        uri = params["textDocument"]["uri"]
        pos = params["position"]
        doc = self.documents.get(uri)
        items: list[dict] = []

        # Kontext: nach "." → nur Methoden, Receiver bestimmt welche Tabelle
        receiver = None
        after_dot = False
        if doc:
            lines = doc.lines
            if pos["line"] < len(lines):
                l = lines[pos["line"]]
                if pos["character"] > 0 and l[pos["character"] - 1] == ".":
                    after_dot = True
                    # Receiver = Wort direkt vor dem Punkt
                    rword, _, _ = word_at(doc, pos["line"], pos["character"] - 1)
                    receiver = rword

        def add(label: str, kind: int, doc_text: str | None = None) -> None:
            item: dict = {"label": label, "kind": kind}
            if doc_text:
                item["detail"] = doc_text.split("\n", 1)[0]
                item["documentation"] = {"kind": "markdown", "value": doc_text}
            items.append(item)

        if after_dot:
            if receiver == "dom":
                for k, v in DOM_METHODS.items():
                    add(k, 2, v)
            elif receiver == "system":
                for k, v in SYSTEM_METHODS.items():
                    add(k, 2, v)
            else:
                for k, v in OBJECT_METHODS.items():
                    add(k, 2, v)
        else:
            for kw in KEYWORDS:
                add(kw, 14)
            for k, v in BUILTINS.items():
                add(k, 3 if k not in ("dom", "system") else 9, v)  # 9 = Module
            for k, v in ID_CONSTANTS.items():
                add(k, 21, v)  # Constant
            for k, v in CCU_SPECIAL_VARS.items():
                add(k, 21, v)  # Constant
            if doc:
                for decl in doc.analysis.decl_list:
                    add(decl.name, 6,
                        f"{decl.type_name or 'var'} {decl.name}" if decl.type_name else f"var {decl.name}")

        self.send_response(msg_id, {"isIncomplete": False, "items": items})

    # --- Hover --------------------------------------------------------------

    def on_hover(self, msg_id, params) -> None:
        uri = params["textDocument"]["uri"]
        pos = params["position"]
        doc = self.documents.get(uri)
        if not doc:
            self.send_response(msg_id, None)
            return
        word, _, _ = word_at(doc, pos["line"], pos["character"])
        if not word:
            self.send_response(msg_id, None)
            return

        text = None
        if word in ALL_DOCS:
            text = f"```hmscript\n{ALL_DOCS[word]}\n```"
        elif word in KEYWORDS_SET:
            text = f"**{word}** — HMScript-Schlüsselwort"
        elif word in doc.analysis.declarations:
            d = doc.analysis.declarations[word]
            tname = d.type_name or "var"
            text = f"```hmscript\n{tname} {d.name}\n```\n\nLokale {('foreach-' if d.kind == 'foreach_var' else '')}Variable."

        if text:
            self.send_response(msg_id, {"contents": {"kind": "markdown", "value": text}})
        else:
            self.send_response(msg_id, None)

    # --- Definition / References -------------------------------------------

    def on_definition(self, msg_id, params) -> None:
        uri = params["textDocument"]["uri"]
        pos = params["position"]
        doc = self.documents.get(uri)
        if not doc:
            self.send_response(msg_id, None)
            return
        word, _, _ = word_at(doc, pos["line"], pos["character"])
        decl = doc.analysis.declarations.get(word)
        if decl:
            self.send_response(msg_id, _location(uri, decl.line, decl.col, decl.end_col))
        else:
            self.send_response(msg_id, None)

    def on_references(self, msg_id, params) -> None:
        uri = params["textDocument"]["uri"]
        pos = params["position"]
        doc = self.documents.get(uri)
        if not doc:
            self.send_response(msg_id, [])
            return
        word, _, _ = word_at(doc, pos["line"], pos["character"])
        refs = doc.analysis.references.get(word, [])
        self.send_response(msg_id, [_location(uri, l, c, ec) for l, c, ec in refs])

    # --- Rename -------------------------------------------------------------

    def on_prepare_rename(self, msg_id, params) -> None:
        uri = params["textDocument"]["uri"]
        pos = params["position"]
        doc = self.documents.get(uri)
        if not doc:
            self.send_response(msg_id, None)
            return
        word, start, end = word_at(doc, pos["line"], pos["character"])
        # Nur lokale, vom Nutzer deklarierte Variablen umbenennbar
        if word and word in doc.analysis.declarations and word not in KEYWORDS_SET:
            self.send_response(msg_id, _range(pos["line"], start, end))
        else:
            self.send_response(msg_id, None)

    def on_rename(self, msg_id, params) -> None:
        uri = params["textDocument"]["uri"]
        pos = params["position"]
        new_name = params["newName"]
        doc = self.documents.get(uri)
        if not doc:
            self.send_response(msg_id, None)
            return
        word, _, _ = word_at(doc, pos["line"], pos["character"])
        if word not in doc.analysis.declarations:
            self.send_response(msg_id, None)
            return
        edits = [{"range": _range(l, c, ec), "newText": new_name}
                 for l, c, ec in doc.analysis.references.get(word, [])]
        self.send_response(msg_id, {"changes": {uri: edits}})

    # --- Document Symbols ---------------------------------------------------

    def on_document_symbol(self, msg_id, params) -> None:
        uri = params["textDocument"]["uri"]
        doc = self.documents.get(uri)
        if not doc:
            self.send_response(msg_id, [])
            return
        symbols = []
        for d in doc.analysis.decl_list:
            rng = _range(d.line, d.col, d.end_col)
            symbols.append({
                "name": d.name,
                "detail": d.type_name or "var",
                "kind": 13,  # Variable
                "range": rng,
                "selectionRange": rng,
            })
        self.send_response(msg_id, symbols)

    # --- Folding ------------------------------------------------------------

    def on_folding_range(self, msg_id, params) -> None:
        uri = params["textDocument"]["uri"]
        doc = self.documents.get(uri)
        if not doc:
            self.send_response(msg_id, [])
            return
        ranges = [{"startLine": s, "endLine": e, "kind": "region"}
                  for s, e in doc.analysis.folds]
        self.send_response(msg_id, ranges)

    # --- Signature Help -----------------------------------------------------

    def on_signature_help(self, msg_id, params) -> None:
        uri = params["textDocument"]["uri"]
        pos = params["position"]
        doc = self.documents.get(uri)
        if not doc:
            self.send_response(msg_id, None)
            return

        # Tokens bis zur Cursor-Position betrachten
        cursor = (pos["line"], pos["character"])
        relevant: list[Token] = []
        for t in doc.tokens:
            if (t.line, t.col) < cursor:
                relevant.append(t)
            else:
                break

        # Rückwärts laufen, offene ( auf Tiefe 0 finden, Kommas zählen
        depth = 0
        commas = 0
        open_idx = -1
        for i in range(len(relevant) - 1, -1, -1):
            t = relevant[i]
            if t.type == "punct":
                if t.value == ")":
                    depth += 1
                elif t.value == "(":
                    if depth == 0:
                        open_idx = i
                        break
                    depth -= 1
                elif t.value == "," and depth == 0:
                    commas += 1

        if open_idx <= 0:
            self.send_response(msg_id, None)
            return

        # Token vor dem ( ist die aufgerufene Funktion / Methode
        name_tok = relevant[open_idx - 1]
        if name_tok.type != "ident" or name_tok.value not in SIGNATURES:
            self.send_response(msg_id, None)
            return

        label, params_info = SIGNATURES[name_tok.value]
        sig = {
            "label": label,
            "documentation": ALL_DOCS.get(name_tok.value, ""),
            "parameters": [{"label": p, "documentation": d} for p, d in params_info],
        }
        active = min(commas, len(params_info) - 1)
        self.send_response(msg_id, {
            "signatures": [sig],
            "activeSignature": 0,
            "activeParameter": active,
        })

    # --- Formatting ---------------------------------------------------------

    def on_formatting(self, msg_id, params) -> None:
        uri = params["textDocument"]["uri"]
        doc = self.documents.get(uri)
        if not doc:
            self.send_response(msg_id, [])
            return
        opts = params.get("options") or {}
        size = int(opts.get("tabSize", 2))
        use_spaces = bool(opts.get("insertSpaces", True))
        indent = (" " * size) if use_spaces else "\t"

        formatted = format_document(doc.text, indent=indent)
        if formatted == doc.text:
            self.send_response(msg_id, [])
            return

        # Vollständiger Ersatz des Dokuments
        last_line = max(len(doc.lines) - 1, 0)
        last_col = len(doc.lines[-1]) if doc.lines else 0
        edit = {
            "range": {
                "start": {"line": 0, "character": 0},
                "end":   {"line": last_line, "character": last_col},
            },
            "newText": formatted,
        }
        self.send_response(msg_id, [edit])

    # --- Code Actions -------------------------------------------------------

    def on_code_action(self, msg_id, params) -> None:
        uri = params["textDocument"]["uri"]
        doc = self.documents.get(uri)
        actions: list[dict] = []
        if doc:
            context = params.get("context") or {}
            diags = context.get("diagnostics") or []
            for d in diags:
                if "bereits deklariert" in d.get("message", ""):
                    actions.append({
                        "title": "Doppelte Deklaration entfernen",
                        "kind": "quickfix",
                        "diagnostics": [d],
                        "edit": {
                            "changes": {
                                uri: [{
                                    "range": d["range"],
                                    "newText": "",
                                }]
                            }
                        },
                        "isPreferred": False,
                    })
                if "Klammern unbalanciert" in d.get("message", ""):
                    actions.append({
                        "title": "Klammer-Balance prüfen & korrigieren",
                        "kind": "quickfix",
                        "diagnostics": [d],
                    })
                if "nicht beendeter String" in d.get("message", ""):
                    actions.append({
                        "title": "Schließendes Anführungszeichen einfügen",
                        "kind": "quickfix",
                        "diagnostics": [d],
                    })
                if "fehlendes Semikolon" in d.get("message", ""):
                    actions.append({
                        "title": "Semikolon einfügen",
                        "kind": "quickfix",
                        "diagnostics": [d],
                        "edit": {
                            "changes": {
                                uri: [{
                                    "range": {
                                        "start": {"line": d["range"]["end"]["line"], "character": d["range"]["end"]["character"]},
                                        "end":   {"line": d["range"]["end"]["line"], "character": d["range"]["end"]["character"]},
                                    },
                                    "newText": ";",
                                }]
                            }
                        },
                        "isPreferred": True,
                    })
        self.send_response(msg_id, actions)

    # --- Workspace Symbols --------------------------------------------------

    def on_workspace_symbol(self, msg_id, params) -> None:
        query = (params.get("query") or "").lower()
        symbols: list[dict] = []
        seen: set[str] = set()
        for doc in self.documents.values():
            for d in doc.analysis.decl_list:
                if d.name not in seen:
                    seen.add(d.name)
                    if query in d.name.lower():
                        symbols.append({
                            "name": d.name,
                            "kind": 13,
                            "location": {
                                "uri": doc.uri,
                                "range": _range(d.line, d.col, d.end_col),
                            },
                        })
        self.send_response(msg_id, symbols)

    # --- Document Highlight -------------------------------------------------

    def on_document_highlight(self, msg_id, params) -> None:
        uri = params["textDocument"]["uri"]
        pos = params["position"]
        doc = self.documents.get(uri)
        if not doc:
            self.send_response(msg_id, [])
            return
        word, _, _ = word_at(doc, pos["line"], pos["character"])
        if not word or word in KEYWORDS_SET:
            self.send_response(msg_id, [])
            return
        refs = doc.analysis.references.get(word, [])
        highlights = [
            {"range": _range(l, c, ec), "kind": 1}  # 1 = Text
            for l, c, ec in refs
        ]
        self.send_response(msg_id, highlights)

    # --- Diagnostics --------------------------------------------------------

    def publish_diagnostics(self, doc: Document) -> None:
        diags: list[dict] = []

        # Pro Zeile: nicht beendete Strings
        for i, line in enumerate(doc.lines):
            code = line.split("!", 1)[0]
            if code.count('"') % 2 != 0:
                diags.append({
                    "range": _range(i, 0, len(line)),
                    "severity": 2,
                    "source": "hmscript-lsp",
                    "message": "Möglicherweise nicht beendeter String",
                })

        # Klammer-Balance über das ganze Dokument
        clean = mask_strings_comments(doc.text)
        bal_p = clean.count("(") - clean.count(")")
        bal_b = clean.count("{") - clean.count("}")
        if bal_p != 0:
            diags.append({
                "range": _range(0, 0, 1),
                "severity": 1,
                "source": "hmscript-lsp",
                "message": f"Runde Klammern unbalanciert: {bal_p:+d}",
            })
        if bal_b != 0:
            diags.append({
                "range": _range(0, 0, 1),
                "severity": 1,
                "source": "hmscript-lsp",
                "message": f"Geschweifte Klammern unbalanciert: {bal_b:+d}",
            })

        # Unused variables
        for name, decl in doc.analysis.declarations.items():
            if name in KEYWORDS_SET or name in CCU_SPECIAL_VARS:
                continue
            refs = doc.analysis.references.get(name, [])
            if len(refs) <= 1:
                diags.append({
                    "range": _range(decl.line, decl.col, decl.end_col),
                    "severity": 3,
                    "source": "hmscript-lsp",
                    "message": f"Variable »{name}« wird nicht verwendet",
                })

        # Fehlende Semikolons (Heuristik)
        semicolon_exempt = {"if", "else", "while", "foreach", "for", "try", "catch", "function"}
        for i, line in enumerate(doc.lines):
            stripped = line.split("!", 1)[0].strip()
            if not stripped:
                continue
            if stripped.endswith(";") or stripped.endswith("{") or stripped.endswith("}"):
                continue
            first_word = stripped.split()[0] if stripped.split() else ""
            if first_word in semicolon_exempt or first_word == "!":
                continue
            if first_word in ("return", "break", "continue") and not stripped.endswith(";"):
                pass
            if stripped.startswith("}") or stripped.startswith("(") or stripped.startswith(")"):
                continue
            last_tok = None
            for t in doc.tokens:
                if t.line == i:
                    last_tok = t
            if last_tok and last_tok.type in ("ident", "number", "string", "punct") and last_tok.value != ";":
                if last_tok.value not in ("{", "}", "(", ")", ","):
                    diags.append({
                        "range": _range(i, max(len(line) - 1, 0), len(line)),
                        "severity": 2,
                        "source": "hmscript-lsp",
                        "message": "Fehlendes Semikolon am Zeilenende",
                    })

        # Doppelt deklarierte Variablen
        for d in doc.analysis.redeclarations:
            first = doc.analysis.declarations.get(d.name)
            msg = f"Variable »{d.name}« wurde bereits deklariert"
            if first:
                msg += f" (zuerst in Zeile {first.line + 1})"
            diags.append({
                "range": _range(d.line, d.col, d.end_col),
                "severity": 2,
                "source": "hmscript-lsp",
                "message": msg,
            })

        self.send_notification("textDocument/publishDiagnostics",
                               {"uri": doc.uri, "diagnostics": diags})


def main() -> None:
    LSPServer().run()


if __name__ == "__main__":
    main()
