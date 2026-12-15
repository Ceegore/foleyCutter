"""Review-Service (P1d/P6a): Entscheidungen, Bulk und Undo.

Die Review-Entscheidung ist historisch append-only. Der aktive Stand eines
Kandidaten ist die neueste ``review_decision``-Zeile mit ``decision_no`` fuer
die *aktuelle* Revision. ``review.set`` prueft strikt:

* erwartete Candidate-State-Version (CAS),
* Ziel ist die aktuelle Revision des Kandidaten,
* gebundener aktueller QC-Satz (ein Satz je Revision+Format+Artefakt),
* exakte Warnungsbestaetigung, keine Hard-Fails,
* Audit-Snapshot und ``batch_action`` in derselben Transaktion.

Methoden: ``review.set``, ``review.bulk``, ``review.undo``, ``review.action``.

Oeffentliche API::

    METHODS = ('review.set', 'review.bulk', 'review.undo', 'review.action')
    handle(p, tools, method, q) -> dict

Der Store uebernimmt Transaktion und Mutation-Receipt; dieses Modul
liefert nur reine DB-Logik.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import uuid
from typing import Any, Iterable, Mapping, Optional

from .store import CLOCK, Project, StoreError

METHODS = ("review.set", "review.bulk", "review.undo", "review.action")

_UUID4 = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
)
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_DECISIONS = ("accepted", "rejected", "deferred", "undone")
_QC_SEVERITY_ORDER = {"hard": 0, "review": 1, "info": 2, "not_checked": 3}
_BULK_LIMIT = 200


# ---------------------------------------------------------------------------
# Kanonisation
# ---------------------------------------------------------------------------

def _canonical(value: Any) -> str:
    def _check(v: Any) -> None:
        if isinstance(v, bool) or v is None or isinstance(v, str):
            return
        if isinstance(v, int):
            if abs(v) > 2**63 - 1:
                raise ValueError("PAYLOAD_INT_RANGE")
            return
        if isinstance(v, float):
            if not math.isfinite(v):
                raise ValueError("PAYLOAD_NON_FINITE")
            return
        if isinstance(v, list):
            for i in v:
                _check(i)
            return
        if isinstance(v, dict):
            for k, val in v.items():
                if not isinstance(k, str):
                    raise ValueError("PAYLOAD_KEY")
                _check(val)
            return
        raise ValueError("PAYLOAD_TYPE")

    _check(value)
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def _hash(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _uuid(value: Any, code: str) -> str:
    if not isinstance(value, str) or not _UUID4.match(value):
        raise ValueError(code)
    return value


def _int(value: Any, code: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(code)
    return value


def _findings(fields: Iterable[Any]) -> list[str]:
    out = []
    for f in fields or ():
        if isinstance(f, str):
            out.append(f)
        elif isinstance(f, Mapping) and isinstance(f.get("code"), str):
            out.append(f["code"])
        else:
            raise ValueError("BAD_QC_FIELD")
    return out


# ---------------------------------------------------------------------------
# Interne Helfer: Kandidat, QC, Entscheidung
# ---------------------------------------------------------------------------

def _candidate_row(conn, candidate_id: str):
    row = conn.execute(
        "SELECT id, assignment_id, current_revision_id, lifecycle, state_version "
        "FROM candidate WHERE id=?",
        (candidate_id,),
    ).fetchone()
    if row is None:
        raise ValueError("UNKNOWN_CANDIDATE")
    return row


def _revision_row(conn, candidate_id: str, revision_id: str):
    row = conn.execute(
        "SELECT id, candidate_id, track_id, start_frame, end_frame_exclusive "
        "FROM revision WHERE id=? AND candidate_id=?",
        (revision_id, candidate_id),
    ).fetchone()
    if row is None:
        raise ValueError("UNKNOWN_REVISION")
    return row


def _qc_sets(conn, revision_id: str) -> list:
    """Aktuelle QC-Saetze der konkreten Revision/Ausgabe.

    Ein "Satz" umfasst alle ``qc_result``-Zeilen mit demselben
    ``(profile_hash, engine_hash, checked_at)``. Es darf hoechstens einen
    solchen Satz je ``format_fingerprint`` (ueber ``artifact``) geben; bei
    mehreren Ausgaben waehlt der Aufrufer die konkrete ``artifact_id``.
    """
    return conn.execute(
        "SELECT q.id, q.artifact_id, q.stage, q.profile_hash, q.engine_hash, "
        "q.severity, q.code, q.checked_at, a.format_fingerprint "
        "FROM qc_result q LEFT JOIN artifact a ON a.id=q.artifact_id "
        "WHERE q.revision_id=? ORDER BY q.checked_at DESC, q.stage, q.code",
        (revision_id,),
    ).fetchall()


def _current_qc(conn, revision_id: str, artifact_id: Optional[str]) -> dict:
    rows = _qc_sets(conn, revision_id)
    if not rows:
        raise ValueError("QC_MISSING")
    if artifact_id is not None:
        rows = [r for r in rows if r["artifact_id"] == artifact_id]
        if not rows:
            raise ValueError("QC_MISSING")
    latest_stamp = rows[0]["checked_at"]
    rows = [r for r in rows if r["checked_at"] == latest_stamp]
    profile = rows[0]["profile_hash"]
    engine = rows[0]["engine_hash"]
    fmt = rows[0]["format_fingerprint"]
    for r in rows:
        if r["profile_hash"] != profile or r["engine_hash"] != engine or r["format_fingerprint"] != fmt:
            raise ValueError("QC_MIXED_SET")
    hard = sorted({r["code"] for r in rows if r["severity"] == "hard"})
    reviewable = sorted({r["code"] for r in rows if r["severity"] == "review"})
    info = sorted({r["code"] for r in rows if r["severity"] in ("info", "not_checked")})
    fingerprint = _hash({
        "revision": revision_id,
        "artifact_id": artifact_id,
        "profile": profile,
        "engine": engine,
        "format": fmt,
        "checked_at": latest_stamp,
        "codes": sorted([r["severity"], r["code"]] for r in rows),
    })
    return {
        "revision_id": revision_id,
        "artifact_id": artifact_id,
        "profile_hash": profile,
        "engine_hash": engine,
        "format_fingerprint": fmt,
        "checked_at": latest_stamp,
        "hard": hard,
        "reviewable": reviewable,
        "info": info,
        "fingerprint": fingerprint,
    }


def _current_decision(conn, candidate_id: str, revision_id: str):
    return conn.execute(
        "SELECT id, decision, decision_no, acknowledged_warning_ids_json "
        "FROM review_decision WHERE candidate_id=? AND revision_id=? "
        "ORDER BY decision_no DESC LIMIT 1",
        (candidate_id, revision_id),
    ).fetchone()


def _ack_list(qc: dict, ack: Iterable[Any]) -> list[str]:
    if not isinstance(ack, (list, tuple)):
        raise ValueError("BAD_ACK")
    ids = [a for a in ack if isinstance(a, str)]
    if len(ids) != len(list(ack)):
        raise ValueError("BAD_ACK")
    if len(set(ids)) != len(ids):
        raise ValueError("DUP_ACK")
    return ids


def _validate_decision(decision: str, qc: dict, ack: list[str]) -> None:
    if decision not in _DECISIONS:
        raise ValueError("BAD_DECISION")
    if decision == "undone":
        raise ValueError("BAD_DECISION")
    if decision == "accepted":
        if qc["hard"]:
            raise ValueError("HARD_FAIL")
        if set(ack) != set(qc["reviewable"]):
            raise ValueError("ACK_MISMATCH")
    elif decision == "rejected":
        if ack:
            raise ValueError("UNEXPECTED_ACK")
        if set(ack) & set(qc["hard"]):
            raise ValueError("UNEXPECTED_ACK")
    elif decision == "deferred":
        # Deferred darf nur bestehende Warnungen ausdruecklich verschieben,
        # aber keinesfalls als akzeptiert gelten. Ack ist nicht Pflicht.
        if not set(ack) <= set(qc["reviewable"]):
            raise ValueError("UNEXPECTED_ACK")


def _next_decision_no(conn, candidate_id: str) -> int:
    row = conn.execute(
        "SELECT COALESCE(MAX(decision_no),0) FROM review_decision WHERE candidate_id=?",
        (candidate_id,),
    ).fetchone()
    return int(row[0]) + 1


def _insert_decision(conn, candidate_id: str, revision_id: str, decision: str,
                     ack: list[str], *, batch_action_id: Optional[str],
                     undo_for: Optional[str]) -> dict:
    no = _next_decision_no(conn, candidate_id)
    did = str(uuid.uuid4())
    conn.execute(
        "INSERT INTO review_decision(id,candidate_id,revision_id,decision_no,"
        "decision,acknowledged_warning_ids_json,batch_action_id,batch_action_undo_for,"
        "created_at) VALUES(?,?,?,?,?,?,?,?,?)",
        (did, candidate_id, revision_id, no, decision,
         _canonical(sorted(ack)), batch_action_id, undo_for, CLOCK()),
    )
    return {
        "decision_id": did,
        "decision_no": no,
        "decision": decision,
        "revision_id": revision_id,
        "candidate_id": candidate_id,
        "ack": sorted(ack),
    }


def _bump_version(conn, candidate_id: str, expected: int) -> int:
    cur = conn.execute(
        "SELECT state_version FROM candidate WHERE id=?", (candidate_id,)
    ).fetchone()
    if cur is None or cur[0] != expected:
        raise ValueError("STALE_STATE_VERSION")
    conn.execute(
        "UPDATE candidate SET state_version=state_version+1 WHERE id=?",
        (candidate_id,),
    )
    return expected + 1


# ---------------------------------------------------------------------------
# review.set
# ---------------------------------------------------------------------------

def _set(conn, q: Mapping[str, Any]) -> dict:
    cid = _uuid(q.get("candidate_id"), "BAD_CANDIDATE")
    rid = _uuid(q.get("revision_id"), "BAD_REVISION")
    expected = _int(q.get("expected_state_version"), "BAD_VERSION")
    decision = q.get("decision")
    if not isinstance(decision, str) or decision not in _DECISIONS:
        raise ValueError("BAD_DECISION")
    if decision == "undone":
        raise ValueError("BAD_DECISION")
    ack = _ack_list(_current_qc_for_ack(conn, rid, None), q.get("ack") or [])

    cand = _candidate_row(conn, cid)
    if cand["lifecycle"] != "active":
        raise ValueError("CANDIDATE_RETIRED")
    if cand["current_revision_id"] != rid:
        # Auch neueste Entscheidung auf alt-falscher Revision darf den
        # Aktivstatus nicht still veraendern.
        if cand["current_revision_id"] is None:
            raise ValueError("NO_ACTIVE_REVISION")
        raise ValueError("STALE_REVISION")
    if cand["state_version"] != expected:
        raise ValueError("STALE_STATE_VERSION")
    _revision_row(conn, cid, rid)

    artifact_row = conn.execute(
        "SELECT id FROM artifact WHERE owner_type='revision' AND owner_id=? "
        "AND artifact_role='pcm_master' AND state='published'",
        (rid,),
    ).fetchone()
    artifact_id = artifact_row["id"] if artifact_row else None
    qc = _current_qc(conn, rid, artifact_id)
    ack = _ack_list(qc, q.get("ack") or [])
    _validate_decision(decision, qc, ack)

    result = _insert_decision(conn, cid, rid, decision, ack,
                              batch_action_id=None, undo_for=None)
    new_version = _bump_version(conn, cid, expected)
    result.update({
        "state_version": new_version,
        "qc_hash": qc["fingerprint"],
        "hard_ids": qc["hard"],
        "reviewable_ids": qc["reviewable"],
    })
    return result


def _current_qc_for_ack(conn, revision_id: str, artifact_id: Optional[str]) -> dict:
    # Vorab-Lookup nur zur fruehen Akzeptanzpruefung; eigentliche Validierung
    # folgt nach Candidate-/Rev-CAS-Check.
    try:
        return _current_qc(conn, revision_id, artifact_id)
    except ValueError:
        return {"reviewable": [], "hard": [], "fingerprint": ""}


# ---------------------------------------------------------------------------
# review.bulk
# ---------------------------------------------------------------------------

def _bulk(conn, q: Mapping[str, Any]) -> dict:
    items = q.get("items")
    if not isinstance(items, list) or not items or len(items) > _BULK_LIMIT:
        raise ValueError("BAD_BULK_SCOPE")
    action_id = str(uuid.uuid4())
    kind = q.get("kind", "review.bulk")
    if not isinstance(kind, str) or not kind or len(kind) > 64:
        raise ValueError("BAD_KIND")
    snapshot = q.get("scope_snapshot")
    if snapshot is None:
        snapshot = []
    scope_snapshot_json = _canonical(snapshot)
    before: list[dict] = []
    after: list[dict] = []

    results: list[dict] = []
    applied = skipped = conflict = 0
    applied_ids: list[dict] = []

    for raw in items:
        if not isinstance(raw, Mapping):
            raise ValueError("BAD_BULK_ITEM")
        cid = _uuid(raw.get("candidate_id"), "BAD_CANDIDATE")
        rid = _uuid(raw.get("revision_id"), "BAD_REVISION")
        expected = _int(raw.get("expected_state_version"), "BAD_VERSION")
        decision = raw.get("decision")
        if not isinstance(decision, str) or decision not in _DECISIONS or decision == "undone":
            raise ValueError("BAD_DECISION")
        try:
            cand = _candidate_row(conn, cid)
            if cand["current_revision_id"] != rid:
                raise ValueError("STALE_REVISION")
            if cand["state_version"] != expected:
                raise ValueError("STALE_STATE_VERSION")
            artifact_row = conn.execute(
                "SELECT id FROM artifact WHERE owner_type='revision' AND owner_id=? "
                "AND artifact_role='pcm_master' AND state='published'",
                (rid,),
            ).fetchone()
            artifact_id = artifact_row["id"] if artifact_row else None
            qc = _current_qc(conn, rid, artifact_id)
            ack = _ack_list(qc, raw.get("ack") or [])
            _validate_decision(decision, qc, ack)
        except (ValueError, StoreError) as exc:
            code = getattr(exc, "code", None) or str(exc) or "INVALID"
            results.append({
                "candidate_id": cid,
                "revision_id": rid,
                "status": "skipped" if code in ("STALE_REVISION", "STALE_STATE_VERSION") else "conflict",
                "code": code,
            })
            if code in ("STALE_REVISION", "STALE_STATE_VERSION"):
                skipped += 1
            else:
                conflict += 1
            continue
        prev = _current_decision(conn, cid, rid)
        before.append({
            "candidate_id": cid,
            "revision_id": rid,
            "decision": prev["decision"] if prev else "unreviewed",
            "decision_no": prev["decision_no"] if prev else 0,
            "state_version": expected,
        })
        result = _insert_decision(conn, cid, rid, decision, ack,
                                  batch_action_id=action_id, undo_for=None)
        new_version = _bump_version(conn, cid, expected)
        result.update({"state_version": new_version, "status": "applied"})
        after.append({
            "candidate_id": cid,
            "revision_id": rid,
            "decision": decision,
            "decision_no": result["decision_no"],
            "state_version": new_version,
        })
        applied_ids.append({
            "candidate_id": cid,
            "revision_id": rid,
            "decision_id": result["decision_id"],
        })
        results.append(result)
        applied += 1

    if applied:
        conn.execute(
            "INSERT INTO batch_action(id,project_id,kind,scope_snapshot_json,"
            "before_after_json,created_at) VALUES(?,?,?,?,?,?)",
            (action_id, _project_id(conn), kind, scope_snapshot_json,
             _canonical({"before": before, "after": after}), CLOCK()),
        )
    return {
        "action_id": action_id if applied else None,
        "results": results,
        "counts": {
            "applied": applied,
            "skipped": skipped,
            "conflict": conflict,
            "total": len(items),
        },
        "applied_ids": applied_ids,
    }


def _project_id(conn) -> str:
    row = conn.execute("SELECT id FROM project LIMIT 1").fetchone()
    if row is None:
        raise ValueError("NO_PROJECT")
    return row["id"]


# ---------------------------------------------------------------------------
# review.undo
# ---------------------------------------------------------------------------

def _undo(conn, q: Mapping[str, Any]) -> dict:
    action_id = _uuid(q.get("action_id"), "BAD_ACTION")
    expected = _int(q.get("expected_state_version"), "BAD_VERSION")
    cid = _uuid(q.get("candidate_id"), "BAD_CANDIDATE")

    action = conn.execute(
        "SELECT kind, before_after_json FROM batch_action WHERE id=?",
        (action_id,),
    ).fetchone()
    if action is None:
        raise ValueError("UNKNOWN_ACTION")
    try:
        payload = json.loads(action["before_after_json"])
    except ValueError as exc:
        raise ValueError("ACTION_CORRUPT") from exc
    after = payload.get("after") or []
    target = next((a for a in after if a.get("candidate_id") == cid), None)
    if target is None:
        raise ValueError("ACTION_NOT_FOR_CANDIDATE")

    cand = _candidate_row(conn, cid)
    if cand["current_revision_id"] != target.get("revision_id"):
        raise ValueError("STALE_REVISION")
    if cand["state_version"] != expected:
        raise ValueError("STALE_STATE_VERSION")

    prev = _current_decision(conn, cid, target["revision_id"])
    if prev is None or prev["decision_no"] != target.get("decision_no"):
        raise ValueError("STALE_STATE_VERSION")

    # Undo als kompensierende Entscheidung fuer dieselbe Revision. Der
    # vorherige Decision-No bleibt als Historie erhalten. Reaktiviert wird
    # keine fruehere Annahme, sondern 'undone' als explizite Korrektur.
    before = payload.get("before") or []
    prior = next((b for b in before if b.get("candidate_id") == cid), None)
    undo_for = prev["id"]
    marker = _insert_decision(conn, cid, target["revision_id"], "undone", [],
                              batch_action_id=action_id, undo_for=undo_for)
    new_version = _bump_version(conn, cid, expected)
    # "undone" ist ein Historienmarker, aber keine gueltige Vor-Entscheidung
    # im RPC-Ergebnis (der Vertrag kennt dort nur unreviewed). Nach aussen
    # entspricht eine zurueckgenommene Entscheidung wieder "unreviewed".
    previous_decision = prev["decision"]
    if previous_decision == "undone":
        previous_decision = "unreviewed"
    prior_before = prior["decision"] if prior else "unreviewed"
    if prior_before == "undone":
        prior_before = "unreviewed"
    marker.update({
        "state_version": new_version,
        "previous_decision": previous_decision,
        "previous_decision_no": prev["decision_no"],
        "prior_before_decision": prior_before,
    })
    return marker


# ---------------------------------------------------------------------------
# review.action (Batch-Audit-Lookup)
# ---------------------------------------------------------------------------

def _action(conn, q: Mapping[str, Any]) -> dict:
    action_id = _uuid(q.get("action_id"), "BAD_ACTION")
    row = conn.execute(
        "SELECT id, kind, scope_snapshot_json, before_after_json, created_at "
        "FROM batch_action WHERE id=?",
        (action_id,),
    ).fetchone()
    if row is None:
        raise ValueError("UNKNOWN_ACTION")
    try:
        payload = json.loads(row["before_after_json"])
    except ValueError as exc:
        raise ValueError("ACTION_CORRUPT") from exc
    offset = _int(q.get("offset", 0), "BAD_OFFSET")
    limit = _int(q.get("limit", 50), "BAD_LIMIT")
    if limit > _BULK_LIMIT:
        raise ValueError("BAD_LIMIT")
    after = payload.get("after") or []
    page = after[offset:offset + limit]
    return {
        "action_id": action_id,
        "kind": row["kind"],
        "created_at": row["created_at"],
        "scope": _canonical(payload.get("before") or []),
        "items": page,
        "total": len(after),
        "before_total": len(payload.get("before") or []),
        "next_offset": offset + len(page) if offset + len(page) < len(after) else None,
    }


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

_HANDLERS = {
    "review.set": _set,
    "review.bulk": _bulk,
    "review.undo": _undo,
    "review.action": _action,
}


def handle(p: Project, tools: Mapping[str, str], method: str, q: Mapping[str, Any]) -> dict:
    if method not in _HANDLERS:
        raise ValueError("UNKNOWN_METHOD")
    if not isinstance(q, Mapping):
        raise ValueError("BAD_PARAMS")
    if method == "review.set":
        token = q.get("mutation_token")
        # mutation_token ist bereits Teil des Store-Receipts; aus
        # fachlichem Parameterhash entfernen, damit Receipts nicht an das
        # Token selbst gebunden werden.
        params = {k: v for k, v in q.items() if k != "mutation_token"}
        fn = lambda: _HANDLERS[method](p.db, params)  # noqa: E731
        return p.mutate(method, token if isinstance(token, str) else "", params, fn)
    if method in ("review.bulk", "review.undo"):
        token = q.get("mutation_token")
        params = {k: v for k, v in q.items() if k != "mutation_token"}
        fn = lambda: _HANDLERS[method](p.db, params)  # noqa: E731
        return p.mutate(method, token if isinstance(token, str) else "", params, fn)
    # review.action ist lesend.
    with p.transaction() as conn:
        return _HANDLERS[method](conn, q)


__all__ = ["METHODS", "handle"]
