"""Rand- und Fehlerpfadtests fuer foley_engine.ledger."""

from __future__ import annotations

import hashlib

import pytest

from foley_engine import ledger


class _Cursor:
    def __init__(self, row=None, rows=None, rowcount=0):
        self._row = row
        self._rows = rows or []
        self.rowcount = rowcount

    def fetchone(self):
        return self._row

    def fetchall(self):
        return self._rows


class _DB:
    def __init__(self, row=None, rows=None, rowcount=0):
        self.row = row
        self.rows = rows or []
        self.rowcount = rowcount

    def execute(self, sql, params=None):
        if sql.lstrip().startswith("UPDATE"):
            return _Cursor(rowcount=self.rowcount)
        return _Cursor(row=self.row, rows=self.rows)


class _P:
    def __init__(self, db):
        self.db = db


def test_ledger_error_and_payload_validation():
    err = ledger.LedgerError("CODE", "message")
    assert err.code == "CODE" and str(err) == "message"
    assert str(ledger.LedgerError("CODE")) == "CODE"
    assert ledger.digest({"a": 1}) == hashlib.sha256(
        b'{"a":1}').hexdigest()
    with pytest.raises(ledger.LedgerError, match="PAYLOAD_INT"):
        ledger._canonical({"a": 2**63})
    with pytest.raises(ledger.LedgerError, match="PAYLOAD_NON_FINITE"):
        ledger._canonical({"a": float("inf")})
    with pytest.raises(ledger.LedgerError, match="PAYLOAD_KEY"):
        ledger._canonical({1: "x"})
    with pytest.raises(ledger.LedgerError, match="PAYLOAD_TYPE"):
        ledger._canonical({"a": {1, 2}})
    assert ledger._canonical({"a": (1, True, None, "x")}) == (
        '{"a":[1,true,null,"x"]}')
    assert ledger._canonical({"a": 1.5}) == '{"a":1.5}'


def test_payload_size_and_serialize_errors(monkeypatch):
    monkeypatch.setattr(ledger, "PAYLOAD_LIMIT", 5)
    with pytest.raises(ledger.LedgerError, match="PAYLOAD_LIMIT"):
        ledger._canonical({"a": "12345"})
    monkeypatch.setattr(ledger, "PAYLOAD_LIMIT", 8 * 1024 * 1024)
    monkeypatch.setattr(ledger.json, "dumps",
                        lambda *a, **k: (_ for _ in ()).throw(TypeError("x")))
    with pytest.raises(ledger.LedgerError, match="PAYLOAD_UNSERIALIZABLE"):
        ledger._canonical({"a": 1})


def test_decode_errors():
    with pytest.raises(ledger.LedgerError, match="PAYLOAD_TYPE"):
        ledger._decode(None, "x")
    with pytest.raises(ledger.LedgerError, match="PAYLOAD_DIGEST_MISMATCH"):
        ledger._decode("{}", "bad")
    raw = b"{"
    with pytest.raises(ledger.LedgerError, match="PAYLOAD_JSON"):
        ledger._decode(raw.decode(), hashlib.sha256(raw).hexdigest())
    raw = b"[]"
    with pytest.raises(ledger.LedgerError, match="PAYLOAD_ROOT"):
        ledger._decode(raw.decode(), hashlib.sha256(raw).hexdigest())


def test_register_target_validation_errors():
    for kwargs, code in (
        ({"kind": "bad"}, "BAD_KIND"),
        ({"canonical_root_ref": ""}, "BAD_TARGET_REF"),
        ({"logical_target_id": ""}, "BAD_LOGICAL_ID"),
    ):
        base = {"project_id": "p", "canonical_root_ref": "r",
                "logical_target_id": "l", "kind": "folder", "now": "n"}
        base.update(kwargs)
        with pytest.raises(ledger.LedgerError) as caught:
            ledger.register_target(None, **base)
        assert caught.value.code == code


def test_transition_paths():
    payload = {"state": "preparing", "x": 1}
    raw, digest = ledger.encode(payload)
    row = {"payload_json": raw, "payload_digest": digest}
    out = ledger.transition(_P(_DB(row=row, rowcount=1)), "run",
                            "preparing", "prepared", {"y": 2}, "now")
    assert out["state"] == "prepared" and out["y"] == 2
    with pytest.raises(ledger.LedgerError, match="BAD_STATE"):
        ledger.transition(None, "run", "bad", "prepared", {}, "now")
    with pytest.raises(ledger.LedgerError, match="BAD_STATE"):
        ledger.transition(None, "run", "preparing", "bad", {}, "now")
    with pytest.raises(ledger.LedgerError, match="STALE_RUN"):
        ledger.transition(_P(_DB(row=None)), "run", "preparing", "prepared",
                          {}, "now")
    with pytest.raises(ledger.LedgerError, match="STALE_RUN"):
        ledger.transition(_P(_DB(row=row, rowcount=0)), "run",
                          "preparing", "prepared", {}, "now")


def test_load_intent_errors():
    payload = {"state": "preparing"}
    raw, digest = ledger.encode(payload)
    with pytest.raises(ledger.LedgerError, match="UNKNOWN_RUN"):
        ledger.load_intent(_P(_DB(row=None)), "run")
    with pytest.raises(ledger.LedgerError, match="PAYLOAD_STATE_MISMATCH"):
        ledger.load_intent(_P(_DB(row={"state": "prepared", "payload_json": raw,
                                      "payload_digest": digest})), "run")
    assert ledger.load_intent(_P(_DB(row={
        "state": "preparing", "payload_json": raw,
        "payload_digest": digest})), "run")["state"] == "preparing"


def test_pending_and_query_paths(monkeypatch):
    monkeypatch.setattr(ledger, "load_intent",
                        lambda *a, **k: (_ for _ in ()).throw(
                            ledger.LedgerError("X")))
    assert ledger.pending_intent(_P(_DB(row={"id": "r"})), "t", "folder") is None
    assert ledger.pending_intent(_P(_DB(row=None)), "t", "folder") is None

    monkeypatch.setattr(ledger, "pending_intent",
                        lambda p, target_id, kind: {"target": target_id,
                                                    "kind": kind})
    assert ledger.find_waiting_by_target(None, "t") == {"target": "t",
                                                        "kind": "folder"}

    payloads = {"r1": {"lineage": "a"}, "r2": {"lineage": "b"}}
    monkeypatch.setattr(ledger, "load_intent",
                        lambda p, rid: payloads[rid])
    db = _DB(rows=[{"id": "r1"}, {"id": "r2"}])
    assert ledger.find_committed_by_lineage(_P(db), "t", "b") == {
        "lineage": "b"}
    assert ledger.find_committed_by_lineage(_P(db), "t", "missing") is None

    monkeypatch.setattr(ledger, "load_intent",
                        lambda p, rid: {"state": "committed"})
    assert ledger.current_delivery(_P(_DB(row={"id": "r1"})), "t",
                                   "folder") == {"state": "committed"}
    assert ledger.current_delivery(_P(_DB(row=None)), "t", "folder") is None
