"""Request-, Mapping- und Namensdienst (P2b/P2c).

Dieses Modul arbeitet ausschliesslich auf der echten Controller-DB
(``sqlite3``-Schema aus ``migrations/001.sql``). Es gibt keine parallelen
Referenztabellen: Requests sind ``request``-Revisionen, Familienidentitaet
ist ``project_id + external_key``, Zuordnungen sind ``assignment``.

Zusaetzliche Spalten aus ``migrations/requests.sql``:

* ``request.mapping_rule``   ("manual","source_name","stem","unresolved")
* ``assignment.request_generation``  Markiert, ob eine Zuordnung auf die
  aktuelle Request-Revision zeigt; Altzuweisungen bleiben an ihre Revision
  gebunden (``assignment.request_id`` bleibt unveraendert).

JSON/JSON-AST/TXT werden zentral ueber ``lib.request_plan`` validiert. Das
AST-Ergebnis (``{"kind":"json","raw":...}`` oder ``{"kind":"requests",
"document":...,"warnings":[...]}``) wird hier nur in ``strict_json``
umgewandelt; kein HTML, keine Links, keine Prosa-Extraktion.

Regeln:

* ``request.parse`` ist read-only und liefert einen normalisierten Katalog
  plus Hash (``catalog_hash``) und pro Zeile den Parser-Hinweis.
* ``request.commit`` schreibt den Katalog mit erwartetem Hash (CAS) und
  erzeugt pro geaenderte Zeile eine unveraenderliche ``request``-Revision
  mit fortlaufender ``revision``-Nummer. Idempotent bei gleichem Inhalt.
* ``request.assign`` / ``request.bulk_assign`` verwenden die Mapping-
  Prioritaet Nutzer > eindeutiger Quellname > exakter Stamm > ungeloest und
  schreiben ``assignment`` transaktional. Bulk-Commit nur bei identischem
  Preview-Hash (Katalog + Assignment-Snapshot).
* ``request.list`` liefert Request-Revision, Sollzahl, Soll/Ist-Zaehler
  sowie sichtbare Mapping-Zeilen.
* ``naming.preview`` / ``naming.apply``: Prefix sicher normalisieren,
  stabile Stamm-Schluessel, CAS auf ``candidate.state_version``. Bereits
  exportierte/gerenderte ``artifact.relative_*``-Pfade werden nicht
  umbenannt; ``naming.apply`` verweigert Kandidaten mit existierenden
  Exporten mit Code ``NAMED_ARTIFACT_LOCKED``.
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
from .lib.contracts import (
    canonical_hash,
    normalize_token,
    preview_name,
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


def _basename(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("UNSAFE_NAME")
    if value != value.strip() or value.endswith("."):
        raise ValueError("UNSAFE_NAME")
    if unicodedata.normalize("NFKC", value).endswith((" ", ".")):
        raise ValueError("UNSAFE_NAME")
    if any(unicodedata.category(c).startswith("C") for c in value):
        raise ValueError("UNSAFE_NAME")
    try:
        normalize_token(value)
    except ValueError as exc:
        raise ValueError("UNSAFE_NAME") from exc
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

def _coerce_document(q: Mapping[str, Any]) -> dict[str, Any]:
    """Liest ``q["input"]`` (roh/AST-Objekt) oder ``q["json"]`` (String).

    Ergebnis ist ein validiertes ``{"requests": [...], "warnings": [...]}``.
    """
    raw_input = q.get("input")
    raw_json = q.get("json")
    if raw_input is None and raw_json is None:
        raise ValueError("BAD_INPUT")
    if raw_input is not None and raw_json is not None:
        raise ValueError("BAD_INPUT")
    input_obj: Any = raw_input if raw_input is not None else raw_json

    if isinstance(input_obj, str):
        # Reiner JSON-String (Datei/Textfeld aus TXT-Editor).
        try:
            document = strict_json(input_obj.encode("utf-8"), _REQ_INPUT_LIMIT) \
                if isinstance(input_obj, str) else None
        except ValueError:
            # Auch TXT-Modus: zeilenweise Labelerkennung (ein Request).
            return _parse_txt(input_obj)
        return _parse_strict_document(document)

    if not isinstance(input_obj, dict):
        raise ValueError("BAD_INPUT")
    kind = input_obj.get("kind")
    if kind == "json":
        raw = input_obj.get("raw")
        if not isinstance(raw, str):
            raise ValueError("BAD_INPUT")
        try:
            document = strict_json(raw.encode("utf-8"), _REQ_INPUT_LIMIT)
        except ValueError:
            # Der AST-Adapter reicht Fenced JSON ungepruefte weiter; ein
            # ``{"requests":[...]}``-String ist hier die Notlösung; sonst
            # Ablehnung.
            raise ValueError("JSON_BLOCK_INVALID")
        return _parse_strict_document(document)
    if kind == "requests":
        document = input_obj.get("document")
        extra = input_obj.get("warnings") or []
        if not isinstance(document, dict):
            raise ValueError("BAD_INPUT")
        if not isinstance(extra, list) or any(not isinstance(w, str) for w in extra):
            raise ValueError("BAD_INPUT")
        parsed = _parse_strict_document(document)
        parsed["warnings"] = sorted({*parsed["warnings"], *extra})
        return parsed
    if kind == "txt":
        raw = input_obj.get("raw")
        if not isinstance(raw, str):
            raise ValueError("BAD_INPUT")
        return _parse_txt(raw)
    raise ValueError("BAD_INPUT")


def _parse_strict_document(document: Any) -> dict[str, Any]:
    if not isinstance(document, dict) or set(document) != {"schema_version", "requests"}:
        raise ValueError("BAD_REQUEST_DOCUMENT")
    if type(document["schema_version"]) is not int or document["schema_version"] != 1:
        raise ValueError("BAD_REQUEST_DOCUMENT")
    rows = document["requests"]
    if not isinstance(rows, list) or not (1 <= len(rows) <= _REQ_MAX_ROWS):
        raise ValueError("REQUEST_LIMIT")
    # Nutze die zentrale Validierung aus request_plan.parse (strict_json
    # erneut anwenden, damit die Basenamenregeln greifen).
    canonical = {"schema_version": 1, "requests": rows}
    try:
        raw_bytes = json.dumps(canonical, ensure_ascii=False,
                               allow_nan=False).encode("utf-8")
        parsed = _plan.parse(raw_bytes)
    except ValueError as exc:
        raise ValueError(str(exc) or "BAD_REQUEST") from exc
    return {
        "requests": parsed["requests"],
        "warnings": [w["code"] if isinstance(w, dict) else str(w)
                     for w in parsed.get("warnings", [])],
        "source": "json",
    }


def _parse_txt(raw: str) -> dict[str, Any]:
    """Lineare Labelerkennung; keine Prosa-Heuristik.

    Akzeptierte Labels (casefold): ``dateiname``, ``filename``,
    ``wunsch-dateiname``, ``output filename``, ``asset name``, ``label``,
    ``name``, ``id``, ``soll``, ``expected_count``, ``scope``, ``loop``,
    ``prompt``, ``target_description``, ``beschreibung``, ``source_names``,
    ``quellen``.
    """
    if not isinstance(raw, str):
        raise ValueError("BAD_INPUT")
    if len(raw.encode("utf-8")) > _REQ_INPUT_LIMIT:
        raise ValueError("TEXT_TOO_LARGE")
    lines = raw.splitlines()
    if len(lines) > 10000:
        raise ValueError("TEXT_TOO_MANY_LINES")
    labels = {
        "id": "id",
        "dateiname": "filename",
        "filename": "filename",
        "wunsch-dateiname": "filename",
        "output filename": "filename",
        "asset name": "filename",
        "label": "label",
        "name": "label",
        "soll": "expected_count",
        "sollzahl": "expected_count",
        "expected_count": "expected_count",
        "scope": "scope",
        "loop": "loop",
        "prompt": "prompt",
        "target_description": "target_description",
        "beschreibung": "target_description",
        "source_names": "source_names",
        "quellen": "source_names",
    }
    rows: list[dict[str, Any]] = []
    warnings: list[str] = []
    seen = set()
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        m = re.match(r"^\**\s*([A-Za-z][A-Za-z _-]{0,32}?)\s*\**\s*:\s*\**(.*)$",
                     stripped)
        if not m:
            warnings.append("UNSUPPORTED_LINE")
            continue
        label_raw = m.group(1).strip().casefold()
        key = labels.get(label_raw)
        if key is None:
            warnings.append("UNKNOWN_LABEL")
            continue
        value = m.group(2).strip()
        if value.startswith("`") and value.endswith("`") and len(value) >= 2:
            value = value[1:-1].strip()
        if value.startswith("**") and value.endswith("**") and len(value) >= 4:
            value = value[2:-2].strip()
        if not value:
            continue
        if not rows and key not in ("id", "expected_count"):
            # Labels wie Loop/Scope/Filename beziehen sich auf die zuletzt
            # gelesene Request-Zeile. Ohne ID darf das kein IndexError werden.
            raise ValueError("BAD_REQUEST")
        if key == "id":
            if not _ID_RE.match(value):
                raise ValueError("BAD_ID")
            if value in seen:
                raise ValueError("DUPLICATE_REQUEST_ID")
            seen.add(value)
            rows.append({"id": value})
            continue
        if key == "expected_count":
            if value.lower() in ("null", "unbekannt", ""):
                current = rows[-1] if rows else None
                if current is not None:
                    current[key] = None
                continue
            if not value.isdigit():
                raise ValueError("BAD_EXPECTED_COUNT")
            ivalue = int(value)
            if ivalue < 1 or ivalue > 100000:
                raise ValueError("BAD_EXPECTED_COUNT")
            if not rows:
                raise ValueError("BAD_REQUEST")
            rows[-1][key] = ivalue
            continue
        if key == "loop":
            low = value.casefold()
            if low in ("true", "ja", "1"):
                rows[-1]["loop"] = True
            elif low in ("false", "nein", "0"):
                rows[-1]["loop"] = False
            else:
                raise ValueError("BAD_LOOP")
            continue
        if key == "source_names":
            rows[-1][key] = [x.strip() for x in value.split(";") if x.strip()]
            continue
        if key == "scope":
            if value not in _SCOPES:
                raise ValueError("BAD_SCOPE_OR_LOOP")
            rows[-1][key] = value
            continue
        # Alle uebrigen bekannten Labels sind reine Text-/Namensfelder.
        if key == "filename":
            _basename(value)
        rows[-1][key] = value
        continue
    if not rows:
        raise ValueError("NO_SUPPORTED_REQUESTS")
    return _parse_strict_document({"schema_version": 1, "requests": rows}) | {
        "source": "txt",
        "warnings": sorted({*warnings, "TXT_LINEAR"}),
    }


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


def _manual_overrides(conn: Any, project_id: str) -> dict[str, Optional[str]]:
    """Liest die dauerhaft gesetzten manuellen Zuordnungen.

    Prioritaet laut Masterplan: explizite Nutzerzuordnung vor automatischer
    Source-/Stamm-Heuristik. Eine Zuordnung ist manuell, sobald sie auf eine
    Request-Revision zeigt oder ein frueherer manueller Zustand (Version > 0
    bzw. Request-Generation) auch nach dem bewussten Aufheben fortbesteht.
    Frisch importierte Assignments (Version 0, keine Generation) bleiben
    automatisch.
    """
    rows = conn.execute(
        "SELECT a.source_alias_id AS alias_id, a.request_id, "
        "       a.request_generation, a.state_version, r.external_key "
        "FROM assignment a LEFT JOIN request r ON r.id=a.request_id "
        "WHERE a.project_id=? ORDER BY a.order_index, a.id",
        (project_id,),
    ).fetchall()
    overrides: dict[str, Optional[str]] = {}
    for row in rows:
        alias_id = row["alias_id"]
        if not isinstance(alias_id, str) or not alias_id:
            continue
        if row["request_id"] is not None:
            key = row["external_key"]
            if isinstance(key, str) and key:
                overrides.setdefault(alias_id, key)
            continue
        if int(row["state_version"] or 0) > 0 or int(row["request_generation"] or 0) > 0:
            overrides.setdefault(alias_id, None)
    return overrides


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
                            "prompt_hint" if r.get("base") else "label",
            "input_hash": canonical_hash(r),
        }
        for r in doc["requests"]
    ]
    return {
        "source": doc["source"],
        "catalog_hash": _preview_catalog_hash(stored, input_hash),
        "rows": rows,
        "warnings": doc["warnings"],
    }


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
    warnings_ack = q.get("confirmed_warnings")
    doc = _coerce_document(q)
    if doc["warnings"] and warnings_ack is not True:
        raise ValueError("IMPORT_WARNINGS_REQUIRE_CONFIRMATION")

    project_id = p.id
    now = _now()

    # Hash ueber eingehende Zeilen (identisch zur Preview-Berechnung).
    preview_rows = _request_parse(p, q)["rows"]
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

    changed: list[dict[str, Any]] = []

    def _apply() -> Mapping[str, Any]:
        conn = p.db
        # CAS gegen den aktuell gespeicherten Katalog im Mutations-Closure:
        # so bleibt Receipt-Replay (inkl. ueber Reopen) gueltig, waehrend ein
        # tatsaechlich zwischenzeitlich geaenderter Katalog abgelehnt wird.
        if _preview_catalog_hash(_load_catalog(conn, project_id),
                                 input_hash) != expected_hash:
            raise ValueError("STALE_REQUEST_CATALOG")
        current = {row["external_key"]: row
                   for row in _load_catalog(conn, project_id)}
        created_ids: list[str] = []
        for row in preview_rows:
            ext = row["external_key"]
            prev = current.get(ext)
            if prev is not None and prev["input_hash"] == row["input_hash"]:
                changed.append({"external_key": ext, "revision": prev["revision"],
                                "request_id": prev["request_id"], "changed": False})
                created_ids.append(prev["request_id"])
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
                    "unresolved", _dumps(preview_rows),
                    row["input_hash"], _dumps(row["source_names"]),
                    row["scope"],
                ),
            )
            created_ids.append(new_id)
            changed.append({"external_key": ext, "revision": revision,
                            "request_id": new_id, "changed": True})
        return {"changed": changed, "request_ids": created_ids}

    response = p.mutate("request.commit", token, _strip_mutation_token(q), _apply)
    return {
        "catalog_hash": _catalog_hash([
            {"external_key": r["external_key"], "revision": r["revision"],
             "input_hash": r["input_hash"]}
            for r in _load_catalog(p.db, project_id)
        ]),
        "changed": response.get("changed", []),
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
        _apply_single_mapping(p.db, asg["id"], alias_id, request_external_key,
                              expected_state_version)
        return {"assignment_id": asg["id"]}

    response = p.mutate("request.assign", token, _strip_mutation_token(q), _apply)
    return {"assignment_id": response["assignment_id"],
            "preview_hash": preview_hash}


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

    if external_key is None:
        conn.execute(
            "UPDATE assignment SET request_id=NULL, source_alias_id=?, "
            "state_version=state_version+1 WHERE id=?",
            (alias_id, assignment_id),
        )
        return
    req = conn.execute(
        "SELECT id, revision FROM request WHERE project_id=? AND external_key=? "
        "ORDER BY revision DESC LIMIT 1",
        (p_project_id(conn, assignment_id), external_key),
    ).fetchone()
    if req is None:
        raise ValueError("REQUEST_NOT_FOUND")
    conn.execute(
        "UPDATE assignment SET request_id=?, source_alias_id=?, "
        "state_version=state_version+1, request_generation=1 WHERE id=?",
        (req["id"], alias_id, assignment_id),
    )
    # Mapping-Regel der aktuellen Revision nachziehen.
    conn.execute(
        "UPDATE request SET mapping_rule='manual' WHERE id=?",
        (req["id"],),
    )


def p_project_id(conn: Any, assignment_id: str) -> str:
    row = conn.execute(
        "SELECT project_id FROM assignment WHERE id=?", (assignment_id,)
    ).fetchone()
    if row is None:
        raise ValueError("ASSIGNMENT_NOT_FOUND")
    return row["project_id"]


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

    catalog = _load_catalog(p.db, p.id)
    sources = _sources_snapshot(p.db, p.id)
    preview_data = _preview_payload(p)
    preview_rows = preview_data["rows"]

    # Soll/Ist je Request-Revision zaehlen (nur aktive Candidates).
    active = _active_candidate_rows(p.db, p.id)
    assignments = _assignments_snapshot(p.db, p.id)
    assignment_index = {a["assignment_id"]: a for a in assignments}
    request_revision_index = {
        r["request_id"]: r for r in catalog
    }
    counters: dict[str, dict[str, int]] = {}
    for row in active:
        asg = assignment_index.get(row["assignment_id"])
        if asg is None:
            continue
        rid = asg["request_id"]
        if rid is None:
            continue
        rev = request_revision_index.get(rid)
        if rev is None:
            continue
        bucket = counters.setdefault(rid, {
            "active": 0, "accepted": 0, "rejected": 0, "open": 0,
            "deferred": 0, "export_ready": 0,
        })
        bucket["active"] += 1
        if row["decision"] == "accepted":
            bucket["accepted"] += 1
        elif row["decision"] == "rejected":
            bucket["rejected"] += 1
        elif row["decision"] == "deferred":
            bucket["deferred"] += 1
        else:
            bucket["open"] += 1
        bucket["export_ready"] += int(bool(row["export_ready"]))

    items: list[dict[str, Any]] = []
    for rev in catalog:
        key = rev["external_key"]
        b = counters.get(rev["request_id"], {
            "active": 0, "accepted": 0, "rejected": 0, "open": 0,
            "deferred": 0, "export_ready": 0,
        })
        target = rev["expected_count"]
        ready = b["export_ready"]
        items.append({
            "request_id": rev["request_id"],
            "external_key": key,
            "revision": rev["revision"],
            "label": rev["label"],
            "base_name": rev["base_name"],
            "expected_count": target,
            "scope": rev["scope"],
            "counts": b,
            "missing": None if target is None else max(0, target - ready),
            "surplus": None if target is None else max(0, ready - target),
        })
    items.sort(key=lambda r: r["external_key"])
    total = len(items)
    page = items[offset:offset + limit]
    assignment_rows = p.db.execute(
        "SELECT id, source_alias_id, state_version FROM assignment "
        "WHERE project_id=? ORDER BY order_index, id",
        (p.id,),
    ).fetchall()
    assignment_by_alias: dict[str, dict[str, Any]] = {}
    for asg_row in assignment_rows:
        assignment_by_alias.setdefault(asg_row["source_alias_id"], {
            "assignment_id": asg_row["id"],
            "state_version": int(asg_row["state_version"]),
        })
    mapping = []
    for preview_row in preview_rows:
        extra = assignment_by_alias.get(preview_row["alias_id"])
        mapping.append({
            **preview_row,
            "assignment_id": extra["assignment_id"] if extra else None,
            "state_version": extra["state_version"] if extra else None,
        })
    return {
        "items": page,
        "total": total,
        "limit": limit,
        "offset": offset,
        "mapping": mapping,
        "catalog_hash": _catalog_hash(catalog),
        "preview_hash": preview_data["preview_hash"],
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


def _naming_locked(conn: Any, candidate_id: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM artifact WHERE owner_type='revision' "
        "AND owner_id IN (SELECT id FROM revision WHERE candidate_id=?) "
        "AND state='published' LIMIT 1",
        (candidate_id,),
    ).fetchone()
    return row is not None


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
    candidate_ids = q.get("candidate_ids")
    if candidate_ids is not None:
        if not isinstance(candidate_ids, list) or len(candidate_ids) > 200:
            raise ValueError("BAD_CANDIDATE_IDS")
        for cid in candidate_ids:
            if not _is_uuid(cid):
                raise ValueError("BAD_CANDIDATE_ID")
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
        try:
            filename = preview_name(norm_prefix, base_stem, variant_no, extension)
        except ValueError as exc:
            raise ValueError("BAD_NAME") from exc
        items.append({
            "candidate_id": cid,
            "current_state_version": int(row["state_version"]),
            "namespace": row["name_namespace"],
            "variant_no": variant_no,
            "current_stem": stem,
            "proposed_name": filename,
            "locked": _naming_locked(p.db, cid),
        })
    preview_hash = canonical_hash({
        "version": "naming_preview_v2",
        "rows": sorted(
            [{"candidate_id": it["candidate_id"],
              "state_version": it["current_state_version"],
              "name": it["proposed_name"]} for it in items],
            key=lambda row: row["candidate_id"],
        ),
    })
    return {"prefix": norm_prefix, "preview_hash": preview_hash, "items": items,
            "total": total, "limit": limit, "offset": offset}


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
        # CAS gegen aktuelle state_version + Preview-Hash; Zielname muss mit
        # derselben kanonischen Ableitung (Prefix + Stamm + Nummer) aus der
        # aktuellen Reservierung reproduzierbar sein.
        computed_rows = []
        committed: list[dict[str, Any]] = []
        for cid, sv, name in parsed:
            row = conn.execute(
                "SELECT c.state_version, c.current_revision_id, c.lifecycle, "
                "       n.canonical_name_key AS stem, n.namespace, n.variant_no "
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
            # Artefakt-/Export-Lock: existierende Revision mit veroeffentlichtem
            # Artefakt darf nicht still umbenannt werden (Stamm-ID-Wechsel).
            if _naming_locked(conn, cid):
                raise ValueError("NAMED_ARTIFACT_LOCKED")
            variant_no = int(row["variant_no"])
            extension = _naming_format(conn, cid, row["current_revision_id"])
            suffix = f"_v{variant_no:03d}.{extension}"
            if not (isinstance(name, str) and name.endswith(suffix)):
                raise ValueError("PROPOSED_NAME_MISMATCH")
            prefix_part = name[: -len(suffix)]
            try:
                norm_prefix = normalize_token(prefix_part) if prefix_part else ""
            except ValueError as exc:
                raise ValueError("PROPOSED_NAME_MISMATCH") from exc
            # Der Name muss exakt der kanonischen Ableitung entsprechen.
            try:
                expected_name = preview_name("", prefix_part, variant_no, extension)
            except ValueError as exc:
                raise ValueError("BAD_NAME") from exc
            if expected_name != name or (norm_prefix and prefix_part != norm_prefix):
                raise ValueError("PROPOSED_NAME_MISMATCH")
            computed_rows.append({
                "candidate_id": cid,
                "state_version": int(row["state_version"]),
                "name": name,
            })
            committed.append({"candidate_id": cid, "name": name,
                              "base_stem": prefix_part, "variant_no": variant_no})
        computed_rows.sort(key=lambda row: row["candidate_id"])
        current_hash = canonical_hash({
            "version": "naming_preview_v2",
            "rows": computed_rows,
        })
        if current_hash != preview_hash:
            # Klare Konflikterkennung; kein Teil-Commit.
            raise ValueError("STALE_NAME_PREVIEW")
        result: list[dict[str, Any]] = []
        for entry in committed:
            cid = entry["candidate_id"]
            name = entry["name"]
            try:
                norm_stem = normalize_token(entry["base_stem"])
            except ValueError as exc:
                raise ValueError("BAD_NAME") from exc
            final_key = f"{norm_stem}_v{int(entry['variant_no']):03d}"
            existing = conn.execute(
                "SELECT candidate_id FROM name_reservation WHERE canonical_name_key=? "
                "AND candidate_id<>? LIMIT 1",
                (final_key, cid),
            ).fetchone()
            if existing is not None:
                raise ValueError("NAME_CONFLICT")
            conn.execute(
                "UPDATE name_reservation SET canonical_name_key=?, created_at=datetime('now') "
                "WHERE candidate_id=?",
                (final_key, cid),
            )
            conn.execute(
                "UPDATE candidate SET state_version=state_version+1 WHERE id=?",
                (cid,),
            )
            result.append({"candidate_id": cid, "name": name})
        return {"committed": result}

    response = p.mutate("naming.apply", token, _strip_mutation_token(q), _apply)
    return {"committed": response["committed"], "count": len(response["committed"])}


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

def handle(p: Any, tools: Mapping[str, str], method: str,
           q: Mapping[str, Any]) -> dict[str, Any]:
    if method not in METHODS:
        raise ValueError("UNKNOWN_METHOD")
    if not isinstance(q, Mapping):
        raise ValueError("BAD_PARAMS")
    if method == "request.parse":
        return _request_parse(p, q)
    if method == "request.commit":
        return _request_commit(p, q)
    if method == "request.assign":
        return _request_assign(p, q)
    if method == "request.bulk_assign":
        return _bulk_assign(p, q)
    if method == "request.list":
        return _request_list(p, q)
    if method == "naming.preview":
        return _naming_preview(p, q)
    if method == "naming.apply":
        return _naming_apply(p, q)
    raise ValueError("UNKNOWN_METHOD")


__all__ = ["METHODS", "handle"]


