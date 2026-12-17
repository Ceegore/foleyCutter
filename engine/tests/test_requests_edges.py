"""Unit-/Fehlerpfadtests fuer foley_engine.requests."""

from __future__ import annotations

import json
import sqlite3
import uuid
from types import SimpleNamespace

import pytest

from foley_engine import requests as req

HEX64 = "a" * 64
UUID1 = "11111111-1111-4111-8111-111111111111"


class Cursor:
    def __init__(self, rows):
        self.rows = list(rows)

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return list(self.rows)


class Conn:
    def __init__(self, *results):
        self.results = list(results)
        self.calls = []

    def execute(self, sql, params=()):
        self.calls.append((sql, params))
        result = self.results.pop(0) if self.results else []
        if isinstance(result, Exception):
            raise result
        if result is None:
            return Cursor([])
        if isinstance(result, list):
            return Cursor(result)
        return Cursor([result])


class ActiveConn:
    def __init__(self, candidates, decisions, arts, hards):
        self.candidates = candidates
        self.decisions = iter(decisions)
        self.arts = iter(arts)
        self.hards = iter(hards)

    def execute(self, sql, params=()):
        if "FROM candidate c JOIN assignment a" in sql:
            return Cursor(self.candidates)
        if "FROM review_decision" in sql:
            decision = next(self.decisions)
            return Cursor([] if decision is None else [{"decision": decision}])
        if "FROM artifact" in sql:
            return Cursor([{"hit": 1}] if next(self.arts) else [])
        if "FROM qc_result" in sql:
            return Cursor([{"hit": 1}] if next(self.hards) else [])
        raise AssertionError(sql)


class AssignmentDB:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def execute(self, sql, params=()):
        self.calls.append((sql, params))
        return Cursor(self.rows)


class MutateProject:
    def __init__(self, conn, project_id="proj-1"):
        self.db = conn
        self.id = project_id

    def mutate(self, method, token, params, fn):
        return fn()


def _doc(rows=None):
    return json.dumps({
        "schema_version": 1,
        "requests": rows or [{"id": "PK1", "filename": "x.wav"}],
    })


# ---------------------------------------------------------------------------
# Helfer
# ---------------------------------------------------------------------------

def test_dumps_and_loads_validation():
    assert req._dumps({"b": 1, "a": 2}) == '{"a":2,"b":1}'
    with pytest.raises(ValueError, match="JSON_INVALID"):
        req._dumps({"x": object()})
    assert req._loads(None) is None
    assert req._loads('{"a":1}') == {"a": 1}
    with pytest.raises(ValueError, match="DB_JSON_INVALID"):
        req._loads(123)
    with pytest.raises(ValueError, match="DB_JSON_INVALID"):
        req._loads("{")


def test_text_limited_cases():
    assert req._text_limited(None, 10) is None
    assert req._text_limited("abc", 10) == "abc"
    for value in ("", "   ", 3):
        with pytest.raises(ValueError, match="BAD_TEXT"):
            req._text_limited(value, 10)
    with pytest.raises(ValueError, match="BAD_TEXT"):
        req._text_limited("abcdef", 5)
    with pytest.raises(ValueError, match="BAD_TEXT"):
        req._text_limited("a\x00b", 10)
    assert req._text_limited("a\nb\tc", 10) == "a\nb\tc"


def test_basename_validation(monkeypatch):
    assert req._basename("x.wav") == "x.wav"
    for value in (None, "", " x.wav", "x.wav ", "x.", "x\uff0e", "x\x00y", 4):
        with pytest.raises(ValueError, match="UNSAFE_NAME"):
            req._basename(value)

    monkeypatch.setattr(req, "normalize_token",
                        lambda *_a: (_ for _ in ()).throw(ValueError("x")))
    with pytest.raises(ValueError, match="UNSAFE_NAME"):
        req._basename("x.wav")


def test_base_normalize_strips_known_extension():
    assert req._base_normalize("Clip.WAV") == req.normalize_token("Clip")
    assert req._base_normalize("Clip.xyz") == req.normalize_token("Clip.xyz")
    assert req._base_normalize(".wav") == req.normalize_token(".wav")


def test_request_key_validation(monkeypatch):
    assert req._request_key("PK 1") == req.normalize_token("PK 1")
    with pytest.raises(ValueError, match="UNSAFE_NAME"):
        req._request_key("")
    with pytest.raises(ValueError, match="BAD_EXTERNAL_KEY"):
        req._request_key("x" * 201)

    monkeypatch.setattr(req, "normalize_token", lambda _value: "")
    with pytest.raises(ValueError, match="BAD_EXTERNAL_KEY"):
        req._request_key("leer-normalisiert")


def test_columns_helpers_cover_both_row_shapes():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE request (id TEXT)")
    conn.execute("CREATE TABLE assignment (id TEXT)")
    assert req._has_column(conn, "request", "id") is True
    assert req._has_column(conn, "request", "scope") is False
    req._ensure_columns(conn)
    names = [r[1] for r in conn.execute("PRAGMA table_info(request)").fetchall()]
    assert {"mapping_rule", "input_json", "input_hash", "source_names_json",
            "scope"}.issubset(set(names))
    assign_names = [r[1] for r in conn.execute(
        "PRAGMA table_info(assignment)").fetchall()]
    assert "request_generation" in assign_names
    req._ensure_columns(conn)  # idempotent
    conn.row_factory = sqlite3.Row
    assert req._has_column(conn, "request", "scope") is True
    conn.close()


def test_validate_explicit_mapping():
    assert req._validate_explicit_mapping(None) == {}
    with pytest.raises(ValueError, match="BAD_EXPLICIT"):
        req._validate_explicit_mapping([])
    with pytest.raises(ValueError, match="BAD_EXPLICIT"):
        req._validate_explicit_mapping({1: "x"})
    with pytest.raises(ValueError, match="BAD_EXPLICIT"):
        req._validate_explicit_mapping({"": "x"})
    with pytest.raises(ValueError, match="BAD_EXPLICIT"):
        req._validate_explicit_mapping({"a": 1})
    assert req._validate_explicit_mapping({"a": None, "b": "PK-1"}) == {
        "a": None, "b": "PK-1"}


def test_latest_revision_uses_expected_query():
    conn = Conn({"id": "r1"})
    assert req._latest_revision(conn, "PK1") == {"id": "r1"}
    sql, params = conn.calls[0]
    assert "ORDER BY revision DESC" in sql and params == (None, "PK1")


def test_propose_mapping_paths(monkeypatch):
    sources = [{"alias_id": "a1", "sha256": "s" * 64, "basename": "take.wav"}]
    catalog = [{"request_id": "r1", "external_key": "K1", "revision": 2,
                "base_name": "base", "source_names": [], "label": "L",
                "expected_count": 1, "scope": "request"}]

    def fail(*_a):
        raise ValueError("PLAN_FAIL")

    monkeypatch.setattr(req._plan, "mapping", fail)
    with pytest.raises(ValueError, match="PLAN_FAIL"):
        req._propose_mapping(sources, catalog, None)

    monkeypatch.setattr(req._plan, "mapping", lambda *_a: [
        {"alias_id": "unknown", "request_id": "K1", "rule": "manual",
         "status": "matched"}])
    with pytest.raises(ValueError, match="UNKNOWN_MAPPING_ID"):
        req._propose_mapping(sources, catalog, None)

    rows = [
        {"alias_id": "a1", "request_id": "K1", "rule": "manual",
         "status": "matched", "options": ["x"]},
        {"alias_id": "a1", "request_id": "K1", "rule": "bogus",
         "status": "matched"},
        {"alias_id": "a1", "request_id": "K1", "rule": "source_name",
         "status": "unmatched"},
        {"alias_id": "a1", "request_id": None, "rule": "unresolved",
         "status": "unmatched"},
    ]
    monkeypatch.setattr(req._plan, "mapping", lambda *_a: rows)
    out = req._propose_mapping(sources, catalog, None)
    assert len(out) == 4
    assert out[0]["rule"] == "manual" and out[0]["request_id"] == "r1"
    assert out[1]["rule"] == "unresolved"
    assert out[2]["rule"] == "unresolved"
    assert out[3]["request_external_key"] is None


def test_manual_overrides_skips_empty_alias_and_handles_generations():
    rows = [
        {"alias_id": None, "request_id": None, "request_generation": 0,
         "state_version": 0, "external_key": None},
        {"alias_id": "", "request_id": None, "request_generation": 0,
         "state_version": 0, "external_key": None},
        {"alias_id": "a1", "request_id": "r1", "request_generation": 0,
         "state_version": 0, "external_key": "K1"},
        {"alias_id": "a2", "request_id": None, "request_generation": 2,
         "state_version": 0, "external_key": None},
        {"alias_id": "a3", "request_id": None, "request_generation": 0,
         "state_version": 1, "external_key": None},
        {"alias_id": "a4", "request_id": "r2", "request_generation": 0,
         "state_version": 0, "external_key": None},
        {"alias_id": "a5", "request_id": None, "request_generation": 0,
         "state_version": 0, "external_key": None},
    ]
    assert req._manual_overrides(Conn(rows), "proj") == {
        "a1": "K1", "a2": None, "a3": None}


def test_sources_snapshot_limit(monkeypatch):
    monkeypatch.setattr(req, "_REQ_MAX_SOURCES", 0)
    conn = Conn([{"alias_id": "a1", "basename": "x.wav", "sha256": "s" * 64,
                  "source_id": "s1"}])
    with pytest.raises(ValueError, match="SOURCE_LIMIT_OR_DUPLICATE"):
        req._sources_snapshot(conn, "proj")


# ---------------------------------------------------------------------------
# B82: TXT-Labels ohne vorherige Request-Zeile
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("line", [
    "Filename: x.wav",
    "Label: x",
    "Prompt: x",
    "Target_description: x",
    "Loop: true",
    "Scope: request",
    "Quellen: a.wav",
])
def test_txt_label_without_id_returns_bad_request(line):
    with pytest.raises(ValueError, match="BAD_REQUEST"):
        req._parse_txt(line + "\n")


# ---------------------------------------------------------------------------
# Dokument-Normalisierung / Parser
# ---------------------------------------------------------------------------

def test_coerce_document_validation_errors(monkeypatch):
    with pytest.raises(ValueError, match="BAD_INPUT"):
        req._coerce_document({})
    with pytest.raises(ValueError, match="BAD_INPUT"):
        req._coerce_document({"input": {}, "json": _doc()})
    with pytest.raises(ValueError, match="BAD_INPUT"):
        req._coerce_document({"input": []})
    with pytest.raises(ValueError, match="BAD_INPUT"):
        req._coerce_document({"input": {"kind": "json", "raw": 1}})
    with pytest.raises(ValueError, match="JSON_BLOCK_INVALID"):
        req._coerce_document({"input": {"kind": "json", "raw": "{"}})
    with pytest.raises(ValueError, match="BAD_INPUT"):
        req._coerce_document({"input": {"kind": "requests", "document": []}})
    with pytest.raises(ValueError, match="BAD_INPUT"):
        req._coerce_document({"input": {
            "kind": "requests",
            "document": {"schema_version": 1, "requests": [
                {"id": "PK1", "filename": "x.wav"}]},
            "warnings": "nope"}})
    with pytest.raises(ValueError, match="BAD_INPUT"):
        req._coerce_document({"input": {
            "kind": "requests", "document": {
                "schema_version": 1, "requests": [
                    {"id": "PK1", "filename": "x.wav"}]},
            "warnings": [1]}})
    with pytest.raises(ValueError, match="BAD_INPUT"):
        req._coerce_document({"input": {"kind": "txt", "raw": 1}})
    with pytest.raises(ValueError, match="BAD_INPUT"):
        req._coerce_document({"input": {"kind": "unbekannt"}})
    with pytest.raises(ValueError, match="BAD_INPUT"):
        req._coerce_document({"input": {"kind": None}})


def test_coerce_document_modes():
    out = req._coerce_document({"json": _doc()})
    assert out["source"] == "json"
    out = req._coerce_document({"json": "ID: PK1\nDateiname: x.wav\n"})
    assert out["source"] == "txt"
    out = req._coerce_document({"input": {"kind": "json", "raw": _doc()}})
    assert out["source"] == "json"
    out = req._coerce_document({"input": {
        "kind": "requests", "warnings": ["TABLE_OK"],
        "document": {"schema_version": 1, "requests": [
            {"id": "PK2", "filename": "hit.wav"}]}}})
    assert "TABLE_OK" in out["warnings"]
    out = req._coerce_document({"input": {
        "kind": "txt", "raw": "ID: PK3\nDateiname: x.wav\n"}})
    assert out["source"] == "txt"


def test_parse_strict_document_validation(monkeypatch):
    bad_docs = [
        None, [], {}, {"schema_version": 1},
        {"schema_version": 1, "requests": []},
        {"schema_version": 1, "requests": [{"id": "X", "filename": "x.wav"}],
         "extra": 1},
        {"schema_version": True, "requests": [{"id": "X", "filename": "x.wav"}]},
        {"schema_version": 2, "requests": [{"id": "X", "filename": "x.wav"}]},
    ]
    for document in bad_docs:
        with pytest.raises(ValueError) as ctx:
            req._parse_strict_document(document)
        assert str(ctx.value) in ("BAD_REQUEST_DOCUMENT", "REQUEST_LIMIT")

    with pytest.raises(ValueError, match="NAME_REQUIRED"):
        req._parse_strict_document({
            "schema_version": 1, "requests": [{"id": "X"}]})

    monkeypatch.setattr(req, "_REQ_MAX_ROWS", 0)
    with pytest.raises(ValueError, match="REQUEST_LIMIT"):
        req._parse_strict_document({
            "schema_version": 1, "requests": [{"id": "X", "filename": "x.wav"}]})


@pytest.mark.parametrize("raw,code", [
    (123, "BAD_INPUT"),
    ("ID: !!!\n", "BAD_ID"),
    ("ID: PK1\nID: PK1\n", "DUPLICATE_REQUEST_ID"),
    ("Soll: 3\n", "BAD_REQUEST"),
    ("ID: PK1\nDateiname: x.wav\nSoll: abc\n", "BAD_EXPECTED_COUNT"),
    ("ID: PK1\nDateiname: x.wav\nSoll: 0\n", "BAD_EXPECTED_COUNT"),
    ("ID: PK1\nDateiname: x.wav\nSoll: 100001\n", "BAD_EXPECTED_COUNT"),
    ("ID: PK1\nDateiname: x.wav\nLoop: maybe\n", "BAD_LOOP"),
    ("ID: PK1\nDateiname: x.wav\nScope: global\n", "BAD_SCOPE_OR_LOOP"),
    ("ID: PK1\nDateiname: bad\x00.wav\n", "UNSAFE_NAME"),
    ("ID: PK1\nDateiname: x.wav\nSoll: null\n", "VALID"),
])
def test_parse_txt_error_and_valid_cases(raw, code):
    if code == "VALID":
        out = req._parse_txt(raw)
        assert out["source"] == "txt"
        assert out["requests"][0]["expected_count"] is None
    else:
        with pytest.raises(ValueError, match=code):
            req._parse_txt(raw)


def test_parse_txt_limits_and_warnings(monkeypatch):
    monkeypatch.setattr(req, "_REQ_INPUT_LIMIT", 5)
    with pytest.raises(ValueError, match="TEXT_TOO_LARGE"):
        req._parse_txt("123456")
    monkeypatch.setattr(req, "_REQ_INPUT_LIMIT", 4 * 1024 * 1024)

    with pytest.raises(ValueError, match="TEXT_TOO_MANY_LINES"):
        req._parse_txt("\n".join(["x"] * 10001))
    with pytest.raises(ValueError, match="NO_SUPPORTED_REQUESTS"):
        req._parse_txt("# nur Kommentar\n\n")

    raw = ("kein Label hier\nUnbekannt: Wert\n"
           "ID: PK1\nDateiname: `x.wav`\n")
    out = req._parse_txt(raw)
    assert out["source"] == "txt"
    assert "UNSUPPORTED_LINE" in out["warnings"]
    assert "UNKNOWN_LABEL" in out["warnings"]
    assert "TXT_LINEAR" in out["warnings"]


def test_parse_txt_full_success_fields():
    raw = (
        "ID: PK1\n"
        "Dateiname: `Tür schließen.wav`\n"
        "Label: Tür\n"
        "Soll: 3\n"
        "Loop: ja\n"
        "Scope: request\n"
        "Quellen: a.wav; b.wav\n"
        "Prompt: öffne die Tür\n"
        "Target_description: Beschreibung\n"
    )
    out = req._parse_txt(raw)
    request = out["requests"][0]
    assert request["id"] == "PK1"
    assert request["source_names"] == ["a.wav", "b.wav"]
    assert request["loop"] is True
    assert request["scope"] == "request"
    assert out["warnings"]


# ---------------------------------------------------------------------------
# Validierungsbranches der RPC-nahen Funktionen
# ---------------------------------------------------------------------------

def test_request_commit_validation():
    with pytest.raises(ValueError, match="BAD_MUTATION_TOKEN"):
        req._request_commit(None, {})
    with pytest.raises(ValueError, match="BAD_CATALOG_HASH"):
        req._request_commit(None, {"mutation_token": "tok", "json": _doc()})
    with pytest.raises(ValueError, match="BAD_CATALOG_HASH"):
        req._request_commit(None, {"mutation_token": "tok", "json": _doc(),
                                   "expected_catalog_hash": "not-a-hash"})


def test_request_assign_validation():
    base = {"mutation_token": "tok", "alias_id": UUID1, "preview_hash": HEX64,
            "expected_state_version": 0}
    with pytest.raises(ValueError, match="BAD_MUTATION_TOKEN"):
        req._request_assign(None, {**base, "mutation_token": ""})
    with pytest.raises(ValueError, match="BAD_ALIAS_ID"):
        req._request_assign(None, {**base, "alias_id": "kaputt"})
    with pytest.raises(ValueError, match="BAD_REQUEST_KEY"):
        req._request_assign(None, {**base, "request_external_key": "bad key!"})
    with pytest.raises(ValueError, match="BAD_PREVIEW_HASH"):
        req._request_assign(None, {**base, "preview_hash": "x"})
    for bad in (-1, True, "1", 1.5):
        with pytest.raises(ValueError, match="BAD_EXPECTED_STATE_VERSION"):
            req._request_assign(None, {**base, "expected_state_version": bad})


def test_bulk_assign_validation(monkeypatch):
    item = {"alias_id": UUID1, "request_external_key": "PK1",
            "expected_state_version": 0}
    base = {"mutation_token": "tok", "preview_hash": HEX64, "items": [item]}
    with pytest.raises(ValueError, match="BAD_MUTATION_TOKEN"):
        req._bulk_assign(None, {**base, "mutation_token": ""})
    with pytest.raises(ValueError, match="BAD_PREVIEW_HASH"):
        req._bulk_assign(None, {**base, "preview_hash": "x"})
    for items in (None, [], ["x"] * 201):
        with pytest.raises(ValueError, match="BAD_BULK_ITEMS"):
            req._bulk_assign(None, {**base, "items": items})
    with pytest.raises(ValueError, match="BAD_BULK_ITEMS"):
        req._bulk_assign(None, {**base, "allow_unassigned": "yes"})
    bad_items = [
        "not-a-dict",
        {**item, "extra": 1},
        {**item, "alias_id": "kaputt"},
        {**item, "request_external_key": "bad key!"},
        {**item, "expected_state_version": True},
    ]
    for bad in bad_items:
        with pytest.raises(ValueError, match="BAD_BULK_ITEMS|BAD_ALIAS_ID|BAD_REQUEST_KEY|BAD_EXPECTED_STATE_VERSION"):
            req._bulk_assign(None, {**base, "items": [bad]})
    with pytest.raises(ValueError, match="DUPLICATE_ALIAS_ID"):
        req._bulk_assign(None, {**base, "items": [item, item]})

    monkeypatch.setattr(req, "_preview_payload",
                        lambda _p: {"preview_hash": "b" * 64, "rows": []})
    with pytest.raises(ValueError, match="STALE_MAPPING_PREVIEW"):
        req._bulk_assign(None, base)
    monkeypatch.setattr(req, "_preview_payload",
                        lambda _p: {"preview_hash": HEX64, "rows": []})
    with pytest.raises(ValueError, match="UNKNOWN_ASSIGNMENT"):
        req._bulk_assign(None, base)
    unresolved = {**item, "request_external_key": None}
    monkeypatch.setattr(req, "_preview_payload",
                        lambda _p: {"preview_hash": HEX64,
                                    "rows": [{"alias_id": UUID1}]})
    with pytest.raises(ValueError, match="MAPPING_UNRESOLVED"):
        req._bulk_assign(None, {**base, "items": [unresolved]})


def test_naming_apply_validation():
    item = {"candidate_id": UUID1, "expected_state_version": 0,
            "proposed_name": "x_v001.wav"}
    base = {"mutation_token": "tok", "preview_hash": HEX64, "items": [item]}
    with pytest.raises(ValueError, match="BAD_MUTATION_TOKEN"):
        req._naming_apply(None, {**base, "mutation_token": ""})
    with pytest.raises(ValueError, match="BAD_PREVIEW_HASH"):
        req._naming_apply(None, {**base, "preview_hash": "x"})
    for items in (None, [], ["x"] * 201):
        with pytest.raises(ValueError, match="BAD_ITEMS"):
            req._naming_apply(None, {**base, "items": items})
    bad_items = [
        "not-a-dict",
        {**item, "extra": 1},
        {**item, "candidate_id": "kaputt"},
        {**item, "expected_state_version": True},
        {**item, "expected_state_version": -1},
        {**item, "proposed_name": ""},
    ]
    for bad in bad_items:
        with pytest.raises(ValueError, match="BAD_ITEMS"):
            req._naming_apply(None, {**base, "items": [bad]})
    with pytest.raises(ValueError, match="BAD_ITEMS"):
        req._naming_apply(None, {**base, "items": [item, item]})


def test_request_list_validation():
    for opts in ({"limit": 0}, {"limit": 201}, {"limit": True},
                 {"limit": "1"}, {"offset": -1}, {"offset": True},
                 {"offset": "0"}):
        with pytest.raises(ValueError, match="BAD_LIMIT|BAD_OFFSET"):
            req._request_list(None, opts)


def test_naming_preview_validation(monkeypatch):
    with pytest.raises(ValueError, match="BAD_PREFIX"):
        req._naming_preview(None, {"prefix": 3})
    with pytest.raises(ValueError, match="BAD_PREFIX"):
        req._naming_preview(None, {"prefix": "x" * 121})
    monkeypatch.setattr(req, "normalize_token",
                        lambda *_a: (_ for _ in ()).throw(ValueError("x")))
    with pytest.raises(ValueError, match="BAD_PREFIX"):
        req._naming_preview(None, {"prefix": "x"})
    monkeypatch.undo()
    for bad_ids in ("notalist", [UUID1] * 201, ["kaputt"]):
        with pytest.raises(ValueError, match="BAD_CANDIDATE_IDS|BAD_CANDIDATE_ID"):
            req._naming_preview(None, {"prefix": "", "candidate_ids": bad_ids})
    for opts in ({"limit": 0}, {"limit": 201}, {"offset": -1},
                 {"limit": True}, {"offset": "0"}):
        with pytest.raises(ValueError, match="BAD_LIMIT|BAD_OFFSET"):
            req._naming_preview(None, {"prefix": "", "candidate_ids": [],
                                       **opts})


def test_handle_validation(monkeypatch):
    with pytest.raises(ValueError, match="UNKNOWN_METHOD"):
        req.handle(None, {}, "nope", {})
    with pytest.raises(ValueError, match="BAD_PARAMS"):
        req.handle(None, {}, "request.list", [])
    monkeypatch.setattr(req, "METHODS", frozenset({"request.list", "extra"}))
    with pytest.raises(ValueError, match="UNKNOWN_METHOD"):
        req.handle(None, {}, "extra", {})


def test_parse_txt_bold_empty_value_and_loop_false():
    raw = ("ID: PK1\nDateiname: x.wav\nPrompt: `**text**`\n"
           "Loop: false\nLabel:\n")
    out = req._parse_txt(raw)
    assert out["requests"][0]["loop"] is False
    assert out["requests"][0]["prompt"] == "text"


def test_parse_txt_expected_count_null_before_first_row():
    raw = "Soll: null\nID: PK1\nDateiname: x.wav\n"
    out = req._parse_txt(raw)
    assert out["requests"][0]["id"] == "PK1"


def _commit_preview_row(**overrides):
    row = {"external_key": "K1", "input_hash": "h1", "base_name": "base",
           "label": "L", "expected_count": 1, "scope": "request",
           "source_names": [], "target_description": None, "loop": False,
           "prompt": None}
    row.update(overrides)
    return row


def test_request_commit_duplicate_and_bad_base(monkeypatch):
    monkeypatch.setattr(req, "_request_parse", lambda *_a: {
        "rows": [_commit_preview_row(), _commit_preview_row()]})
    q = {"mutation_token": "tok", "expected_catalog_hash": HEX64,
         "confirmed_warnings": True, "json": _doc()}
    with pytest.raises(ValueError, match="DUPLICATE_REQUEST_ID"):
        req._request_commit(MutateProject(Conn()), q)

    row = _commit_preview_row(base_name="bad")
    monkeypatch.setattr(req, "_request_parse", lambda *_a: {"rows": [row]})
    input_hash = req._catalog_hash([{"external_key": "K1", "revision": 1,
                                     "input_hash": "h1"}])
    expected = req._preview_catalog_hash([], input_hash)
    monkeypatch.setattr(req, "normalize_token",
                        lambda _value: (_ for _ in ()).throw(ValueError("x")))
    q2 = {"mutation_token": "tok", "expected_catalog_hash": expected,
          "confirmed_warnings": True, "json": _doc()}
    with pytest.raises(ValueError, match="BAD_BASE_NAME"):
        req._request_commit(MutateProject(Conn()), q2)


def test_request_assign_unknown_and_missing_assignment(monkeypatch):
    q = {"mutation_token": "tok", "alias_id": UUID1,
         "preview_hash": HEX64, "expected_state_version": 0}
    monkeypatch.setattr(req, "_preview_payload", lambda _p: {
        "preview_hash": HEX64, "rows": []})
    with pytest.raises(ValueError, match="UNKNOWN_ASSIGNMENT"):
        req._request_assign(None, q)

    monkeypatch.setattr(req, "_preview_payload", lambda _p: {
        "preview_hash": HEX64, "rows": [{"alias_id": UUID1}]})
    with pytest.raises(ValueError, match="ASSIGNMENT_NOT_FOUND"):
        req._request_assign(MutateProject(Conn()), q)


def test_bulk_assign_missing_assignment(monkeypatch):
    item = {"alias_id": UUID1, "request_external_key": "PK1",
            "expected_state_version": 0}
    q = {"mutation_token": "tok", "preview_hash": HEX64, "items": [item]}
    monkeypatch.setattr(req, "_preview_payload", lambda _p: {
        "preview_hash": HEX64, "rows": [{"alias_id": UUID1}]})
    with pytest.raises(ValueError, match="ASSIGNMENT_NOT_FOUND"):
        req._bulk_assign(MutateProject(Conn()), q)


def test_apply_single_mapping_matrix():
    alias = {"id": "src1", "sha256": "s" * 64}
    asg = {"id": "asg1", "project_id": "p1", "source_id": "src1",
           "state_version": 0, "request_id": None, "request_generation": 0,
           "source_alias_id": None}
    with pytest.raises(ValueError, match="ALIAS_NOT_FOUND"):
        req._apply_single_mapping(Conn(), "asg1", "a1", None, 0)
    with pytest.raises(ValueError, match="ASSIGNMENT_NOT_FOUND"):
        req._apply_single_mapping(Conn([alias]), "asg1", "a1", None, 0)
    with pytest.raises(ValueError, match="ALIAS_NOT_BOUND"):
        req._apply_single_mapping(
            Conn(alias, {**asg, "source_id": "other"}), "asg1", "a1", None, 0)
    with pytest.raises(ValueError, match="STALE_REVISION"):
        req._apply_single_mapping(
            Conn(alias, {**asg, "state_version": 1}), "asg1", "a1", None, 0)

    assert req._apply_single_mapping(
        Conn(alias, asg), "asg1", "a1", None, 0) is None

    conn = Conn(alias, asg, {"project_id": "p1"}, None)
    with pytest.raises(ValueError, match="REQUEST_NOT_FOUND"):
        req._apply_single_mapping(conn, "asg1", "a1", "PK1", 0)

    conn2 = Conn(alias, asg, {"project_id": "p1"},
                 {"id": "req1", "revision": 1})
    assert req._apply_single_mapping(conn2, "asg1", "a1", "PK1", 0) is None


def test_p_project_id_present_and_missing():
    assert req.p_project_id(Conn([{"project_id": "p1"}]), "asg1") == "p1"
    with pytest.raises(ValueError, match="ASSIGNMENT_NOT_FOUND"):
        req.p_project_id(Conn(), "asg1")


def test_request_list_counters_and_mapping(monkeypatch):
    catalog = [{"request_id": "r1", "external_key": "K1", "revision": 1,
                "input_hash": "h1", "label": "L", "base_name": "base",
                "expected_count": 4, "scope": "request"}]
    assignments = [
        {"assignment_id": "a1", "request_id": "r1", "request_generation": 1,
         "source_sha256": "s", "basename": "x", "alias_id": "al1"},
        {"assignment_id": "a2", "request_id": "r1", "request_generation": 1,
         "source_sha256": "s", "basename": "x", "alias_id": "al2"},
        {"assignment_id": "a3", "request_id": "r1", "request_generation": 1,
         "source_sha256": "s", "basename": "x", "alias_id": "al3"},
        {"assignment_id": "a4", "request_id": "r1", "request_generation": 1,
         "source_sha256": "s", "basename": "x", "alias_id": "al4"},
        {"assignment_id": "a6", "request_id": None, "request_generation": 1,
         "source_sha256": "s", "basename": "x", "alias_id": "al6"},
        {"assignment_id": "a7", "request_id": "missing", "request_generation": 1,
         "source_sha256": "s", "basename": "x", "alias_id": "al7"},
    ]
    active = [
        {"assignment_id": "a1", "decision": "accepted", "export_ready": True},
        {"assignment_id": "a2", "decision": "rejected", "export_ready": False},
        {"assignment_id": "a3", "decision": "deferred", "export_ready": False},
        {"assignment_id": "a4", "decision": "unreviewed", "export_ready": False},
        {"assignment_id": "missing", "decision": "accepted", "export_ready": True},
        {"assignment_id": "a6", "decision": "accepted", "export_ready": True},
        {"assignment_id": "a7", "decision": "accepted", "export_ready": True},
    ]
    p = SimpleNamespace(id="proj-1", db=AssignmentDB([
        {"id": "a1", "source_alias_id": "al1", "state_version": 2},
    ]))
    monkeypatch.setattr(req, "_load_catalog", lambda *_a: catalog)
    monkeypatch.setattr(req, "_sources_snapshot", lambda *_a: [])
    monkeypatch.setattr(req, "_preview_payload", lambda _p: {
        "preview_hash": "prev", "rows": [
            {"alias_id": "al1", "rule": "unresolved",
             "request_external_key": None, "status": "unmatched"}]})
    monkeypatch.setattr(req, "_active_candidate_rows", lambda *_a: active)
    monkeypatch.setattr(req, "_assignments_snapshot", lambda *_a: assignments)
    out = req._request_list(p, {"limit": 100, "offset": 0})
    assert out["items"][0]["counts"] == {
        "active": 4, "accepted": 1, "rejected": 1, "open": 1,
        "deferred": 1, "export_ready": 1}
    assert out["items"][0]["missing"] == 3
    assert out["items"][0]["surplus"] == 0
    assert out["mapping"][0]["assignment_id"] == "a1"
    assert out["mapping"][0]["state_version"] == 2


def test_active_candidate_rows_decisions_and_export_ready():
    candidates = [
        {"candidate_id": "c1", "assignment_id": "a1", "current_revision_id": "v1"},
        {"candidate_id": "c2", "assignment_id": "a2", "current_revision_id": "v2"},
        {"candidate_id": "c3", "assignment_id": "a3", "current_revision_id": "v3"},
        {"candidate_id": "c4", "assignment_id": "a4", "current_revision_id": "v4"},
        {"candidate_id": "c5", "assignment_id": "a5", "current_revision_id": "v5"},
        {"candidate_id": "c6", "assignment_id": "a6", "current_revision_id": "v6"},
        {"candidate_id": "c7", "assignment_id": "a7", "current_revision_id": "v7"},
    ]
    conn = ActiveConn(
        candidates,
        [None, "accepted", "rejected", "deferred", "undone", "accepted", "other"],
        [True, True, True, False, True, True, False],
        [False, False, False, False, False, True, True],
    )
    rows = req._active_candidate_rows(conn, "proj-1")
    by_id = {r["candidate_id"]: r for r in rows}
    assert by_id["c1"]["decision"] == "unreviewed"
    assert by_id["c2"]["decision"] == "accepted" and by_id["c2"]["export_ready"]
    assert by_id["c3"]["decision"] == "rejected" and not by_id["c3"]["export_ready"]
    assert by_id["c4"]["decision"] == "deferred"
    assert by_id["c5"]["decision"] == "unreviewed"
    assert by_id["c6"]["decision"] == "accepted" and not by_id["c6"]["export_ready"]
    assert by_id["c7"]["decision"] == "unreviewed"


def test_naming_format_variants():
    assert req._naming_format(Conn(), "cid", None) == "wav"
    assert req._naming_format(Conn([{"relative_audio_path": "x.flac"}]),
                              "cid", "rev") == "flac"
    assert req._naming_format(
        Conn({"relative_audio_path": "x.mp3"}, {"recipe_json": "{"}),
        "cid", "rev") == "wav"
    assert req._naming_format(
        Conn(None, {"recipe_json": json.dumps({"container": "flac"})}),
        "cid", "rev") == "flac"
    assert req._naming_format(
        Conn(None, {"recipe_json": json.dumps({"container": "mp3"})}),
        "cid", "rev") == "wav"
    assert req._naming_format(Conn(None, None), "cid", "rev") == "wav"


def test_naming_preview_defaults_and_errors(monkeypatch):
    assert req._naming_preview(None, {"candidate_ids": []})["prefix"] == ""
    p = SimpleNamespace(id="proj-1", db=Conn([None]))
    with pytest.raises(ValueError, match="CANDIDATE_NOT_FOUND"):
        req._naming_preview(p, {"prefix": "", "candidate_ids": [UUID1]})

    row = {"id": UUID1, "assignment_id": "a1", "name_namespace": "ns",
           "variant_no": 1, "current_revision_id": None, "state_version": 0,
           "canonical_name_key": "custom_v001"}
    p2 = SimpleNamespace(id="proj-1", db=Conn([row]))
    monkeypatch.setattr(req, "_naming_format", lambda *_a: "wav")
    monkeypatch.setattr(req, "_naming_locked", lambda *_a: False)
    monkeypatch.setattr(req, "preview_name",
                        lambda *_a: (_ for _ in ()).throw(ValueError("bad")))
    with pytest.raises(ValueError, match="BAD_NAME"):
        req._naming_preview(p2, {"prefix": "", "candidate_ids": [UUID1]})


def _naming_candidate_row(**overrides):
    row = {"state_version": 0, "current_revision_id": None,
           "lifecycle": "active", "stem": "custom_v001", "namespace": "ns",
           "variant_no": 1}
    row.update(overrides)
    return row


def _naming_q(name, preview_hash=HEX64, state_version=0):
    return {"mutation_token": "tok", "preview_hash": preview_hash,
            "items": [{"candidate_id": UUID1,
                       "expected_state_version": state_version,
                       "proposed_name": name}]}


def _naming_patches(monkeypatch, *, preview=None, normalize=None):
    monkeypatch.setattr(req, "_naming_locked", lambda *_a: False)
    monkeypatch.setattr(req, "_naming_format", lambda *_a: "wav")
    monkeypatch.setattr(req, "normalize_token",
                        normalize if normalize is not None else (lambda value: value))
    if preview is not None:
        monkeypatch.setattr(req, "preview_name", preview)


def test_naming_apply_row_and_name_errors(monkeypatch):
    with pytest.raises(ValueError, match="CANDIDATE_NOT_FOUND"):
        req._naming_apply(MutateProject(Conn([None])), _naming_q("custom_v001.wav"))
    with pytest.raises(ValueError, match="CANDIDATE_RETIRED"):
        req._naming_apply(
            MutateProject(Conn([_naming_candidate_row(lifecycle="retired")])),
            _naming_q("custom_v001.wav"))

    _naming_patches(monkeypatch)
    with pytest.raises(ValueError, match="PROPOSED_NAME_MISMATCH"):
        req._naming_apply(MutateProject(Conn([_naming_candidate_row()])),
                          _naming_q("badname"))

    _naming_patches(monkeypatch,
                    normalize=lambda _v: (_ for _ in ()).throw(ValueError("x")))
    with pytest.raises(ValueError, match="PROPOSED_NAME_MISMATCH"):
        req._naming_apply(MutateProject(Conn([_naming_candidate_row()])),
                          _naming_q("badprefix_v001.wav"))

    _naming_patches(monkeypatch,
                    preview=lambda *_a: (_ for _ in ()).throw(ValueError("x")))
    with pytest.raises(ValueError, match="BAD_NAME"):
        req._naming_apply(MutateProject(Conn([_naming_candidate_row()])),
                          _naming_q("custom_v001.wav"))

    _naming_patches(monkeypatch, preview=lambda *_a: "other_v001.wav")
    with pytest.raises(ValueError, match="PROPOSED_NAME_MISMATCH"):
        req._naming_apply(MutateProject(Conn([_naming_candidate_row()])),
                          _naming_q("custom_v001.wav"))


def test_naming_apply_stale_conflict_and_second_loop_bad_name(monkeypatch):
    _naming_patches(monkeypatch)
    with pytest.raises(ValueError, match="STALE_NAME_PREVIEW"):
        req._naming_apply(MutateProject(Conn([_naming_candidate_row()])),
                          _naming_q("custom_v001.wav", preview_hash="0" * 64))

    correct = req.canonical_hash({
        "version": "naming_preview_v2",
        "rows": [{"candidate_id": UUID1, "state_version": 0,
                  "name": "custom_v001.wav"}],
    })
    with pytest.raises(ValueError, match="NAME_CONFLICT"):
        req._naming_apply(
            MutateProject(Conn(_naming_candidate_row(),
                               {"candidate_id": "other"})),
            _naming_q("custom_v001.wav", preview_hash=correct))

    original = req.normalize_token
    calls = {"n": 0}

    def fail_second(value):
        calls["n"] += 1
        if calls["n"] == 2:
            raise ValueError("second")
        return original(value)

    _naming_patches(monkeypatch, normalize=fail_second)
    with pytest.raises(ValueError, match="BAD_NAME"):
        req._naming_apply(MutateProject(Conn([_naming_candidate_row()])),
                          _naming_q("custom_v001.wav", preview_hash=correct))
