"""Request-, Mapping- und Namensdienst (P2b/P2c).

Dieses Modul arbeitet ausschliesslich auf der echten Controller-DB
(``sqlite3``-Schema aus ``migrations/001.sql``). Es gibt keine parallelen
Referenztabellen: Requests sind ``request``-Revisionen, Familienidentitaet
ist ``project_id + external_key``, Zuordnungen sind ``assignment``.

Zusaetzliche Spalten aus ``migrations/requests.sql``:

* ``assignment.mapping_rule``  Herkunft der Zuordnung: ``manual``,
  ``source_name``/``stem`` (automatisch uebernommen), ``auto`` (automatisch,
  derzeit ohne eindeutigen Treffer). ``NULL`` = Altbestand/frisch importiert.
* ``candidate.request_key``  Auftragskennung eines Clips, der ohne Auftrag
  geschnitten wurde und beim Umhaengen seiner Quelle beim alten Auftrag bleibt.
* ``assignment.request_generation``, ``request.mapping_rule``: Altbestand.

Regeln:

* ``request.parse`` ist read-only und liefert einen normalisierten Katalog,
  einen Hash (``catalog_hash``) und ``issues`` je Zeile. Eine ungueltige Zeile
  wird mit Zeilennummer gemeldet und uebersprungen; die uebrigen gelten.
* ``request.commit`` schreibt den Katalog mit erwartetem Hash (CAS) und
  erzeugt pro geaenderte Zeile eine unveraenderliche ``request``-Revision.
  Zuordnungen folgen dem Auftrag auf die neue Revision, eindeutige Treffer
  werden sofort als Zuordnung gespeichert.
* Prioritaet: Nutzer > eindeutiger Quellname > exakter Stamm > ungeloest.
  Mehrdeutige Treffer bleiben Vorschlaege. ``request.list`` holt eindeutige
  Treffer fuer spaeter importierte Quellen nach.
* Ein Clip gehoert zu dem Auftrag, unter dem er geschnitten wurde. Wird seine
  Quelle umgehaengt, behaelt er Auftrag und Namen, ausser der Nutzer verlangt
  ``move_existing``; dann zieht er samt neuem Namen um. Clips ohne eigenen
  Auftrag zaehlen fuer den Auftrag ihrer Quelle.
* ``naming.preview`` / ``naming.apply`` aendern nur die Namensreservierung;
  Variantennummern bleiben. Gesperrt ist ein Clip nur, solange ein
  unterbrochener Export ihn unter dem alten Namen fuehrt.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

from . import store as _store
from .lib import request_plan as _plan
from .review import localized
from .lib.i18n import Messages, tr
from .lib.contracts import (
    canonical_hash,
    normalize_token,
    preview_name,
    safe_token,
    strict_json,
)

# ---------------------------------------------------------------------------
# Konstanten
# ---------------------------------------------------------------------------

METHODS = frozenset({
    "request.parse",
    "request.commit",
    "request.assign",
    "request.bulk_assign",
    "request.list",
    "naming.preview",
    "naming.apply",
})

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_UUID4 = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
)
_RULES = ("manual", "source_name", "stem", "unresolved")
_SCOPES = ("request", "source")

_REQ_INPUT_LIMIT = 4 * 1024 * 1024
_REQ_MAX_ROWS = 2000
_REQ_MAX_SOURCES = 2000
_MAX_ISSUES = 500
_MAX_MOVE = 2000
_AUTO_RULES = ("source_name", "stem", "auto")
_IN_FLIGHT = ("preparing", "prepared", "publishing", "rolling_back")

# Lesbare Meldungen; der Code bleibt der stabile Schluessel.
MESSAGES = Messages({
    "AMBIGUOUS_FIELD": (
        "Ein Feld ist in diesem Eintrag doppelt und unterschiedlich angegeben.",
        "A field is given twice in this entry with different values."),
    "AMBIGUOUS_HINT": (
        "Der Prompt nennt mehrere verschiedene Dateinamen.",
        "The prompt names several different file names."),
    "AMBIGUOUS_SOURCE_NAMES": (
        "Zwei Quellnamen unterscheiden sich nur in Groß-/Kleinschreibung.",
        "Two source names differ only in upper and lower case."),
    "ASSIGNMENT_NOT_FOUND": (
        "Die Quelle hat keinen Zuordnungseintrag. Bitte die Liste neu laden.",
        "The source has no assignment entry. Please reload the list."),
    "BAD_BASE_STEM": (
        "Der neue Name ist als Dateiname nicht verwendbar. Erlaubt sind Buchstaben, Ziffern, Leerzeichen, - und _.",
        "The new name cannot be used as a file name. Letters, digits, spaces, - and _ are allowed."),
    "BAD_EXPECTED_COUNT": (
        "Die Sollzahl muss eine ganze Zahl von 1 bis 100000 sein.",
        "The target count must be a whole number from 1 to 100000."),
    "BAD_ID": (
        "Die Kennung darf nur Buchstaben (A-Z), Ziffern, Punkt, - und _ enthalten und muss mit Buchstabe oder Ziffer beginnen.",
        "The ID may only contain letters (A-Z), digits, period, - and _ and must start with a letter or digit."),
    "BAD_LOOP": (
        "Loop muss ja oder nein sein.",
        "Loop must be yes or no."),
    "BAD_NAME": (
        "Der Name ist als Dateiname nicht verwendbar.",
        "The name cannot be used as a file name."),
    "BAD_PREFIX": (
        "Das Präfix ist als Dateiname nicht verwendbar.",
        "The prefix cannot be used in a file name."),
    "BAD_REQUEST": (
        "Der Eintrag hat weder Kennung noch Namen.",
        "The entry has neither an ID nor a name."),
    "BAD_REQUEST_DOCUMENT": (
        "Das JSON muss eine Liste von Aufträgen oder ein Objekt mit \"requests\" sein.",
        "The JSON must be a list of requests or an object with \"requests\"."),
    "BAD_SCOPE_OR_LOOP": (
        "Geltungsbereich muss request oder source sein, Loop true oder false.",
        "Scope must be request or source, loop must be true or false."),
    "BAD_SOURCE_NAMES": (
        "Die Liste der Quellnamen ist ungültig.",
        "The list of source names is invalid."),
    "BAD_TEXT": (
        "Ein Textfeld ist leer, zu lang oder enthält Steuerzeichen.",
        "A text field is empty, too long or contains control characters."),
    "CANDIDATE_NOT_FOUND": (
        "Der Clip existiert nicht mehr. Bitte die Liste neu laden.",
        "The clip no longer exists. Please reload the list."),
    "CANDIDATE_RETIRED": (
        "Der Clip wurde entfernt und kann nicht umbenannt werden.",
        "The clip was removed and cannot be renamed."),
    "DUPLICATE_FIELD": (
        "Feld mehrfach angegeben; der letzte Wert gilt.",
        "Field given more than once; the last value is used."),
    "DUPLICATE_REQUEST_ID": (
        "Diese Kennung kommt mehrfach vor; nur der erste Eintrag gilt.",
        "This ID appears more than once; only the first entry is used."),
    "DUPLICATE_STEM": (
        "Zwei Aufträge ergeben denselben Dateinamen; ihre Clips teilen sich die Variantennummern.",
        "Two requests result in the same file name; their clips share the clip numbers."),
    "ID_GENERATED": (
        "Keine Kennung angegeben; sie wurde aus dem Namen gebildet.",
        "No ID given; it was created from the name."),
    "ID_TEXT_IGNORED": (
        "Der Text hinter der Kennung wird ignoriert, weil ein eigener Name angegeben ist.",
        "The text after the ID is ignored because a separate name is given."),
    "IMPORT_WARNINGS_REQUIRE_CONFIRMATION": (
        "Der Import hat Warnungen. Bitte zuerst ansehen und bestätigen.",
        "The import has warnings. Please review and confirm them first."),
    "JSON_BLOCK_INVALID": (
        "Das JSON ist fehlerhaft.",
        "The JSON is invalid."),
    "JSON_TRAILING_COMMA": (
        "Überzähliges Komma am Ende einer Liste wurde ignoriert.",
        "An extra comma at the end of a list was ignored."),
    "LABEL_TRUNCATED": (
        "Die Bezeichnung war zu lang und wurde gekürzt.",
        "The label was too long and was shortened."),
    "MAPPING_UNRESOLVED": (
        "Mindestens einer Quelle fehlt ein Auftrag.",
        "At least one source has no request."),
    "MOVE_NEEDS_REQUEST": (
        "Clips können nur in einen Auftrag umziehen, nicht in \"kein Auftrag\".",
        "Clips can only be moved to a request, not to \"no request\"."),
    "MOVE_TOO_LARGE": (
        "Zu viele Clips für einen Umzug in einem Schritt.",
        "Too many clips to move in one step."),
    "NAMED_ARTIFACT_LOCKED": (
        "Ein unterbrochener Export verwendet diesen Clip unter seinem jetzigen Namen. Bitte den Export zuerst abschließen oder verwerfen.",
        "An interrupted export uses this clip under its current name. Please finish or discard the export first."),
    "NAME_ADJUSTED": (
        "Die Bezeichnung enthält Zeichen, die in Dateinamen nicht erlaubt sind; sie wurden im Dateinamen ersetzt.",
        "The label contains characters that are not allowed in file names; they were replaced in the file name."),
    "NAME_CONFLICT": (
        "Der Name ist bereits an einen anderen Clip vergeben.",
        "The name is already used by another clip."),
    "NAME_FALLBACK": (
        "Aus der Bezeichnung lässt sich kein Dateiname bilden; es wird die Kennung verwendet.",
        "No file name can be made from the label; the ID is used instead."),
    "NAME_REQUIRED": (
        "Dem Eintrag fehlt ein Name (Dateiname oder Bezeichnung).",
        "The entry has no name (file name or label)."),
    "NO_SUPPORTED_REQUESTS": (
        "Im Text wurde kein Auftrag erkannt. Pro Zeile ein Auftrag, zum Beispiel: Tür zu, Anzahl: 3",
        "No request was found in the text. Use one line per request, for example: Door close, count: 3"),
    "PROMPT_HINT_CONFLICT_OR_UNSAFE": (
        "Der Dateiname im Prompt ist unklar und wird ignoriert.",
        "The file name in the prompt is unclear and is ignored."),
    "PROPOSED_NAME_MISMATCH": (
        "Der vorgeschlagene Name passt nicht zum Clip. Bitte die Vorschau erneuern.",
        "The proposed name does not match the clip. Please refresh the preview."),
    "REQUEST_LIMIT": (
        "Erlaubt sind 1 bis 2000 Aufträge pro Import.",
        "An import can have 1 to 2000 requests."),
    "REQUEST_NOT_FOUND": (
        "Diesen Auftrag gibt es im Katalog nicht.",
        "This request does not exist in the catalog."),
    "ROW_SKIPPED": (
        "Mindestens ein Eintrag ist ungültig und wird nicht übernommen.",
        "At least one entry is invalid and will not be imported."),
    "SOURCE_LIMIT_OR_DUPLICATE": (
        "Das Projekt hat zu viele Quellen für die Zuordnung.",
        "The project has too many sources to assign."),
    "STALE_MAPPING_PREVIEW": (
        "Die Zuordnung hat sich inzwischen geändert. Bitte die Liste neu laden.",
        "The assignment has changed in the meantime. Please reload the list."),
    "STALE_MOVE_PREVIEW": (
        "Die Clips dieser Quelle haben sich inzwischen geändert. Bitte die Umzugsvorschau erneuern.",
        "The clips of this source have changed in the meantime. Please refresh the move preview."),
    "STALE_NAME": (
        "Der Clip wurde inzwischen geändert. Bitte die Namensvorschau erneuern.",
        "The clip has changed in the meantime. Please refresh the name preview."),
    "STALE_NAME_PREVIEW": (
        "Die Namensvorschau ist veraltet. Bitte erneuern.",
        "The name preview is out of date. Please refresh it."),
    "STALE_REQUEST_CATALOG": (
        "Der Auftragskatalog hat sich seit der Vorschau geändert. Bitte die Vorschau erneuern.",
        "The request catalog has changed since the preview. Please refresh the preview."),
    "STALE_REVISION": (
        "Die Zuordnung wurde inzwischen geändert. Bitte die Liste neu laden.",
        "The assignment has changed in the meantime. Please reload the list."),
    "STRUCTURED_NAME_OVERRIDES_HINT": (
        "Dateiname und Prompt nennen verschiedene Namen; der Dateiname gilt.",
        "The file name and the prompt give different names; the file name is used."),
    "TEXT_TOO_LARGE": (
        "Der Text ist zu groß (höchstens 4 MiB).",
        "The text is too large (4 MiB at most)."),
    "TEXT_TOO_MANY_LINES": (
        "Der Text hat zu viele Zeilen (höchstens 10000).",
        "The text has too many lines (10000 at most)."),
    "TXT_LINEAR": (
        "Freitext wurde zeilenweise gelesen. Bitte die erkannten Aufträge prüfen.",
        "Plain text was read line by line. Please check the requests that were found."),
    "UNKNOWN_ASSIGNMENT": (
        "Die Quelle ist nicht bekannt. Bitte die Liste neu laden.",
        "The source is not known. Please reload the list."),
    "UNKNOWN_FIELD": (
        "Unbekanntes Feld wird ignoriert.",
        "Unknown field is ignored."),
    "UNKNOWN_LABEL": (
        "Unbekannte Angabe wird ignoriert.",
        "Unknown entry is ignored."),
    "UNSAFE_NAME": (
        "Der Dateiname enthält unzulässige Zeichen, Pfadteile oder einen reservierten Windows-Namen.",
        "The file name contains invalid characters, path parts or a reserved Windows name."),
    "UNSAFE_NORMALIZED_NAME": (
        "Aus dem Dateinamen bleibt nichts Verwendbares übrig (keine lateinischen Buchstaben oder Ziffern).",
        "Nothing usable is left of the file name (no Latin letters or digits)."),
    "UNSUPPORTED_LINE": (
        "Zeile wurde nicht verstanden und wird ignoriert.",
        "Line was not understood and is ignored."),
    # Markdown-Adapter (apps/desktop/main/lib/request_ast.mjs)
    "IGNORED_NON_REQUEST_BLOCK": (
        "Codeblock, Zitat oder HTML wird ignoriert.",
        "Code block, quote or HTML is ignored."),
    "HTML_IGNORED": (
        "HTML-Auszeichnung wird ignoriert.",
        "HTML markup is ignored."),
    "SUB_LIST_IGNORED": (
        "Unterpunkte werden ignoriert.",
        "Nested list items are ignored."),
    "TABLE_WITHOUT_REQUEST_ID": (
        "Tabelle ohne Spalte für Kennung oder Namen wird ignoriert.",
        "Table without an ID or name column is ignored."),
    "UNKNOWN_COLUMN": (
        "Unbekannte Spalte wird ignoriert.",
        "Unknown column is ignored."),
    "UNSUPPORTED_HEADING": (
        "Überschrift wurde nicht verstanden.",
        "Heading was not understood."),
    "UNSUPPORTED_SECTION_CONTENT": (
        "Text im Auftrag wurde nicht verstanden und wird ignoriert.",
        "Text in the request was not understood and is ignored."),
    "UNSUPPORTED_TABLE": (
        "Tabelle wurde nicht verstanden.",
        "Table was not understood."),
})


def _uid() -> str:
    return str(uuid.uuid4())


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _is_uuid(value: Any) -> bool:
    return isinstance(value, str) and bool(_UUID4.match(value))


def _dumps(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("JSON_INVALID") from exc


def _loads(raw: Any) -> Any:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValueError("DB_JSON_INVALID")
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise ValueError("DB_JSON_INVALID") from exc


def _text_limited(value: Any, limit: int) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError("BAD_TEXT")
    if len(value.encode("utf-8")) > limit:
        raise ValueError("BAD_TEXT")
    if any(unicodedata.category(c).startswith("C") and c not in "\n\r\t"
           for c in value):
        raise ValueError("BAD_TEXT")
    return value


def _base_normalize(value: str) -> str:
    """Normalisierter Stamm; bekannte Medienendung exakt entfernen."""
    stem = value
    lowered = stem.casefold()
    for ext in (".wav", ".flac", ".aiff", ".aif", ".mp3", ".ogg", ".opus",
                ".m4a", ".aac", ".wma", ".mp4", ".mkv", ".mov", ".webm",
                ".avi", ".m4v", ".ts", ".mts", ".m2ts", ".caf", ".snd",
                ".au", ".w64", ".rf64"):
        if lowered.endswith(ext) and len(stem) > len(ext):
            stem = stem[:-len(ext)]
            break
    return normalize_token(stem)


def _request_key(external_key: str) -> str:
    k = normalize_token(external_key)
    if not k or len(k) > 200:
        raise ValueError("BAD_EXTERNAL_KEY")
    return k


# ---------------------------------------------------------------------------
# Schema-Erweiterung (requests.sql)
# ---------------------------------------------------------------------------

def _ensure_columns(conn: Any) -> None:
    """Additive Spalten sicherstellen (idempotent).

    Wird vor jedem Zugriff aufgerufen; ``ALTER TABLE ADD COLUMN`` ist in
    SQLite billig, wenn die Spalte existiert pruefen wir zuvor via
    ``pragma_table_info``.
    """
    _columns(conn, "request", "mapping_rule", "TEXT")
    _columns(conn, "request", "input_json", "TEXT")
    _columns(conn, "request", "input_hash", "TEXT")
    _columns(conn, "request", "source_names_json", "TEXT")
    _columns(conn, "request", "scope", "TEXT")
    _columns(conn, "assignment", "request_generation", "INTEGER")
    _columns(conn, "assignment", "mapping_rule", "TEXT")
    if _has_column(conn, "candidate", "id"):
        _columns(conn, "candidate", "request_key", "TEXT")


def _has_column(conn: Any, table: str, column: str) -> bool:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    for row in rows:
        # sqlite3.Row unterstuetzt Index und Namen.
        name = row[1] if not hasattr(row, "keys") else row["name"]
        if name == column:
            return True
    return False


def _columns(conn: Any, table: str, column: str, sqltype: str) -> None:
    if _has_column(conn, table, column):
        return
    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {sqltype}")


# ---------------------------------------------------------------------------
# Parser-Eingangs-Normalisierung
# ---------------------------------------------------------------------------

def _issue(severity: str, code: str, *, row: Optional[int] = None,
           rid: Optional[str] = None, line: Optional[int] = None,
           detail: Optional[str] = None, message: Optional[str] = None) -> dict[str, Any]:
    """Ein Befund zum Import; ``message`` ist ohne weiteres Zutun anzeigbar."""
    if message is None:
        where = []
        if line is not None:
            where.append(tr(f"Zeile {line}", f"Line {line}"))
        elif row is not None:
            where.append(tr(f"Eintrag {row}", f"Entry {row}"))
        if rid:
            where.append(f"({rid[:60]})")
        base, _, extra = code.partition(":")
        shown = detail or extra or None
        text = MESSAGES.get(base, code)
        message = ((" ".join(where) + ": ") if where else "") + text \
            + (f" [{shown[:80]}]" if shown else "")
    return {"severity": severity, "code": code[:128], "message": message[:600],
            "row": row, "id": rid, "line": line}


def _warning_codes(issues: list[dict[str, Any]]) -> list[str]:
    """Codes, die eine Bestaetigung verlangen (``info`` gehoert nicht dazu)."""
    codes = {i["code"] for i in issues if i["severity"] != "info"}
    if any(i["severity"] == "error" for i in issues):
        codes.add("ROW_SKIPPED")
    return sorted(codes)[:2000]


def _coerce_document(q: Mapping[str, Any]) -> dict[str, Any]:
    """Liest ``q["input"]`` (roh/AST-Objekt) oder ``q["json"]`` (String).

    Ergebnis: ``{"requests", "issues", "warnings", "source"}``.
    """
    raw_input = q.get("input")
    raw_json = q.get("json")
    if (raw_input is None) == (raw_json is None):
        raise ValueError("BAD_INPUT")
    input_obj: Any = raw_input if raw_input is not None else raw_json

    if isinstance(input_obj, str):
        return _parse_text(input_obj)
    if not isinstance(input_obj, dict):
        raise ValueError("BAD_INPUT")
    kind = input_obj.get("kind")
    if kind in ("json", "txt"):
        raw = input_obj.get("raw")
        if not isinstance(raw, str):
            raise ValueError("BAD_INPUT")
        return _parse_json(raw) if kind == "json" else _parse_text(raw)
    if kind == "requests":
        document = input_obj.get("document")
        codes = input_obj.get("warnings") or []
        extra = input_obj.get("issues") or []
        lines = input_obj.get("lines")
        if not isinstance(document, dict) or not isinstance(codes, list) \
                or any(not isinstance(w, str) for w in codes) \
                or not isinstance(extra, list) or any(not isinstance(i, dict) for i in extra):
            raise ValueError("BAD_INPUT")
        if not isinstance(lines, list) or any(type(n) is not int for n in lines):
            lines = None
        issues = [_issue(
            "error" if i.get("severity") == "error" else "warning",
            str(i.get("code") or "UNSUPPORTED_LINE"),
            line=i["line"] if type(i.get("line")) is int else None,
            detail=i["detail"] if isinstance(i.get("detail"), str) else None,
        ) for i in extra[:_MAX_ISSUES]]
        named = {i["code"] for i in issues}
        issues += [_issue("warning", c) for c in dict.fromkeys(codes)
                   if c and c not in named]
        return _parse_strict_document(document, lines=lines, issues=issues)
    raise ValueError("BAD_INPUT")


_FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})[^\n]*\n(.*?)^[ \t]*\1[ \t]*$", re.S | re.M)
_JSON_TOKEN = re.compile(r'"(?:[^"\\\n]|\\.)*"|[{}\[\],\n]|[^\s"{}\[\],]+')


def _looks_json(text: str) -> bool:
    head = text.lstrip()
    return head.startswith("{") or bool(re.match(r"\[\s*[{\]]", head))


def _blank(text: str) -> str:
    """Leert Text, behaelt aber Zeilenumbrueche (Zeilennummern bleiben)."""
    return "\n" * text.count("\n")


def _parse_text(raw: str) -> dict[str, Any]:
    """JSON oder Freitext; BOM, CRLF und Code-Zaeune sind unerheblich."""
    text = raw.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if len(text.encode("utf-8", "replace")) > _REQ_INPUT_LIMIT:
        raise ValueError("TEXT_TOO_LARGE")
    if _looks_json(text):
        return _parse_json(text)
    blocks = [m for m in _FENCE.finditer(text) if _looks_json(m.group(2))]
    if len(blocks) == 1:
        # Zeilennummern des umgebenden Textes beibehalten.
        return _parse_json(_blank(text[:blocks[0].start(2)]) + blocks[0].group(2))
    return _parse_txt(text)


def _json_prepare(text: str) -> tuple[str, list[int], list[int]]:
    """Entfernt ueberzaehlige Kommata und merkt sich die Zeile je Auftrag."""
    stack: list[str] = []
    row_lines: list[int] = []
    commas: list[tuple[int, int]] = []
    line = 1
    comma: Optional[tuple[int, int]] = None
    for m in _JSON_TOKEN.finditer(text):
        tok = m.group()
        if tok == "\n":
            line += 1
            continue
        if tok == ",":
            comma = (m.start(), line)
            continue
        if tok in "]}":
            if comma is not None:
                commas.append(comma)
            if stack:
                stack.pop()
        elif tok in "[{":
            if tok == "{" and stack in (["["], ["{", "["]):
                row_lines.append(line)
            stack.append(tok)
        comma = None
    if commas:
        chars = list(text)
        for pos, _ in commas:
            chars[pos] = " "
        text = "".join(chars)
    return text, row_lines, [n for _, n in commas]


def _parse_json(raw: str) -> dict[str, Any]:
    text = raw.lstrip("\ufeff").replace("\r\n", "\n")
    clean, lines, commas = _json_prepare(text)
    try:
        document = strict_json(clean.encode("utf-8"), _REQ_INPUT_LIMIT)
    except json.JSONDecodeError as exc:
        raise _store.StoreError(
            "JSON_BLOCK_INVALID",
            tr(f"Das JSON ist in Zeile {exc.lineno}, Spalte {exc.colno} fehlerhaft. "
               "(JSON_BLOCK_INVALID)",
               f"The JSON has an error in line {exc.lineno}, column {exc.colno}. "
               "(JSON_BLOCK_INVALID)")) from exc
    except ValueError as exc:
        raise _store.StoreError(
            "JSON_BLOCK_INVALID",
            tr(f"Das JSON ist nicht verwendbar: {exc}. (JSON_BLOCK_INVALID)",
               f"The JSON cannot be used: {exc}. (JSON_BLOCK_INVALID)")) from exc
    if isinstance(document, list):
        document = {"schema_version": 1, "requests": document}
    elif isinstance(document, dict) and "requests" in document:
        document = {"schema_version": 1, **document}
    rows = document.get("requests") if isinstance(document, dict) else None
    if not isinstance(rows, list) or len(rows) != len(lines):
        lines = None
    issues = [_issue("warning", "JSON_TRAILING_COMMA", line=n) for n in commas[:20]]
    return _parse_strict_document(document, lines=lines, issues=issues)


def _parse_strict_document(document: Any, *, lines: Optional[list[int]] = None,
                           issues: Optional[list[dict[str, Any]]] = None) -> dict[str, Any]:
    if not isinstance(document, dict) or set(document) != {"schema_version", "requests"}:
        raise ValueError("BAD_REQUEST_DOCUMENT")
    if type(document["schema_version"]) is not int or document["schema_version"] != 1:
        raise ValueError("BAD_REQUEST_DOCUMENT")
    rows = document["requests"]
    if not isinstance(rows, list) or not (1 <= len(rows) <= _REQ_MAX_ROWS):
        raise ValueError("REQUEST_LIMIT")
    return _finish(rows, lines, list(issues or []), "json")


def _finish(rows: list[Any], lines: Optional[list[int]],
            issues: list[dict[str, Any]], source: str) -> dict[str, Any]:
    """Zeilen einzeln pruefen; erst wenn keine gueltig ist, scheitert der Import."""
    if len(rows) > _REQ_MAX_ROWS:
        raise ValueError("REQUEST_LIMIT")
    rows = _fill_ids(rows, lines, issues)
    parsed = _plan.parse_rows(rows, lines)
    found = [_issue(i["severity"], i["code"], row=i["row"], rid=i["id"], line=i["line"])
             for i in parsed["issues"]]
    if not parsed["requests"]:
        errors = [i for i in found if i["severity"] == "error"]
        text = " ".join(i["message"] for i in errors[:3])
        raise _store.StoreError(errors[0]["code"], f"{text} ({errors[0]['code']})")
    issues = issues + found
    return {"requests": parsed["requests"], "issues": issues,
            "warnings": _warning_codes(issues), "source": source}


def _fill_ids(rows: list[Any], lines: Optional[list[int]],
              issues: list[dict[str, Any]]) -> list[Any]:
    """Fehlende Kennungen aus dem Namen bilden, nicht aus der Position.

    Die Kennung ist die Identitaet des Auftrags. Eine laufende Nummer wuerde
    beim Einfuegen einer Zeile alle folgenden Auftraege vertauschen.
    """
    used = {r["id"] for r in rows if isinstance(r, dict) and isinstance(r.get("id"), str)}
    out: list[Any] = []
    for index, row in enumerate(rows):
        name = (row.get("filename") or row.get("label")) if isinstance(row, dict) else None
        if not isinstance(name, str) or not name.strip() or row.get("id") not in (None, ""):
            out.append(row)
            continue
        base = _plan.stem_of(name)
        if base is None:
            digest = canonical_hash({"name": name})[:8]
            base = f"request_{digest}"
        key, n = base, 2
        while key in used:
            key, n = f"{base}_{n}", n + 1
        used.add(key)
        out.append({**row, "id": key})
        issues.append(_issue("info", "ID_GENERATED", row=index + 1, rid=key,
                             line=lines[index] if lines else None))
    return out


# -- Freitext ---------------------------------------------------------------

_LABELS = {
    "id": "id", "kennung": "id", "request id": "id", "request-id": "id",
    "auftrag": "id", "auftrags-id": "id", "request": "id", "anforderung": "id",
    "dateiname": "filename", "filename": "filename",
    "wunsch-dateiname": "filename", "output filename": "filename",
    "asset name": "filename", "datei": "filename",
    "label": "label", "name": "label", "bezeichnung": "label", "titel": "label",
    "soll": "expected_count", "sollzahl": "expected_count",
    "expected_count": "expected_count", "anzahl": "expected_count",
    "stück": "expected_count", "stueck": "expected_count", "stk": "expected_count",
    "stückzahl": "expected_count", "menge": "expected_count",
    "count": "expected_count", "qty": "expected_count",
    "scope": "scope", "geltungsbereich": "scope",
    "loop": "loop", "prompt": "prompt",
    "target_description": "target_description",
    "beschreibung": "target_description", "description": "target_description",
    "source_names": "source_names", "quellen": "source_names",
    "quelle": "source_names", "quelldateien": "source_names",
}
_SCOPE_WORDS = {"request": "request", "auftrag": "request",
                "source": "source", "quelle": "source", "pro quelle": "source"}
_BULLET = re.compile(r"^(?:[-*+•·–]\s+(?:\[[ xX]\]\s+)?|\(?\d{1,4}[.)]\s+)")
_LABEL_LINE = re.compile(
    r"^(?:\*\*|__)?\s*([^\W\d_][\w .\-]{0,39}?)\s*(?:\*\*|__)?\s*:\s*(?:\*\*|__)?\s*(.*?)\s*$")
_FIELD_SPLIT = re.compile(
    r"\s*[,;|]\s*(?=(?:\*\*)?(?:" + "|".join(
        re.escape(k) for k in sorted(_LABELS, key=len, reverse=True))
    + r")\s*(?:\*\*)?\s*:)", re.I)
_COUNT_WORDS = r"(?:Anzahl|Sollzahl|Soll|Stückzahl|Stück|Stueck|Stk\.?|Menge|expected_count|count|qty)"
_LEAD_COUNT = re.compile(r"^(?:(\d{1,6})\s*[x×]|[x×]\s*(\d{1,6}))[\s:]+(?=\S)", re.I)
_TAIL_COUNTS = (
    re.compile(r"[\s,;|(\[–—-]+" + _COUNT_WORDS + r"\s*[:=]?\s*(\d{1,6})\s*[)\]]?$", re.I),
    re.compile(r"[\s,;|(\[–—-]+(?:(\d{1,6})\s*[x×]|[x×]\s*(\d{1,6}))\s*[)\]]?$", re.I),
    re.compile(r"[\s,;|(\[–—-]+(\d{1,6})\s*(?:Stück|Stueck|Stk\.?|mal|Varianten|pcs)\s*[)\]]?$", re.I),
)
_ID_PREFIX = re.compile(
    r"^(?:\[([A-Za-z0-9][A-Za-z0-9_.-]{0,127})\]\s*:?\s*"
    r"|([A-Za-z0-9][A-Za-z0-9_.-]{0,127})(?:\s*:\s+|\s+[-–—|]\s+|\t+))(?=\S)")


def _unwrap(value: str) -> str:
    value = value.strip()
    for mark in ("`", "**"):
        if value.startswith(mark) and value.endswith(mark) and len(value) >= 2 * len(mark):
            value = value[len(mark):-len(mark)].strip()
    return value


def _take_count(text: str) -> tuple[str, Optional[int]]:
    """Loest eine Mengenangabe (``3x``, ``x3``, ``Anzahl: 3``) vom Namen."""
    m = _LEAD_COUNT.match(text)
    if m:
        return text[m.end():].strip(), int(m.group(1) or m.group(2))
    for pattern in _TAIL_COUNTS:
        m = pattern.search(text)
        rest = text[:m.start()].strip() if m else ""
        if m and rest:
            return rest, int(next(g for g in m.groups() if g))
    return text, None


def _txt_count(value: str) -> Any:
    if value.casefold() in ("null", "unbekannt", "offen", "-", "?"):
        return None
    m = re.fullmatch(r"(?:[x×]\s*)?(\d{1,6})\s*(?:[x×]|Stück|Stueck|Stk\.?|mal)?", value, re.I)
    return int(m.group(1)) if m else value  # Text faellt bei der Pruefung auf


def _is_id_like(token: str) -> bool:
    """``DOOR``, ``PK-1`` oder ``tuer_zu`` ja; ``Tür`` oder ``Wind`` nein."""
    return token.isupper() or "_" in token or any(c.isdigit() for c in token)


def _parse_txt(raw: str) -> dict[str, Any]:
    """Freitext: Bloecke mit Angaben oder eine Liste mit einem Auftrag je Zeile.

    Kommt am Zeilenanfang eine bekannte Angabe vor (``ID:``, ``Name:``,
    ``Anzahl:`` ...), ist es die Blockform: jede ID, oder bei Bloecken ohne
    fuehrende ID jede wiederholte Angabe, beginnt einen neuen Auftrag. Sonst
    ist jede Zeile ein Auftrag: ``[Punkt/Nummer] [ID:] Name [3x | Anzahl: 3]``.
    """
    if not isinstance(raw, str):
        raise ValueError("BAD_INPUT")
    if len(raw.encode("utf-8", "replace")) > _REQ_INPUT_LIMIT:
        raise ValueError("TEXT_TOO_LARGE")
    lines = raw.lstrip("\ufeff").split("\n")
    if len(lines) > 10000:
        raise ValueError("TEXT_TOO_MANY_LINES")
    entries: list[tuple[int, str, bool]] = []
    for number, line in enumerate(lines, 1):
        text = line.strip()
        if not text or text.startswith("#") or re.fullmatch(r"(?:`{3,}|~{3,}).*|[-=_*~]{3,}", text):
            continue
        bullet = _BULLET.match(text)
        entries.append((number, text[bullet.end():].strip() if bullet else text,
                        bullet is not None))

    def _known(text: str) -> Optional[re.Match[str]]:
        m = _LABEL_LINE.match(text)
        return m if m and m.group(1).strip().casefold() in _LABELS else None

    issues: list[dict[str, Any]] = []
    if any(_known(text) for _, text, _ in entries):
        rows, row_lines = _txt_blocks(entries, issues)
    else:
        rows, row_lines = _txt_list(entries, issues)
    if not rows:
        raise ValueError("NO_SUPPORTED_REQUESTS")
    issues.append(_issue("warning", "TXT_LINEAR"))
    return _finish(rows, row_lines, issues, "txt")


def _txt_list(entries: list[tuple[int, str, bool]],
              issues: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[int]]:
    rows: list[dict[str, Any]] = []
    lines: list[int] = []
    only_bullets = any(bullet for _, _, bullet in entries)
    for number, text, bullet in entries:
        if (only_bullets and not bullet) or text.endswith(":"):
            issues.append(_issue("warning", "UNSUPPORTED_LINE", line=number, detail=text))
            continue
        row: dict[str, Any] = {}
        text, count = _take_count(_unwrap(text))
        m = _ID_PREFIX.match(text)
        if m and (m.group(1) or _is_id_like(m.group(2))):
            row["id"] = m.group(1) or m.group(2)
            text = text[m.end():].strip()
        if count is None:
            text, count = _take_count(text)
        row["label"] = _unwrap(text)
        if count is not None:
            row["expected_count"] = count
        rows.append(row)
        lines.append(number)
    return rows, lines


def _txt_blocks(entries: list[tuple[int, str, bool]],
                issues: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[int]]:
    rows: list[dict[str, Any]] = []
    lines: list[int] = []
    beside: dict[int, tuple[str, int]] = {}  # Text hinter der Kennung
    current: Optional[dict[str, Any]] = None
    id_first = False
    for number, text, _ in entries:
        pieces = [text]
        m = _LABEL_LINE.match(text)
        if m and _LABELS.get(m.group(1).strip().casefold()) not in ("prompt", "target_description"):
            pieces = _FIELD_SPLIT.split(text)
        for piece in pieces:
            m = _LABEL_LINE.match(piece)
            if not m:
                issues.append(_issue("warning", "UNSUPPORTED_LINE", line=number, detail=piece))
                continue
            key = _LABELS.get(m.group(1).strip().casefold())
            if key is None:
                issues.append(_issue("warning", "UNKNOWN_LABEL", line=number,
                                     detail=m.group(1).strip()))
                continue
            value = _unwrap(m.group(2))
            if not value:
                continue
            repeated = current is not None and key in current
            if current is None or (repeated and (key == "id" or not id_first)):
                current = {}
                id_first = key == "id"
                rows.append(current)
                lines.append(number)
            elif repeated:
                issues.append(_issue("warning", "DUPLICATE_FIELD", line=number,
                                     rid=current.get("id"), detail=m.group(1).strip()))
            if key == "id":
                split = re.match(r"(\S+?)[,;:]?\s+(?:[-–—|]\s+)?(.+)$", value)
                if split and _ID_RE.match(split.group(1)):
                    value = split.group(1)
                    beside[len(rows) - 1] = (split.group(2), number)
                current["id"] = value
            elif key == "expected_count":
                current[key] = _txt_count(value)
            elif key == "loop":
                low = value.casefold()
                current[key] = (True if low in ("true", "ja", "yes", "1") else
                                False if low in ("false", "nein", "no", "0") else value)
            elif key == "source_names":
                current[key] = [x.strip() for x in value.split(";") if x.strip()]
            elif key == "scope":
                current[key] = _SCOPE_WORDS.get(value.casefold(), value)
            else:
                current[key] = value
    for index, (text, number) in beside.items():
        row = rows[index]
        if row.get("filename") or row.get("label"):
            issues.append(_issue("warning", "ID_TEXT_IGNORED", line=number,
                                 rid=row["id"], detail=text))
            continue
        row["label"], count = _take_count(text)
        if count is not None:
            row.setdefault("expected_count", count)
    return rows, lines


# ---------------------------------------------------------------------------
# Katalog-Snapshot
# ---------------------------------------------------------------------------

def _latest_revision(conn: Any, external_key: str) -> Optional[Any]:
    return conn.execute(
        "SELECT id, revision, external_key, label, base_name, expected_count, "
        "scope, mapping_rule, source_names_json, input_hash "
        "FROM request WHERE project_id=? AND external_key=? "
        "ORDER BY revision DESC LIMIT 1",
        (None, external_key),  # placeholder ersetzt durch Aufrufer
    ).fetchone()


def _row_to_dto(row: Any) -> dict[str, Any]:
    source_names = _loads(row["source_names_json"]) if row["source_names_json"] else []
    return {
        "request_id": row["id"],
        "external_key": row["external_key"],
        "revision": int(row["revision"]),
        "label": row["label"],
        "base_name": row["base_name"],
        "expected_count": int(row["expected_count"]) if row["expected_count"] is not None else None,
        "scope": row["scope"] if row["scope"] is not None else "request",
        "mapping_rule": row["mapping_rule"] or "unresolved",
        "source_names": source_names,
        "input_hash": row["input_hash"],
    }


def _load_catalog(conn: Any, project_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, revision, external_key, label, base_name, expected_count, "
        "scope, mapping_rule, source_names_json, input_hash "
        "FROM request WHERE project_id=? "
        "AND revision = (SELECT MAX(r2.revision) FROM request r2 "
        "                WHERE r2.project_id=request.project_id "
        "                AND r2.external_key=request.external_key) "
        "ORDER BY external_key",
        (project_id,),
    ).fetchall()
    return [_row_to_dto(r) for r in rows]


def _catalog_hash(catalog: list[dict[str, Any]]) -> str:
    return canonical_hash({
        "version": "request_catalog_v1",
        "rows": [
            {
                "external_key": row["external_key"],
                "revision": row["revision"],
                "input_hash": row["input_hash"],
            }
            for row in catalog
        ],
    })


def _preview_catalog_hash(catalog: list[dict[str, Any]],
                          input_hash: str) -> str:
    """Bindet den Preview-Hash an den aktuell gespeicherten Katalogzustand
    und den neuen Inputhash. Aendert sich der Katalog zwischen Preview und
    Commit, liefert dieselbe Eingabe einen anderen Hash (CAS)."""
    return canonical_hash({
        "version": "request_catalog_preview_v1",
        "catalog_hash": _catalog_hash(catalog),
        "input_hash": input_hash,
    })


def _sources_snapshot(conn: Any, project_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT sa.id AS alias_id, sa.observed_basename AS basename, "
        "       s.sha256 AS sha256, s.id AS source_id "
        "FROM source_alias sa JOIN source s ON s.id=sa.source_id "
        "WHERE s.project_id=? ORDER BY s.import_order, sa.import_order, sa.id",
        (project_id,),
    ).fetchall()
    if len(rows) > _REQ_MAX_SOURCES:
        raise ValueError("SOURCE_LIMIT_OR_DUPLICATE")
    return [
        {
            "alias_id": r["alias_id"],
            "basename": r["basename"],
            "sha256": r["sha256"],
            "source_id": r["source_id"],
        }
        for r in rows
    ]


def _assignments_snapshot(conn: Any, project_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT a.id AS assignment_id, a.source_alias_id AS alias_id, "
        "       a.request_id AS request_id, a.request_generation AS generation, "
        "       s.sha256 AS source_sha256, sa.observed_basename AS basename "
        "FROM assignment a "
        "JOIN source s ON s.id=a.source_id "
        "LEFT JOIN source_alias sa ON sa.id=a.source_alias_id "
        "WHERE a.project_id=? ORDER BY a.order_index, a.id",
        (project_id,),
    ).fetchall()
    return [
        {
            "assignment_id": r["assignment_id"],
            "alias_id": r["alias_id"],
            "request_id": r["request_id"],
            "request_generation": int(r["generation"] or 0),
            "source_sha256": r["source_sha256"],
            "basename": r["basename"] or "",
        }
        for r in rows
    ]


def _assignment_hash(snapshot: list[dict[str, Any]]) -> str:
    return canonical_hash({"version": "request_assignment_snapshot_v1",
                           "rows": snapshot})


def _assignment_rows(conn: Any, project_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT a.id, a.source_id, a.source_alias_id AS alias_id, a.request_id, "
        "       a.request_generation, a.state_version, a.mapping_rule, r.external_key "
        "FROM assignment a LEFT JOIN request r ON r.id=a.request_id "
        "WHERE a.project_id=? ORDER BY a.order_index, a.id",
        (project_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def _is_automatic(row: Mapping[str, Any]) -> bool:
    """True, wenn die Zuordnung nie von Hand gesetzt oder aufgehoben wurde.

    Altbestand ohne ``mapping_rule`` stammt aus der Zeit, als es nur manuelle
    Zuordnungen gab: dort gilt nur eine unberuehrte Zeile als automatisch.
    """
    if row["mapping_rule"] is not None:
        return row["mapping_rule"] in _AUTO_RULES
    return (row["request_id"] is None and int(row["state_version"] or 0) == 0
            and int(row["request_generation"] or 0) == 0)


def _manual_overrides(conn: Any, project_id: str) -> dict[str, Optional[str]]:
    """Von Hand gesetzte (oder bewusst aufgehobene) Zuordnungen je Alias."""
    overrides: dict[str, Optional[str]] = {}
    for row in _assignment_rows(conn, project_id):
        alias_id = row["alias_id"]
        if not isinstance(alias_id, str) or not alias_id or _is_automatic(row):
            continue
        overrides.setdefault(alias_id, row["external_key"])
    return overrides


def _request_external_key(conn: Any, request_id: Optional[str]) -> Optional[str]:
    if request_id is None:
        return None
    row = conn.execute("SELECT external_key FROM request WHERE id=?",
                       (request_id,)).fetchone()
    return row["external_key"] if row is not None else None


def _set_assignment(conn: Any, assignment_id: str, old_key: Optional[str],
                    new_key: Optional[str], request_id: Optional[str],
                    rule: str) -> None:
    """Haengt eine Quelle um; vorhandene Clips behalten ihren Auftrag.

    Clips, die ohne Auftrag geschnitten wurden, zaehlten bisher fuer den alten
    Auftrag der Quelle. Vor dem Wechsel wird das an ihnen festgehalten.
    """
    if old_key is not None and old_key != new_key:
        conn.execute(
            "UPDATE candidate SET request_key=? WHERE assignment_id=? "
            "AND request_key IS NULL AND name_namespace NOT LIKE 'req:%'",
            (old_key, assignment_id),
        )
    conn.execute(
        "UPDATE assignment SET request_id=?, mapping_rule=?, "
        "state_version=state_version+1, request_generation=1 WHERE id=?",
        (request_id, rule, assignment_id),
    )


def _sync_plan(conn: Any, project_id: str) -> tuple[list[tuple], list[tuple]]:
    """Offene Folgeaenderungen: (auf neue Revision zeigen, automatisch zuordnen)."""
    catalog = _load_catalog(conn, project_id)
    if not catalog:
        return [], []
    latest = {r["external_key"]: r["request_id"] for r in catalog}
    rows = _assignment_rows(conn, project_id)
    follow = [(latest[r["external_key"]], r["id"]) for r in rows
              if r["external_key"] in latest and r["request_id"] != latest[r["external_key"]]]
    proposals = {m["alias_id"]: m for m in _propose_mapping(
        _sources_snapshot(conn, project_id), catalog, _manual_overrides(conn, project_id))}
    assign: list[tuple] = []
    for row in rows:
        proposal = proposals.get(row["alias_id"])
        if proposal is None or proposal["rule"] == "manual" or not _is_automatic(row):
            continue
        matched = proposal["status"] == "matched"
        key = proposal["request_external_key"] if matched else None
        rule = proposal["rule"] if matched else "auto"
        if key == row["external_key"] and (key is None or rule == row["mapping_rule"]):
            continue
        assign.append((row["id"], row["external_key"], key,
                       latest[key] if key is not None else None, rule))
    return follow, assign


def _sync_mapping(conn: Any, project_id: str) -> int:
    """Fuehrt ``_sync_plan`` in der laufenden Transaktion aus."""
    follow, assign = _sync_plan(conn, project_id)
    for request_id, assignment_id in follow:
        conn.execute("UPDATE assignment SET request_id=? WHERE id=?",
                     (request_id, assignment_id))
    for assignment_id, old_key, key, request_id, rule in assign:
        _set_assignment(conn, assignment_id, old_key, key, request_id, rule)
    return sum(1 for a in assign if a[2] is not None)


def _clip_rows(conn: Any, project_id: str) -> list[dict[str, Any]]:
    """Aktive Clips mit dem Auftrag, zu dem sie gehoeren (``owner``)."""
    own = f"req:{project_id}:"
    out = []
    for r in conn.execute(
        "SELECT c.id AS candidate_id, c.assignment_id, c.name_namespace, "
        "       c.request_key, c.variant_no, c.state_version, c.current_revision_id, "
        "       a.source_id, a.source_alias_id AS alias_id, r.external_key AS source_key, "
        "       n.canonical_name_key AS stem "
        "FROM candidate c JOIN assignment a ON a.id=c.assignment_id "
        "LEFT JOIN request r ON r.id=a.request_id "
        "LEFT JOIN name_reservation n ON n.candidate_id=c.id "
        "WHERE a.project_id=? AND c.lifecycle='active' "
        "ORDER BY c.variant_no, c.created_at, c.id",
        (project_id,),
    ).fetchall():
        row = dict(r)
        namespace = row["name_namespace"]
        row["owner"] = row["request_key"] or (
            namespace[len(own):] if namespace.startswith(own) else None) or row["source_key"]
        out.append(row)
    return out


# ---------------------------------------------------------------------------
# mapping(): aus lib.request_plan, auf DB-Snapshot angewendet
# ---------------------------------------------------------------------------

def _propose_mapping(sources: list[dict[str, Any]],
                     catalog: list[dict[str, Any]],
                     explicit: Optional[Mapping[str, Optional[str]]]) -> list[dict[str, Any]]:
    plan_sources = [{"alias_id": s["alias_id"], "sha256": s["sha256"],
                     "basename": s["basename"]} for s in sources]
    plan_requests = [
        {
            "id": r["external_key"],
            "base": r["base_name"],
            "source_names": r["source_names"],
            "filename": r["base_name"],
            "label": r["label"],
            "expected_count": r["expected_count"],
            "scope": r["scope"],
            "target_description": None,
            "loop": False,
            "prompt": None,
        }
        for r in catalog
    ]
    # Die Plan-Funktion erwartet explizit Request-IDs; wir normalisieren
    # externen Schluessel via request_plan.ident (gleiches Muster).
    try:
        rows = _plan.mapping(plan_sources, plan_requests, explicit)
    except ValueError:
        raise
    by_alias = {s["alias_id"]: s for s in sources}
    request_by_key = {r["external_key"]: r for r in catalog}
    out: list[dict[str, Any]] = []
    for row in rows:
        src = by_alias.get(row["alias_id"])
        if src is None:
            raise ValueError("UNKNOWN_MAPPING_ID")
        request = request_by_key.get(row["request_id"]) if row["request_id"] else None
        rule = row["rule"] if row["rule"] in _RULES else "unresolved"
        status = row["status"]
        if rule != "manual" and status == "matched":
            rule = rule
        elif rule != "unresolved" and status != "matched":
            rule = "unresolved"
        out.append({
            "alias_id": row["alias_id"],
            "source_sha256": src["sha256"],
            "basename": src["basename"],
            "rule": rule,
            "request_external_key": request["external_key"] if request else None,
            "request_id": request["request_id"] if request else None,
            "request_revision": request["revision"] if request else None,
            "options": list(row.get("options") or []),
            "status": status,
        })
    return out


# ---------------------------------------------------------------------------
# Publik: request.parse
# ---------------------------------------------------------------------------

def _request_parse(p: Any, q: Mapping[str, Any]) -> dict[str, Any]:
    doc = _coerce_document(q)
    input_hash = _catalog_hash([
        {"external_key": r["id"], "revision": 1,
         "input_hash": canonical_hash(r)}
        for r in doc["requests"]
    ])
    stored = _load_catalog(p.db, p.id)
    rows = [
        {
            "external_key": r["id"],
            "base_name": r["base"],
            "label": r["label"] or r["base"],
            "filename": r["filename"],
            "expected_count": r["expected_count"],
            "scope": r["scope"],
            "loop": bool(r["loop"]),
            "source_names": r["source_names"],
            "target_description": r["target_description"],
            "prompt": None if r["prompt"] is None else "stored",
            "parser_rule": "structured" if r["filename"] else
                            "label" if r["prompt"] is None or
                            r["base"] == _plan.stem_of(r["label"]) else "prompt_hint",
            "input_hash": canonical_hash(r),
        }
        for r in doc["requests"]
    ]
    issues = doc["issues"] + _duplicate_stems(rows, stored)
    return {
        "source": doc["source"],
        "catalog_hash": _preview_catalog_hash(stored, input_hash),
        "rows": rows,
        "warnings": _warning_codes(issues),
        # Fehler zuerst, damit die Obergrenze nie einen verdeckt.
        "issues": sorted(issues, key=lambda i: ("error", "warning", "info").index(
            i["severity"]))[:_MAX_ISSUES],
        "issues_total": len(issues),
        "skipped": sum(1 for i in issues if i["severity"] == "error"),
    }


def _duplicate_stems(rows: list[dict[str, Any]],
                     stored: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Warnt, wenn zwei Auftraege denselben Dateinamen-Stamm ergeben."""
    incoming = {r["external_key"] for r in rows}
    first = {r["base_name"]: r for r in reversed(stored)
             if r["external_key"] not in incoming}
    out = []
    for index, row in enumerate(rows):
        other = first.setdefault(row["base_name"], row)
        if other is row:
            continue
        out.append(_issue(
            "warning", "DUPLICATE_STEM", row=index + 1, rid=row["external_key"],
            message=tr(
                f"Die Aufträge {other['external_key']} (\"{other['label'][:60]}\") und "
                f"{row['external_key']} (\"{row['label'][:60]}\") ergeben denselben "
                f"Dateinamen \"{row['base_name']}\". Ihre Clips teilen sich die "
                "Variantennummern und sind am Namen nicht zu unterscheiden.",
                f"The requests {other['external_key']} (\"{other['label'][:60]}\") and "
                f"{row['external_key']} (\"{row['label'][:60]}\") result in the same "
                f"file name \"{row['base_name']}\". Their clips share the clip numbers "
                "and cannot be told apart by name.")))
    return out


# ---------------------------------------------------------------------------
# Publik: request.commit
# ---------------------------------------------------------------------------

def _validate_explicit_mapping(raw: Any) -> dict[str, Optional[str]]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("BAD_EXPLICIT")
    out: dict[str, Optional[str]] = {}
    for k, v in raw.items():
        if not isinstance(k, str) or not k:
            raise ValueError("BAD_EXPLICIT")
        if v is None:
            out[k] = None
        elif isinstance(v, str) and _ID_RE.match(v):
            out[k] = v
        else:
            raise ValueError("BAD_EXPLICIT")
    return out


def _request_commit(p: Any, q: Mapping[str, Any]) -> dict[str, Any]:
    token = q.get("mutation_token")
    if not isinstance(token, str) or not token:
        raise ValueError("BAD_MUTATION_TOKEN")
    expected_hash = q.get("expected_catalog_hash")
    if not isinstance(expected_hash, str) or not _HEX64.match(expected_hash):
        raise ValueError("BAD_CATALOG_HASH")
    preview = _request_parse(p, q)
    project_id = p.id
    now = _now()

    # Hash ueber eingehende Zeilen (identisch zur Preview-Berechnung).
    preview_rows = preview["rows"]
    input_hash = _catalog_hash([
        {"external_key": r["external_key"], "revision": 1,
         "input_hash": r["input_hash"]}
        for r in preview_rows
    ])

    seen = set()
    for row in preview_rows:
        if row["external_key"] in seen:
            raise ValueError("DUPLICATE_REQUEST_ID")
        seen.add(row["external_key"])

    # Im Receipt kompakt (Listen), sonst sprengen 2000 Zeilen dessen Limit.
    changed: list[list[Any]] = []

    def _apply() -> Mapping[str, Any]:
        conn = p.db
        # CAS gegen den aktuell gespeicherten Katalog im Mutations-Closure:
        # so bleibt Receipt-Replay (inkl. ueber Reopen) gueltig, waehrend ein
        # tatsaechlich zwischenzeitlich geaenderter Katalog abgelehnt wird.
        if _preview_catalog_hash(_load_catalog(conn, project_id),
                                 input_hash) != expected_hash:
            raise ValueError("STALE_REQUEST_CATALOG")
        if preview.get("warnings") and q.get("confirmed_warnings") is not True:
            raise ValueError("IMPORT_WARNINGS_REQUIRE_CONFIRMATION")
        current = {row["external_key"]: row
                   for row in _load_catalog(conn, project_id)}
        for row in preview_rows:
            ext = row["external_key"]
            prev = current.get(ext)
            if prev is not None and prev["input_hash"] == row["input_hash"]:
                changed.append([ext, prev["revision"], prev["request_id"], False])
                continue
            revision = 1 if prev is None else prev["revision"] + 1
            new_id = _uid()
            base_name = row["base_name"]
            try:
                base_key = normalize_token(base_name)
            except ValueError as exc:
                raise ValueError("BAD_BASE_NAME") from exc
            raw_input = {
                "external_key": ext,
                "base_name": base_key,
                "label": row["label"],
                "expected_count": row["expected_count"],
                "scope": row["scope"],
                "source_names": row["source_names"],
            }
            conn.execute(
                "INSERT INTO request(id, project_id, external_key, label, base_name, "
                "expected_count, target_description, prompt_text, loop_requested, "
                "input_ref, revision, created_at, mapping_rule, input_json, "
                "input_hash, source_names_json, scope) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    new_id, project_id, ext, row["label"], base_name,
                    row["expected_count"], row["target_description"],
                    None, 1 if row["loop"] else 0, None, revision, now,
                    "unresolved", _dumps(raw_input),
                    row["input_hash"], _dumps(row["source_names"]),
                    row["scope"],
                ),
            )
            changed.append([ext, revision, new_id, True])
        return {"changed": changed,
                "mapping_applied": _sync_mapping(conn, project_id)}

    response = p.mutate("request.commit", token, _strip_mutation_token(q), _apply)
    return {
        "catalog_hash": _catalog_hash([
            {"external_key": r["external_key"], "revision": r["revision"],
             "input_hash": r["input_hash"]}
            for r in _load_catalog(p.db, project_id)
        ]),
        "changed": [
            c if isinstance(c, dict) else
            {"external_key": c[0], "revision": c[1], "request_id": c[2],
             "changed": c[3]}
            for c in response.get("changed", [])
        ],
        "mapping_applied": int(response.get("mapping_applied") or 0),
    }


def _strip_mutation_token(q: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in q.items() if k != "mutation_token"}


# ---------------------------------------------------------------------------
# Publik: request.assign / request.bulk_assign
# ---------------------------------------------------------------------------

def _request_assign(p: Any, q: Mapping[str, Any]) -> dict[str, Any]:
    """Eine Zuordnung (alias -> request) mit explizitem Katalog-/Mapping-Hash.

    ``preview_hash`` wird gegen das aktuelle Preview geprueft. Ein Konflikt
    fuehrt zu vollstaendigem Rollback.
    """
    token = q.get("mutation_token")
    if not isinstance(token, str) or not token:
        raise ValueError("BAD_MUTATION_TOKEN")
    alias_id = q.get("alias_id")
    if not _is_uuid(alias_id):
        raise ValueError("BAD_ALIAS_ID")
    request_external_key = q.get("request_external_key")
    if request_external_key is not None and not (
        isinstance(request_external_key, str) and _ID_RE.match(request_external_key)
    ):
        raise ValueError("BAD_REQUEST_KEY")
    preview_hash = q.get("preview_hash")
    if not isinstance(preview_hash, str) or not _HEX64.match(preview_hash):
        raise ValueError("BAD_PREVIEW_HASH")
    expected_state_version = q.get("expected_state_version")
    if not isinstance(expected_state_version, int) or isinstance(expected_state_version, bool) \
            or expected_state_version < 0:
        raise ValueError("BAD_EXPECTED_STATE_VERSION")

    move = q.get("move_existing", False)
    move_hash = q.get("move_preview_hash")
    if not isinstance(move, bool):
        raise ValueError("BAD_MOVE_EXISTING")
    if move and request_external_key is None:
        raise ValueError("MOVE_NEEDS_REQUEST")
    if move and not (isinstance(move_hash, str) and _HEX64.match(move_hash)):
        raise ValueError("BAD_MOVE_PREVIEW_HASH")

    current = _preview_payload(p)
    if current["preview_hash"] != preview_hash:
        raise ValueError("STALE_MAPPING_PREVIEW")
    row = next((r for r in current["rows"] if r["alias_id"] == alias_id), None)
    if row is None:
        raise ValueError("UNKNOWN_ASSIGNMENT")
    # Explizite Nutzerzuordnung darf automatische Vorschlaege aufloesen und
    # auch eine bestehende/mehrdeutige Zuordnung bewusst ersetzen. Die
    # Zulaessigkeit des Ziels prueft _apply_single_mapping innerhalb der
    # Mutation; der Preview-Hash sichert den Katalog-/Assignment-Snapshot.

    def _apply() -> Mapping[str, Any]:
        asg = p.db.execute(
            "SELECT id FROM assignment WHERE project_id=? AND source_alias_id=? "
            "ORDER BY order_index, id LIMIT 1",
            (p.id, alias_id),
        ).fetchone()
        if asg is None:
            raise ValueError("ASSIGNMENT_NOT_FOUND")
        # Vor der Aenderung planen: danach waere der alte Auftrag vergessen.
        plan = _move_plan(p.db, p.id, alias_id, request_external_key) if move else None
        if plan is not None and plan["move_preview_hash"] != move_hash:
            raise ValueError("STALE_MOVE_PREVIEW")
        _apply_single_mapping(p.db, asg["id"], alias_id, request_external_key,
                              expected_state_version)
        moved = _apply_move(p.db, plan) if plan is not None else 0
        return {"assignment_id": asg["id"], "moved": moved}

    response = p.mutate("request.assign", token, _strip_mutation_token(q), _apply)
    return {"assignment_id": response["assignment_id"],
            "preview_hash": preview_hash,
            "moved": int(response.get("moved") or 0)}


def _apply_single_mapping(conn: Any, assignment_id: str, alias_id: str,
                          external_key: Optional[str],
                          expected_state_version: int) -> None:
    """Schreibt die Zuordnung transaktional; prueft Zuordnung passt zur Quelle."""
    alias_row = conn.execute(
        "SELECT s.id, s.sha256 FROM source_alias sa JOIN source s ON s.id=sa.source_id "
        "WHERE sa.id=?",
        (alias_id,),
    ).fetchone()
    if alias_row is None:
        raise ValueError("ALIAS_NOT_FOUND")
    asg = conn.execute(
        "SELECT id, project_id, source_id, state_version, request_id, "
        "request_generation, source_alias_id FROM assignment WHERE id=?",
        (assignment_id,),
    ).fetchone()
    if asg is None:
        raise ValueError("ASSIGNMENT_NOT_FOUND")
    if asg["source_id"] != alias_row["id"]:
        raise ValueError("ALIAS_NOT_BOUND")
    if int(asg["state_version"]) != expected_state_version:
        raise ValueError("STALE_REVISION")

    old_key = _request_external_key(conn, asg["request_id"])
    if external_key is None:
        _set_assignment(conn, assignment_id, old_key, None, None, "manual")
        return
    req = conn.execute(
        "SELECT id, revision FROM request WHERE project_id=? AND external_key=? "
        "ORDER BY revision DESC LIMIT 1",
        (asg["project_id"], external_key),
    ).fetchone()
    if req is None:
        raise ValueError("REQUEST_NOT_FOUND")
    _set_assignment(conn, assignment_id, old_key, external_key, req["id"], "manual")


def _bulk_assign(p: Any, q: Mapping[str, Any]) -> dict[str, Any]:
    token = q.get("mutation_token")
    if not isinstance(token, str) or not token:
        raise ValueError("BAD_MUTATION_TOKEN")
    preview_hash = q.get("preview_hash")
    if not isinstance(preview_hash, str) or not _HEX64.match(preview_hash):
        raise ValueError("BAD_PREVIEW_HASH")
    items = q.get("items")
    if not isinstance(items, list) or not (1 <= len(items) <= 200):
        raise ValueError("BAD_BULK_ITEMS")
    allow_unassigned = q.get("allow_unassigned", False)
    if not isinstance(allow_unassigned, bool):
        raise ValueError("BAD_BULK_ITEMS")

    explicit: dict[str, Optional[str]] = {}
    expected_versions: dict[str, int] = {}
    for it in items:
        if not isinstance(it, dict):
            raise ValueError("BAD_BULK_ITEMS")
        if set(it) - {"alias_id", "request_external_key", "expected_state_version"}:
            raise ValueError("BAD_BULK_ITEMS")
        alias_id = it.get("alias_id")
        if not _is_uuid(alias_id):
            raise ValueError("BAD_ALIAS_ID")
        key = it.get("request_external_key")
        if key is not None and not (isinstance(key, str) and _ID_RE.match(key)):
            raise ValueError("BAD_REQUEST_KEY")
        ev = it.get("expected_state_version")
        if not isinstance(ev, int) or isinstance(ev, bool) or ev < 0:
            raise ValueError("BAD_EXPECTED_STATE_VERSION")
        if alias_id in explicit:
            raise ValueError("DUPLICATE_ALIAS_ID")
        explicit[alias_id] = key
        expected_versions[alias_id] = ev

    current = _preview_payload(p)
    if current["preview_hash"] != preview_hash:
        raise ValueError("STALE_MAPPING_PREVIEW")
    preview_index = {r["alias_id"]: r for r in current["rows"]}
    for alias_id, key in explicit.items():
        row = preview_index.get(alias_id)
        if row is None:
            raise ValueError("UNKNOWN_ASSIGNMENT")
        if key is None and not allow_unassigned:
            raise ValueError("MAPPING_UNRESOLVED")
        # Auch ein Bulk-Mapping ist eine explizite Nutzerzuordnung und darf
        # automatische Vorschlaege ersetzen. Das Ziel wird in der Mutation
        # gegen den Katalog geprueft.

    def _apply() -> Mapping[str, Any]:
        conn = p.db
        succeeded: list[dict[str, Any]] = []
        for alias_id, key in explicit.items():
            asg = conn.execute(
                "SELECT id FROM assignment WHERE project_id=? AND source_alias_id=? "
                "ORDER BY order_index, id LIMIT 1",
                (p.id, alias_id),
            ).fetchone()
            if asg is None:
                raise ValueError("ASSIGNMENT_NOT_FOUND")
            try:
                _apply_single_mapping(conn, asg["id"], alias_id, key,
                                      expected_versions[alias_id])
            except ValueError:
                raise
            succeeded.append({"assignment_id": asg["id"], "alias_id": alias_id,
                              "request_external_key": key})
        return {"applied": succeeded}

    response = p.mutate("request.bulk_assign", token,
                        _strip_mutation_token(q), _apply)
    return {"applied": response["applied"], "count": len(response["applied"]),
            "preview_hash": preview_hash}


def _preview_payload(p: Any) -> dict[str, Any]:
    """Interne Mapping-Preview auf echten DB-Daten."""
    sources = _sources_snapshot(p.db, p.id)
    catalog = _load_catalog(p.db, p.id)
    rows = _propose_mapping(sources, catalog, _manual_overrides(p.db, p.id))
    assignments = _assignments_snapshot(p.db, p.id)
    catalog_hash = _catalog_hash(catalog)
    assignment_hash = _assignment_hash(assignments)
    preview_hash = canonical_hash({
        "version": "request_preview_v1",
        "catalog_hash": catalog_hash,
        "assignment_hash": assignment_hash,
        "rows": [
            {"alias_id": r["alias_id"], "rule": r["rule"],
             "request_external_key": r["request_external_key"],
             "status": r["status"]}
            for r in rows
        ],
    })
    return {
        "catalog_hash": catalog_hash,
        "assignment_hash": assignment_hash,
        "preview_hash": preview_hash,
        "rows": rows,
    }


# ---------------------------------------------------------------------------
# Publik: request.list
# ---------------------------------------------------------------------------

def _request_list(p: Any, q: Mapping[str, Any]) -> dict[str, Any]:
    limit = q.get("limit", 100)
    offset = q.get("offset", 0)
    if not isinstance(limit, int) or isinstance(limit, bool) or not (1 <= limit <= 200):
        raise ValueError("BAD_LIMIT")
    if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
        raise ValueError("BAD_OFFSET")

    target = q.get("assign_preview")
    if target is not None and (not isinstance(target, Mapping)
                               or not _is_uuid(target.get("alias_id"))):
        raise ValueError("BAD_ALIAS_ID")

    # Spaeter importierte Quellen und Altbestand nachziehen; nur dann schreiben.
    if any(_sync_plan(p.db, p.id)):
        with p.transaction() as conn:
            _sync_mapping(conn, p.id)

    catalog = _load_catalog(p.db, p.id)
    preview_data = _preview_payload(p)
    assignments = _assignment_rows(p.db, p.id)
    clips = _clip_rows(p.db, p.id)
    state = {r["candidate_id"]: r for r in _active_candidate_rows(p.db, p.id)}

    def _count(rows: list[dict[str, Any]]) -> dict[str, int]:
        bucket = {"active": 0, "accepted": 0, "rejected": 0, "open": 0,
                  "deferred": 0, "export_ready": 0}
        for clip in rows:
            row = state.get(clip["candidate_id"])
            if row is None:
                continue
            bucket["active"] += 1
            bucket["open" if row["decision"] == "unreviewed" else row["decision"]] += 1
            bucket["export_ready"] += int(bool(row["export_ready"]))
        return bucket

    by_owner: dict[str, list[dict[str, Any]]] = {}
    by_alias: dict[str, dict[Optional[str], int]] = {}
    for clip in clips:
        if clip["owner"] is not None:
            by_owner.setdefault(clip["owner"], []).append(clip)
        per = by_alias.setdefault(clip["alias_id"], {})
        per[clip["owner"]] = per.get(clip["owner"], 0) + 1
    names = {m["alias_id"]: m["basename"] for m in preview_data["rows"]}
    source_names: dict[str, str] = {}
    source_keys: dict[str, list[str]] = {}
    for row in assignments:
        source_names.setdefault(row["source_id"], names.get(row["alias_id"], ""))
        if row["external_key"] is not None:
            ids = source_keys.setdefault(row["external_key"], [])
            if row["source_id"] not in ids:
                ids.append(row["source_id"])

    items: list[dict[str, Any]] = []
    for rev in catalog:
        own = by_owner.get(rev["external_key"], [])
        counts = _count(own)
        target_count = rev["expected_count"]
        per_source: list[dict[str, Any]] = []
        if rev["scope"] == "source":
            # Das Soll gilt je zugeordneter Quelle: Ueberschuss der einen
            # gleicht die Luecke der anderen nicht aus.
            assigned = source_keys.get(rev["external_key"], [])
            extra = [c["source_id"] for c in own if c["source_id"] not in assigned]
            for source_id in [*assigned, *dict.fromkeys(extra)]:
                part = _count([c for c in own if c["source_id"] == source_id])
                goal = target_count if source_id in assigned else None
                per_source.append({
                    "source_id": source_id,
                    "basename": source_names.get(source_id, ""),
                    "assigned": source_id in assigned,
                    "expected_count": goal,
                    "counts": part,
                    "missing": None if goal is None else max(0, goal - part["export_ready"]),
                    "surplus": None if goal is None else max(0, part["export_ready"] - goal),
                })
            total_target = None if target_count is None else target_count * max(1, len(assigned))
            missing = None if target_count is None else (
                sum(s["missing"] or 0 for s in per_source) if assigned else target_count)
            surplus = None if target_count is None else sum(s["surplus"] or 0 for s in per_source)
        else:
            total_target = target_count
            missing = None if target_count is None else max(0, target_count - counts["export_ready"])
            surplus = None if target_count is None else max(0, counts["export_ready"] - target_count)
        items.append({
            "request_id": rev["request_id"],
            "external_key": rev["external_key"],
            "revision": rev["revision"],
            "label": rev["label"],
            "base_name": rev["base_name"],
            "expected_count": target_count,
            "expected_total": total_target,
            "scope": rev["scope"],
            "counts": counts,
            "missing": missing,
            "surplus": surplus,
            "per_source": per_source,
        })
    items.sort(key=lambda r: r["external_key"])
    first: dict[str, dict[str, Any]] = {}
    for row in assignments:
        first.setdefault(row["alias_id"], row)
    mapping = []
    for preview_row in preview_data["rows"]:
        asg = first.get(preview_row["alias_id"])
        mapping.append({
            **preview_row,
            "assignment_id": asg["id"] if asg else None,
            "state_version": int(asg["state_version"]) if asg else None,
            # Gespeichert (zaehlt fuer Soll/Ist) oder nur vorgeschlagen?
            "applied": bool(asg and asg["external_key"] is not None),
            "clips": [{"request_external_key": k, "count": n}
                      for k, n in sorted(by_alias.get(preview_row["alias_id"], {}).items(),
                                         key=lambda kv: kv[0] or "")],
        })
    return {
        "items": items[offset:offset + limit],
        "total": len(items),
        "limit": limit,
        "offset": offset,
        "mapping": mapping,
        "catalog_hash": preview_data["catalog_hash"],
        "preview_hash": preview_data["preview_hash"],
        "assign_preview": None if target is None else _move_plan(
            p.db, p.id, target["alias_id"], target.get("request_external_key"))["public"],
    }


def _active_candidate_rows(conn: Any, project_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT c.id AS candidate_id, c.assignment_id, c.current_revision_id "
        "FROM candidate c JOIN assignment a ON a.id=c.assignment_id "
        "WHERE a.project_id=? AND c.lifecycle='active' "
        "AND c.current_revision_id IS NOT NULL "
        "ORDER BY c.created_at, c.id",
        (project_id,),
    ).fetchall()
    out: list[dict[str, Any]] = []
    for row in rows:
        cid = row["candidate_id"]
        rev = row["current_revision_id"]
        decision = conn.execute(
            "SELECT decision FROM review_decision WHERE candidate_id=? "
            "AND revision_id=? ORDER BY decision_no DESC LIMIT 1",
            (cid, rev),
        ).fetchone()
        dec = "unreviewed"
        if decision is not None:
            d = decision["decision"]
            if d in ("accepted", "rejected", "deferred"):
                dec = d
            elif d == "undone":
                dec = "unreviewed"
        # export_ready via vorhandene autoritative Render-Pruefung ableiten:
        # ein publiziertes Revisionsartefakt + keine hard QC.
        has_art = conn.execute(
            "SELECT 1 FROM artifact WHERE owner_type='revision' AND owner_id=? "
            "AND state='published' LIMIT 1",
            (rev,),
        ).fetchone() is not None
        has_hard = conn.execute(
            "SELECT 1 FROM qc_result WHERE revision_id=? AND severity='hard' LIMIT 1",
            (rev,),
        ).fetchone() is not None
        export_ready = bool(has_art and not has_hard and dec == "accepted")
        out.append({
            "candidate_id": cid,
            "assignment_id": row["assignment_id"],
            "revision_id": rev,
            "decision": dec,
            "export_ready": export_ready,
        })
    return out


# ---------------------------------------------------------------------------
# Publik: naming.preview / naming.apply
# ---------------------------------------------------------------------------

def _naming_base_stem(stem: str, variant_no: int) -> str:
    suffix = f"_v{variant_no:03d}"
    return stem[:-len(suffix)] if stem.endswith(suffix) else stem


def _naming_format(conn: Any, candidate_id: str, revision_id: Any) -> str:
    if revision_id:
        art = conn.execute(
            "SELECT relative_audio_path FROM artifact "
            "WHERE owner_type='revision' AND owner_id=? AND state='published' "
            "ORDER BY created_at DESC LIMIT 1",
            (revision_id,),
        ).fetchone()
        if art is not None:
            suffix = Path(art["relative_audio_path"]).suffix.lower()
            if suffix in (".wav", ".flac"):
                return suffix[1:]
        rev = conn.execute(
            "SELECT recipe_json FROM revision WHERE id=?", (revision_id,),
        ).fetchone()
        if rev is not None:
            try:
                recipe = json.loads(rev["recipe_json"])
            except (TypeError, ValueError):
                recipe = {}
            if isinstance(recipe, dict) and recipe.get("container") in ("wav", "flac"):
                return str(recipe["container"])
    return "wav"


def _has_table(conn: Any, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                        (name,)).fetchone() is not None


def _naming_locked(conn: Any, candidate_id: str) -> bool:
    """Gesperrt nur, solange ein offener Export den alten Namen fest eingeplant hat.

    Ein abgeschlossener Export sperrt nicht: der naechste Lauf erkennt die
    Umbenennung und liefert unter dem neuen Namen aus.
    """
    if not _has_table(conn, "delivery_run"):
        return False
    marks = ",".join("?" for _ in _IN_FLIGHT)
    return conn.execute(
        f"SELECT 1 FROM delivery_run WHERE state IN ({marks}) "
        "AND instr(payload_json, ?)>0 LIMIT 1",
        (*_IN_FLIGHT, candidate_id),
    ).fetchone() is not None


def _delivered_names(conn: Any) -> dict[str, set[str]]:
    """Clip -> Dateinamen, unter denen er zuletzt ausgeliefert wurde."""
    out: dict[str, set[str]] = {}
    if _has_table(conn, "delivery_baseline"):
        for r in conn.execute("SELECT candidate_id, logical_path FROM delivery_baseline"):
            out.setdefault(r["candidate_id"], set()).add(r["logical_path"])
    for r in conn.execute("SELECT candidate_id, relative_path FROM export_ledger "
                          "WHERE status='current'"):
        out.setdefault(r["candidate_id"], set()).add(r["relative_path"])
    return out


def _exported_as(delivered: Mapping[str, set[str]], candidate_id: str,
                 new_name: str) -> list[str]:
    """Bereits ausgelieferte Namen, die vom neuen Namen abweichen."""
    return sorted(n for n in delivered.get(candidate_id, ())
                  if n.casefold() != new_name.casefold())[:20]


def _name_key(name: str) -> str:
    return name.rsplit(".", 1)[0].casefold()


def _name_conflicts(conn: Any, wanted: Mapping[str, str],
                    delivered: Mapping[str, set[str]]) -> set[str]:
    """Clips aus ``wanted`` (Clip -> Schluessel), deren neuer Name belegt ist.

    Belegt heisst: von einem anderen Clip reserviert, der ihn in diesem
    Schritt nicht freigibt, doppelt gewuenscht oder von einem anderen Clip
    bereits ausgeliefert.
    """
    taken: dict[str, set[str]] = {}
    for cid, names in delivered.items():
        for name in names:
            taken.setdefault(_name_key(name), set()).add(cid)
    for cid, key in wanted.items():
        taken.setdefault(key, set()).add(cid)
    for r in conn.execute("SELECT candidate_id, canonical_name_key FROM name_reservation"):
        if r["candidate_id"] not in wanted:
            taken.setdefault(r["canonical_name_key"], set()).add(r["candidate_id"])
    return {cid for cid, key in wanted.items() if taken[key] - {cid}}


def _base_stem(value: Any, variant_no: int) -> str:
    """Vom Nutzer getippter neuer Name eines Clips, ohne Variantensuffix."""
    try:
        token = normalize_token(value)
    except ValueError as exc:
        raise ValueError("BAD_BASE_STEM") from exc
    return _naming_base_stem(token, variant_no)


def _naming_preview(p: Any, q: Mapping[str, Any]) -> dict[str, Any]:
    prefix = q.get("prefix")
    if prefix is None:
        prefix = ""
    if not isinstance(prefix, str) or len(prefix) > 120:
        raise ValueError("BAD_PREFIX")
    try:
        norm_prefix = normalize_token(prefix) if prefix else ""
    except ValueError as exc:
        raise ValueError("BAD_PREFIX") from exc
    renames: dict[str, str] = {}
    raw_renames = q.get("renames")
    if raw_renames is not None:
        if not isinstance(raw_renames, list) or not 1 <= len(raw_renames) <= 200:
            raise ValueError("BAD_RENAMES")
        for entry in raw_renames:
            if not isinstance(entry, Mapping) or set(entry) != {"candidate_id", "base_stem"} \
                    or not isinstance(entry["base_stem"], str) \
                    or entry["candidate_id"] in renames:
                raise ValueError("BAD_RENAMES")
            if not _is_uuid(entry["candidate_id"]):
                raise ValueError("BAD_CANDIDATE_ID")
            renames[entry["candidate_id"]] = entry["base_stem"]
    candidate_ids = q.get("candidate_ids")
    if candidate_ids is None and renames:
        candidate_ids = list(renames)
    if candidate_ids is not None:
        if not isinstance(candidate_ids, list) or len(candidate_ids) > 200:
            raise ValueError("BAD_CANDIDATE_IDS")
        for cid in candidate_ids:
            if not _is_uuid(cid):
                raise ValueError("BAD_CANDIDATE_ID")
        candidate_ids = list(dict.fromkeys(candidate_ids))
        if set(renames) - set(candidate_ids):
            raise ValueError("BAD_RENAMES")
    else:
        rows = p.db.execute(
            "SELECT id FROM candidate WHERE lifecycle='active' ORDER BY created_at, id"
        ).fetchall()
        candidate_ids = [r["id"] for r in rows]
    limit = q.get("limit", 200)
    offset = q.get("offset", 0)
    if not isinstance(limit, int) or isinstance(limit, bool) or not (1 <= limit <= 200):
        raise ValueError("BAD_LIMIT")
    if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
        raise ValueError("BAD_OFFSET")
    total = len(candidate_ids)
    page_ids = candidate_ids[offset:offset + limit]

    items: list[dict[str, Any]] = []
    for cid in page_ids:
        row = p.db.execute(
            "SELECT c.id, c.assignment_id, c.name_namespace, c.variant_no, "
            "       c.current_revision_id, c.state_version, "
            "       n.canonical_name_key FROM candidate c "
            "JOIN name_reservation n ON n.candidate_id=c.id WHERE c.id=?",
            (cid,),
        ).fetchone()
        if row is None:
            raise ValueError("CANDIDATE_NOT_FOUND")
        stem = row["canonical_name_key"]
        variant_no = int(row["variant_no"])
        base_stem = _naming_base_stem(stem, variant_no)
        extension = _naming_format(p.db, cid, row["current_revision_id"])
        if cid in renames:
            wanted = _base_stem(renames[cid], variant_no)
        else:
            wanted = base_stem
        try:
            current = preview_name("", base_stem, variant_no, extension)
            filename = preview_name(norm_prefix, wanted, variant_no, extension)
        except ValueError as exc:
            raise ValueError("BAD_NAME") from exc
        items.append({
            "candidate_id": cid,
            "current_state_version": int(row["state_version"]),
            "namespace": row["name_namespace"],
            "variant_no": variant_no,
            "current_stem": stem,
            "current_name": current,
            "proposed_name": filename,
            "changed": filename != current,
            "locked": filename != current and _naming_locked(p.db, cid),
        })
    if items:
        delivered = _delivered_names(p.db)
        conflicts = _name_conflicts(
            p.db, {it["candidate_id"]: _name_key(it["proposed_name"]) for it in items},
            delivered)
        for it in items:
            it["exported_as"] = _exported_as(delivered, it["candidate_id"], it["proposed_name"])
            it["conflict"] = it["changed"] and it["candidate_id"] in conflicts
            it["note"] = _naming_note(it)
    return {"prefix": norm_prefix, "preview_hash": _naming_hash([
                (it["candidate_id"], it["current_state_version"], it["proposed_name"],
                 it["exported_as"]) for it in items]),
            "items": items, "total": total, "limit": limit, "offset": offset}


def _naming_note(item: Mapping[str, Any]) -> Optional[str]:
    if item["locked"]:
        return MESSAGES["NAMED_ARTIFACT_LOCKED"]
    if item["conflict"]:
        return MESSAGES["NAME_CONFLICT"]
    if item["exported_as"]:
        names = ", ".join(item["exported_as"][:3])
        return tr(f"Bereits exportiert als {names}. "
                  "Die ausgelieferte Datei ändert sich erst beim nächsten Export.",
                  f"Already exported as {names}. "
                  "The delivered file will not change until the next export.")
    return None


def _naming_hash(rows: list[tuple[str, int, str, list[str]]]) -> str:
    return canonical_hash({
        "version": "naming_preview_v3",
        "rows": [{"candidate_id": cid, "state_version": version, "name": name,
                  "exported_as": exported}
                 for cid, version, name, exported in sorted(rows)],
    })


def _naming_apply(p: Any, q: Mapping[str, Any]) -> dict[str, Any]:
    token = q.get("mutation_token")
    if not isinstance(token, str) or not token:
        raise ValueError("BAD_MUTATION_TOKEN")
    preview_hash = q.get("preview_hash")
    if not isinstance(preview_hash, str) or not _HEX64.match(preview_hash):
        raise ValueError("BAD_PREVIEW_HASH")
    expected = q.get("items")
    if not isinstance(expected, list) or not expected:
        raise ValueError("BAD_ITEMS")
    if len(expected) > 200:
        raise ValueError("BAD_ITEMS")
    parsed: list[tuple[str, int, str]] = []
    seen = set()
    for it in expected:
        if not isinstance(it, dict) or set(it) != {
            "candidate_id", "expected_state_version", "proposed_name"
        }:
            raise ValueError("BAD_ITEMS")
        cid = it["candidate_id"]
        sv = it["expected_state_version"]
        name = it["proposed_name"]
        if not _is_uuid(cid) or cid in seen:
            raise ValueError("BAD_ITEMS")
        if not isinstance(sv, int) or isinstance(sv, bool) or sv < 0:
            raise ValueError("BAD_ITEMS")
        if not isinstance(name, str) or not name or len(name) > 200:
            raise ValueError("BAD_ITEMS")
        seen.add(cid)
        parsed.append((cid, sv, name))

    def _apply() -> Mapping[str, Any]:
        conn = p.db
        # CAS gegen state_version und Preview-Hash. Der Name muss kanonisch
        # sein und Variantennummer sowie Format des Clips tragen.
        delivered = _delivered_names(conn)
        computed: list[tuple[str, int, str, list[str]]] = []
        committed: list[dict[str, Any]] = []
        wanted: dict[str, str] = {}
        for cid, sv, name in parsed:
            row = conn.execute(
                "SELECT c.state_version, c.current_revision_id, c.lifecycle, "
                "       n.canonical_name_key AS stem, n.namespace, c.variant_no "
                "FROM candidate c JOIN name_reservation n ON n.candidate_id=c.id "
                "WHERE c.id=?",
                (cid,),
            ).fetchone()
            if row is None:
                raise ValueError("CANDIDATE_NOT_FOUND")
            if row["lifecycle"] != "active":
                raise ValueError("CANDIDATE_RETIRED")
            if int(row["state_version"]) != sv:
                raise ValueError("STALE_NAME")
            variant_no = int(row["variant_no"])
            extension = _naming_format(conn, cid, row["current_revision_id"])
            suffix = f"_v{variant_no:03d}.{extension}"
            if not name.endswith(suffix):
                raise ValueError("PROPOSED_NAME_MISMATCH")
            stem = name[: -len(suffix)]
            try:
                canonical = preview_name("", stem, variant_no, extension) if stem else None
            except ValueError as exc:
                raise ValueError("BAD_NAME") from exc
            if canonical != name:
                raise ValueError("PROPOSED_NAME_MISMATCH")
            key = _name_key(name)
            changed = key != row["stem"]
            if changed and _naming_locked(conn, cid):
                raise ValueError("NAMED_ARTIFACT_LOCKED")
            wanted[cid] = key
            computed.append((cid, sv, name, _exported_as(delivered, cid, name)))
            committed.append({"candidate_id": cid, "name": name, "changed": changed})
        if _naming_hash(computed) != preview_hash:
            # Klare Konflikterkennung; kein Teil-Commit.
            raise ValueError("STALE_NAME_PREVIEW")
        conflicts = _name_conflicts(conn, wanted, delivered)
        if any(c["changed"] and c["candidate_id"] in conflicts for c in committed):
            raise ValueError("NAME_CONFLICT")
        renamed = [c["candidate_id"] for c in committed if c["changed"]]
        # Zweistufig, damit Clips Namen untereinander tauschen koennen.
        for cid in renamed:
            conn.execute("UPDATE name_reservation SET canonical_name_key=? "
                         "WHERE candidate_id=?", ("~" + cid, cid))
        for cid in renamed:
            conn.execute("UPDATE name_reservation SET canonical_name_key=? "
                         "WHERE candidate_id=?", (wanted[cid], cid))
            conn.execute("UPDATE candidate SET state_version=state_version+1 WHERE id=?",
                         (cid,))
        return {"committed": committed}

    response = p.mutate("naming.apply", token, _strip_mutation_token(q), _apply)
    return {"committed": response["committed"], "count": len(response["committed"])}


# ---------------------------------------------------------------------------
# Umzug vorhandener Clips in einen anderen Auftrag
# ---------------------------------------------------------------------------

def _move_plan(conn: Any, project_id: str, alias_id: str,
               key: Optional[str]) -> dict[str, Any]:
    """Was mit den Clips einer Quelle geschieht, wenn sie ``key`` bekommt.

    ``public`` ist die Vorschau fuer die Oberflaeche. Ein umziehender Clip
    behaelt seine Variantennummer, wenn sie im Zielauftrag frei ist, sonst
    bekommt er die naechste freie.
    """
    known = conn.execute(
        "SELECT 1 FROM source_alias sa JOIN source s ON s.id=sa.source_id "
        "WHERE sa.id=? AND s.project_id=?", (alias_id, project_id)).fetchone()
    if known is None:
        raise ValueError("UNKNOWN_ASSIGNMENT")
    request = None
    if key is not None:
        request = next((r for r in _load_catalog(conn, project_id)
                        if r["external_key"] == key), None)
        if request is None:
            raise ValueError("REQUEST_NOT_FOUND")
    namespace = f"req:{project_id}:{key}"
    clips = [c for c in _clip_rows(conn, project_id)
             if c["alias_id"] == alias_id and c["stem"] is not None]
    moving = [c for c in clips if key is not None and c["name_namespace"] != namespace]
    if len(clips) > _MAX_MOVE:
        raise ValueError("MOVE_TOO_LARGE")
    ids = {c["candidate_id"] for c in moving}
    delivered = _delivered_names(conn)
    variants = {int(r["variant_no"]) for r in conn.execute(
        "SELECT variant_no FROM candidate WHERE name_namespace=?", (namespace,))}
    names = {r["canonical_name_key"] for r in conn.execute(
        "SELECT candidate_id, canonical_name_key FROM name_reservation")
        if r["candidate_id"] not in ids}
    owners: dict[str, set[str]] = {}
    for cid, paths in delivered.items():
        for path in paths:
            owners.setdefault(_name_key(path), set()).add(cid)

    steps: list[dict[str, Any]] = []
    public: list[dict[str, Any]] = []
    for clip in clips:
        cid = clip["candidate_id"]
        variant = int(clip["variant_no"])
        extension = _naming_format(conn, cid, clip["current_revision_id"])
        current = preview_name("", _naming_base_stem(clip["stem"], variant), variant, extension)
        proposed = current
        if cid in ids:
            while True:
                proposed = preview_name("", request["base_name"], variant, extension)
                name_key = _name_key(proposed)
                if variant not in variants and name_key not in names \
                        and not owners.get(name_key, set()) - {cid}:
                    break
                variant += 1
            variants.add(variant)
            names.add(name_key)
            steps.append({"candidate_id": cid, "variant_no": variant, "name_key": name_key})
        public.append({
            "candidate_id": cid,
            "request_external_key": clip["owner"],
            "current_name": current,
            "name_if_moved": proposed,
            "exported_as": _exported_as(delivered, cid, proposed),
            "locked": cid in ids and _naming_locked(conn, cid),
        })
    digest = canonical_hash({
        "version": "clip_move_v1", "alias_id": alias_id, "request": key,
        "rows": [{**row, "state_version": int(clip["state_version"])}
                 for row, clip in zip(public, clips)],
    })
    return {"namespace": namespace, "steps": steps, "move_preview_hash": digest,
            "locked": any(row["locked"] for row in public),
            "public": {"alias_id": alias_id, "request_external_key": key,
                       "clips": public, "movable": len(steps),
                       "move_preview_hash": digest}}


def _apply_move(conn: Any, plan: Mapping[str, Any]) -> int:
    if plan["locked"]:
        raise ValueError("NAMED_ARTIFACT_LOCKED")
    for step in plan["steps"]:
        cid = step["candidate_id"]
        conn.execute("UPDATE name_reservation SET canonical_name_key=?, namespace=? "
                     "WHERE candidate_id=?", ("~" + cid, "~" + cid, cid))
    for step in plan["steps"]:
        cid = step["candidate_id"]
        conn.execute(
            "UPDATE candidate SET name_namespace=?, variant_no=?, request_key=NULL, "
            "state_version=state_version+1 WHERE id=?",
            (plan["namespace"], step["variant_no"], cid))
        conn.execute(
            "UPDATE name_reservation SET namespace=?, variant_no=?, canonical_name_key=? "
            "WHERE candidate_id=?",
            (plan["namespace"], step["variant_no"], step["name_key"], cid))
    return len(plan["steps"])


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

@localized(MESSAGES)
def handle(p: Any, tools: Mapping[str, str], method: str,
           q: Mapping[str, Any]) -> dict[str, Any]:
    if method not in METHODS:
        raise ValueError("UNKNOWN_METHOD")
    if not isinstance(q, Mapping):
        raise ValueError("BAD_PARAMS")
    handler = {
        "request.parse": _request_parse,
        "request.commit": _request_commit,
        "request.assign": _request_assign,
        "request.bulk_assign": _bulk_assign,
        "request.list": _request_list,
        "naming.preview": _naming_preview,
        "naming.apply": _naming_apply,
    }.get(method)
    if handler is None:
        raise ValueError("UNKNOWN_METHOD")
    _ensure_columns(p.db)
    return handler(p, q)


__all__ = ["METHODS", "handle"]
