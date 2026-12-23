"""Review-Validatoren, QC-/Entscheidungslogik, Bulk, Undo, Action, Dispatch."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from foley_engine import review

U1 = "00000000-0000-4000-8000-000000000001"
U2 = "00000000-0000-4000-8000-000000000002"


class _Cur:
    def __init__(self, row=None, rows=None):
        self.row = row
        self.rows = rows or []

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.rows


class _Conn:
    def __init__(self, row=None, rows=None):
        self.row = row
        self.rows = rows or []
        self.sql = []

    def execute(self, sql, params=None):
        self.sql.append(sql)
        if "FROM qc_result" in sql:
            return _Cur(rows=self.rows)
        return _Cur(row=self.row)


def test_canonical_uuid_int_findings():
    with pytest.raises(ValueError, match="PAYLOAD_INT_RANGE"):
        review._canonical(2**63)
    for bad in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError, match="PAYLOAD_NON_FINITE"):
            review._canonical(bad)
    with pytest.raises(ValueError, match="PAYLOAD_KEY"):
        review._canonical({1: "x"})
    with pytest.raises(ValueError, match="PAYLOAD_TYPE"):
        review._canonical(object())
    assert review._canonical(1.5) == "1.5"

    with pytest.raises(ValueError, match="BAD_CANDIDATE"):
        review._uuid("bad", "BAD_CANDIDATE")
    with pytest.raises(ValueError, match="BAD_VERSION"):
        review._int(True, "BAD_VERSION")
    with pytest.raises(ValueError, match="BAD_VERSION"):
        review._int("1", "BAD_VERSION")
    assert review._findings(["a", {"code": "b"}]) == ["a", "b"]
    with pytest.raises(ValueError, match="BAD_QC_FIELD"):
        review._findings([1])


def test_candidate_revision_qc_and_ack():
    with pytest.raises(ValueError, match="UNKNOWN_CANDIDATE"):
        review._candidate_row(_Conn(), U1)
    with pytest.raises(ValueError, match="UNKNOWN_REVISION"):
        review._revision_row(_Conn(), U1, U2)
    with pytest.raises(ValueError, match="QC_MISSING"):
        review._current_qc(_Conn(rows=[]), U1, None)
    rows = [{"artifact_id": "other"}]
    with pytest.raises(ValueError, match="QC_MISSING"):
        review._current_qc(_Conn(rows=rows), U1, "a")
    row = {"artifact_id": "a", "checked_at": "t", "profile_hash": "p",
           "engine_hash": "e", "format_fingerprint": "f", "severity": "info",
           "code": "c"}
    with pytest.raises(ValueError, match="QC_MIXED_SET"):
        review._current_qc(_Conn(rows=[row, {**row, "engine_hash": "x"}]),
                           U1, None)

    with pytest.raises(ValueError, match="BAD_ACK"):
        review._ack_list({}, "x")
    with pytest.raises(ValueError, match="BAD_ACK"):
        review._ack_list({}, [1])
    with pytest.raises(ValueError, match="DUP_ACK"):
        review._ack_list({}, ["a", "a"])

    qc = {"hard": ["h"], "reviewable": ["r"]}
    with pytest.raises(ValueError, match="BAD_DECISION"):
        review._validate_decision("bad", qc, [])
    with pytest.raises(ValueError, match="BAD_DECISION"):
        review._validate_decision("undone", qc, [])
    with pytest.raises(ValueError, match="HARD_FAIL"):
        review._validate_decision("accepted", qc, [])
    with pytest.raises(ValueError, match="ACK_MISMATCH"):
        review._validate_decision("accepted",
                                  {"hard": [], "reviewable": ["r"]}, [])
    with pytest.raises(ValueError, match="UNEXPECTED_ACK"):
        review._validate_decision("rejected", qc, ["x"])
    with pytest.raises(ValueError, match="UNEXPECTED_ACK"):
        review._validate_decision("deferred", qc, ["x"])
    assert review._validate_decision("deferred", qc, []) is None


def test_next_decision_bump_and_set_errors(monkeypatch):
    conn = _Conn(row=None)
    with pytest.raises(ValueError, match="STALE_STATE_VERSION"):
        review._bump_version(conn, U1, 1)
    assert review._next_decision_no(
        _Conn(row=(4,)), U1) == 5

    q = {"candidate_id": U1, "revision_id": U2,
         "expected_state_version": 0, "decision": "bad", "ack": []}
    with pytest.raises(ValueError, match="BAD_DECISION"):
        review._set(None, q)
    with pytest.raises(ValueError, match="BAD_DECISION"):
        review._set(None, {**q, "decision": "undone"})
    monkeypatch.setattr(review, "_current_qc_for_ack",
                        lambda *a: {"reviewable": [], "hard": []})
    cand = {"id": U1, "lifecycle": "retired", "current_revision_id": U2,
            "state_version": 0}
    monkeypatch.setattr(review, "_candidate_row", lambda *a: cand)
    with pytest.raises(ValueError, match="CANDIDATE_RETIRED"):
        review._set(None, {**q, "decision": "accepted"})
    cand = {**cand, "lifecycle": "active", "current_revision_id": None}
    monkeypatch.setattr(review, "_candidate_row", lambda *a: cand)
    with pytest.raises(ValueError, match="NO_ACTIVE_REVISION"):
        review._set(None, {**q, "decision": "accepted"})
    cand = {**cand, "current_revision_id": "other"}
    monkeypatch.setattr(review, "_candidate_row", lambda *a: cand)
    with pytest.raises(ValueError, match="STALE_REVISION"):
        review._set(None, {**q, "decision": "accepted"})


def test_current_qc_for_ack_fallback(monkeypatch):
    monkeypatch.setattr(review, "_current_qc",
                        lambda *a: (_ for _ in ()).throw(ValueError("x")))
    assert review._current_qc_for_ack(None, U1, None) == {
        "reviewable": [], "hard": [], "fingerprint": ""}


def test_bulk_validation_and_skip_conflict(monkeypatch):
    with pytest.raises(ValueError, match="BAD_BULK_SCOPE"):
        review._bulk(None, {})
    item = {"candidate_id": U1, "revision_id": U2,
            "expected_state_version": 0, "decision": "accepted"}
    with pytest.raises(ValueError, match="BAD_KIND"):
        review._bulk(None, {"items": [item], "kind": ""})
    with pytest.raises(ValueError, match="BAD_BULK_ITEM"):
        review._bulk(None, {"items": [1]})
    with pytest.raises(ValueError, match="BAD_DECISION"):
        review._bulk(None, {"items": [{**item, "decision": "undone"}]})

    monkeypatch.setattr(review, "_uuid", lambda v, code: v)
    monkeypatch.setattr(review, "_int", lambda v, code, **k: v)
    monkeypatch.setattr(review, "_canonical", lambda v: "{}")
    monkeypatch.setattr(review, "_candidate_row",
                        lambda *a: (_ for _ in ()).throw(
                            ValueError("STALE_REVISION")))
    out = review._bulk(None, {"items": [item]})
    assert out["counts"]["skipped"] == 1 and out["action_id"] is None
    monkeypatch.setattr(review, "_candidate_row",
                        lambda *a: (_ for _ in ()).throw(ValueError("X")))
    out = review._bulk(None, {"items": [item]})
    assert out["counts"]["conflict"] == 1
    monkeypatch.setattr(review, "_candidate_row",
                        lambda *a: {"current_revision_id": "other",
                                    "state_version": 0})
    out = review._bulk(None, {"items": [item], "scope_snapshot": []})
    assert out["results"][0]["code"] == "STALE_REVISION"
    monkeypatch.setattr(review, "_candidate_row",
                        lambda *a: {"current_revision_id": U2,
                                    "state_version": 1})
    out = review._bulk(None, {"items": [item]})
    assert out["results"][0]["code"] == "STALE_STATE_VERSION"


def test_project_action_and_undo(monkeypatch, tmp_path):
    with pytest.raises(ValueError, match="NO_PROJECT"):
        review._project_id(_Conn())

    with pytest.raises(ValueError, match="UNKNOWN_ACTION"):
        review._action(_Conn(), {"action_id": U1})
    with pytest.raises(ValueError, match="ACTION_CORRUPT"):
        review._action(_Conn(row={"before_after_json": "{"}),
                       {"action_id": U1})
    row = {"before_after_json": "{}"}
    with pytest.raises(ValueError, match="BAD_LIMIT"):
        review._action(_Conn(row=row),
                       {"action_id": U1, "limit": review._BULK_LIMIT + 1})

    q = {"action_id": U1, "expected_state_version": 0, "candidate_id": U2}
    with pytest.raises(ValueError, match="UNKNOWN_ACTION"):
        review._undo(_Conn(row=None), q)
    with pytest.raises(ValueError, match="ACTION_CORRUPT"):
        review._undo(_Conn(row={"before_after_json": "{"}), q)

    payload = {"after": [{"candidate_id": U2, "revision_id": U1,
                          "decision_no": 1}], "before": []}
    action = {"kind": "review.bulk",
              "before_after_json": json.dumps(payload)}
    cand = {"current_revision_id": U1, "state_version": 0}
    monkeypatch.setattr(review, "_candidate_row", lambda *a: cand)
    monkeypatch.setattr(review, "_current_decision",
                        lambda *a: {"id": "d1", "decision": "undone",
                                    "decision_no": 1})
    monkeypatch.setattr(review, "_insert_decision",
                        lambda *a, **k: {"id": "d2"})
    monkeypatch.setattr(review, "_bump_version", lambda *a: 1)
    result = review._undo(_Conn(row=action), q)
    assert result["previous_decision"] == "unreviewed"

    assert result["restored_decision"] == "unreviewed"

    # Ein Vorstand, der in der Historie fehlt, wird nicht erfunden.
    with pytest.raises(ValueError, match="ACTION_CORRUPT"):
        review._prior_decision(_Conn(), U2, U1, {"decision_no": 7})

    monkeypatch.setattr(review, "_current_decision", lambda *a: None)
    with pytest.raises(ValueError, match="STALE_STATE_VERSION"):
        review._undo(_Conn(row=action), q)
    cand2 = {**cand, "current_revision_id": "other"}
    monkeypatch.setattr(review, "_candidate_row", lambda *a: cand2)
    with pytest.raises(ValueError, match="STALE_REVISION"):
        review._undo(_Conn(row=action), q)


def test_handle_validation():
    with pytest.raises(ValueError, match="UNKNOWN_METHOD"):
        review.handle(None, {}, "unknown", {})
    with pytest.raises(ValueError, match="BAD_PARAMS"):
        review.handle(None, {}, "review.action", 1)
