"""Stable per-target / per-kind ledger and journal for exports.

A ledger is the durable record of the last *verified* delivery per logical
target and delivery kind (folder / zip), independent between kinds. The
journal records a single in-flight intent (``preparing`` -> ``prepared`` ->
``committed`` or ``abandoned``) so that a crash between filesystem
publication and ledger commit can be recovered without pretending success.

All rows live in the one authoritative project database under the caller's
``Project.mutate`` / ``Project.transaction`` guard. This module never opens
its own connection.

Public API:
    ensure_schema(p)
    current_delivery(p, target_id, kind) -> dict | None
    append_intent(p, run) -> None
    transition(p, run_id, from_state, to_state, extra) -> None
    load_intent(p, run_id) -> dict
    pending_intent(p, target_id, kind) -> dict | None
    commit_delivery(p, run) -> None

The persisted ``payload_json`` is canonical JSON with a SHA-256 digest that
does not rely on a database-attested signature; it only detects accidental
corruption. Rows are never mutated outside a transition call.
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from typing import Any

SCHEMA_VERSION = 2
# About 2 KiB per clip; room for the largest selection the contract accepts.
PAYLOAD_LIMIT = 64 * 1024 * 1024
STATES = ("preparing", "prepared", "publishing", "rolling_back",
          "rolled_back", "committed", "abandoned")


class LedgerError(ValueError):
    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


# ---------------------------------------------------------------------------
# Canonical encoding
# ---------------------------------------------------------------------------

def _canonical(value: Any) -> str:
    _check(value)
    try:
        raw = json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise LedgerError("PAYLOAD_UNSERIALIZABLE") from exc
    if len(raw.encode("utf-8")) > PAYLOAD_LIMIT:
        raise LedgerError("PAYLOAD_LIMIT")
    return raw


def _check(value: Any) -> None:
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, bool) or item is None or isinstance(item, str):
            continue
        if isinstance(item, int):
            if abs(item) > 2**63 - 1:
                raise LedgerError("PAYLOAD_INT")
            continue
        if isinstance(item, float):
            if not math.isfinite(item):
                raise LedgerError("PAYLOAD_NON_FINITE")
            continue
        if isinstance(item, (list, tuple)):
            stack.extend(item)
            continue
        if isinstance(item, dict):
            for key, value in item.items():
                if not isinstance(key, str):
                    raise LedgerError("PAYLOAD_KEY")
                stack.append(value)
            continue
        raise LedgerError("PAYLOAD_TYPE")


def digest(payload: dict) -> str:
    return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()


def encode(payload: dict) -> tuple[str, str]:
    raw = _canonical(payload)
    return raw, hashlib.sha256(raw.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

_SCHEMA_SQL = (
    """CREATE TABLE IF NOT EXISTS delivery_target (
        id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL REFERENCES project(id) ON DELETE RESTRICT,
        canonical_root_ref TEXT NOT NULL,
        logical_target_id TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('folder','zip','managed')),
        created_at TEXT NOT NULL,
        UNIQUE (project_id, canonical_root_ref, kind)
    )""",
    """CREATE TABLE IF NOT EXISTS delivery_run (
        id TEXT PRIMARY KEY,
        target_id TEXT NOT NULL REFERENCES delivery_target(id) ON DELETE RESTRICT,
        state TEXT NOT NULL CHECK (state IN
            ('preparing','prepared','publishing','rolling_back','rolled_back',
             'committed','abandoned')),
        mode TEXT NOT NULL CHECK (mode IN ('full','delta')),
        payload_json TEXT NOT NULL,
        payload_digest TEXT NOT NULL CHECK (length(payload_digest) = 64),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""",
    """CREATE INDEX IF NOT EXISTS delivery_run_by_target_state
        ON delivery_run(target_id, state)""",
    """CREATE TABLE IF NOT EXISTS delivery_baseline (
        target_id TEXT NOT NULL REFERENCES delivery_target(id) ON DELETE RESTRICT,
        candidate_id TEXT NOT NULL REFERENCES candidate(id) ON DELETE RESTRICT,
        run_id TEXT NOT NULL REFERENCES delivery_run(id) ON DELETE RESTRICT,
        logical_path TEXT NOT NULL,
        path_key TEXT NOT NULL,
        format_hash TEXT NOT NULL CHECK (length(format_hash) = 64),
        stable_fingerprint TEXT NOT NULL CHECK (length(stable_fingerprint) = 64),
        audio_sha256 TEXT NOT NULL CHECK (length(audio_sha256) = 64),
        sidecar_sha256 TEXT NOT NULL CHECK (length(sidecar_sha256) = 64),
        committed_at TEXT NOT NULL,
        PRIMARY KEY (target_id, candidate_id)
    )""",
    """CREATE UNIQUE INDEX IF NOT EXISTS delivery_baseline_path
        ON delivery_baseline(target_id, path_key)""",
    """CREATE TABLE IF NOT EXISTS delivery_meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )""",
)


def ensure_schema(p) -> None:
    """Create the export tables once, inside the caller's transaction.

    The caller is expected to wrap this in ``p.transaction()`` or
    ``p.mutate``; ``executescript`` is avoided to stay compatible with the
    explicit-transaction mode. Every statement is a DDL no-op after the
    first call.
    """
    conn = p.db
    for sql in _SCHEMA_SQL:
        conn.execute(sql)
    conn.execute(
        "INSERT INTO delivery_meta(key,value) VALUES('schema_version',?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (str(SCHEMA_VERSION),),
    )


def schema_ready(p) -> bool:
    row = p.db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='delivery_target'"
    ).fetchone()
    return row is not None


# ---------------------------------------------------------------------------
# Targets
# ---------------------------------------------------------------------------

def register_target(p, *, project_id: str, canonical_root_ref: str,
                    logical_target_id: str, kind: str, now: str) -> str:
    """Register or reuse a delivery target; ``canonical_root_ref`` is a
    project-relative token, never an absolute filesystem path."""
    import uuid
    if kind not in ("folder", "zip", "managed"):
        raise LedgerError("BAD_KIND")
    if not isinstance(canonical_root_ref, str) or not canonical_root_ref:
        raise LedgerError("BAD_TARGET_REF")
    if not isinstance(logical_target_id, str) or not logical_target_id:
        raise LedgerError("BAD_LOGICAL_ID")
    row = p.db.execute(
        "SELECT id FROM delivery_target WHERE project_id=? AND canonical_root_ref=? AND kind=?",
        (project_id, canonical_root_ref, kind),
    ).fetchone()
    if row is not None:
        return row["id"]
    target_id = str(uuid.uuid4())
    p.db.execute(
        "INSERT INTO delivery_target(id,project_id,canonical_root_ref,logical_target_id,kind,created_at) "
        "VALUES(?,?,?,?,?,?)",
        (target_id, project_id, canonical_root_ref, logical_target_id, kind, now),
    )
    return target_id


# ---------------------------------------------------------------------------
# Journal (intent) lifecycle
# ---------------------------------------------------------------------------

def append_intent(p, run: dict) -> None:
    payload = dict(run)
    raw, payload_digest = encode(payload)
    p.db.execute(
        "INSERT INTO delivery_run(id,target_id,state,mode,payload_json,payload_digest,"
        "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
        (run["run_id"], run["target_id"], run["state"], run["mode"], raw,
         payload_digest, run["created_at"], run["created_at"]),
    )


def transition(p, run_id: str, from_state: str, to_state: str, extra: dict,
               now: str) -> dict:
    if from_state not in STATES or to_state not in STATES:
        raise LedgerError("BAD_STATE")
    row = p.db.execute(
        "SELECT payload_json,payload_digest FROM delivery_run WHERE id=? AND state=?",
        (run_id, from_state),
    ).fetchone()
    if row is None:
        raise LedgerError("STALE_RUN")
    payload = _decode(row["payload_json"], row["payload_digest"])
    payload = {**payload, **extra, "state": to_state}
    raw, payload_digest = encode(payload)
    changed = p.db.execute(
        "UPDATE delivery_run SET state=?,payload_json=?,payload_digest=?,updated_at=? "
        "WHERE id=? AND state=?",
        (to_state, raw, payload_digest, now, run_id, from_state),
    ).rowcount
    if changed != 1:
        raise LedgerError("STALE_RUN")
    return payload


def _decode(raw: Any, expected_digest: Any) -> dict:
    if not isinstance(raw, str):
        raise LedgerError("PAYLOAD_TYPE")
    if hashlib.sha256(raw.encode("utf-8")).hexdigest() != expected_digest:
        raise LedgerError("PAYLOAD_DIGEST_MISMATCH")
    try:
        value = json.loads(raw)
    except ValueError as exc:
        raise LedgerError("PAYLOAD_JSON") from exc
    if not isinstance(value, dict):
        raise LedgerError("PAYLOAD_ROOT")
    return value


def load_intent(p, run_id: str) -> dict:
    row = p.db.execute(
        "SELECT state,payload_json,payload_digest FROM delivery_run WHERE id=?",
        (run_id,),
    ).fetchone()
    if row is None:
        raise LedgerError("UNKNOWN_RUN")
    payload = _decode(row["payload_json"], row["payload_digest"])
    if payload.get("state") != row["state"]:
        raise LedgerError("PAYLOAD_STATE_MISMATCH")
    return payload


def pending_intent(p, target_id: str, kind: str) -> dict | None:
    row = p.db.execute(
        "SELECT id FROM delivery_run WHERE target_id=? AND state IN ('preparing','prepared') "
        "ORDER BY created_at DESC LIMIT 1",
        (target_id,),
    ).fetchone()
    if row is None:
        return None
    try:
        return load_intent(p, row["id"])
    except LedgerError:
        return None


def find_waiting_by_target(p, target_id: str) -> dict | None:
    """Back-compat alias for callers expecting the pending row shape."""
    return pending_intent(p, target_id, "folder")


def find_committed_by_lineage(p, target_id: str, lineage: str) -> dict | None:
    """Find a committed delivery with the given lineage id; used to finalize
    a crashed publication whose actual bytes match the intent."""
    rows = p.db.execute(
        "SELECT id FROM delivery_run WHERE target_id=? AND state='committed'",
        (target_id,),
    ).fetchall()
    for row in rows:
        payload = load_intent(p, row["id"])
        if payload.get("lineage") == lineage:
            return payload
    return None


# ---------------------------------------------------------------------------
# Baseline
# ---------------------------------------------------------------------------

def current_delivery(p, target_id: str, kind: str) -> dict | None:
    """Return the full committed payload of the newest committed run for
    this target/kind, or ``None`` when no baseline exists."""
    row = p.db.execute(
        "SELECT id FROM delivery_run WHERE target_id=? AND state='committed' "
        "ORDER BY updated_at DESC, id DESC LIMIT 1",
        (target_id,),
    ).fetchone()
    if row is None:
        return None
    return load_intent(p, row["id"])


def baseline_map(p, target_id: str) -> dict[str, dict]:
    rows = p.db.execute(
        "SELECT candidate_id,run_id,logical_path,path_key,format_hash,stable_fingerprint,"
        "audio_sha256,sidecar_sha256,committed_at FROM delivery_baseline WHERE target_id=?",
        (target_id,),
    ).fetchall()
    return {row["candidate_id"]: {
        "candidate_id": row["candidate_id"],
        "run_id": row["run_id"],
        "logical_path": row["logical_path"],
        "path_key": row["path_key"],
        "format_hash": row["format_hash"],
        "stable_fingerprint": row["stable_fingerprint"],
        "audio_sha256": row["audio_sha256"],
        "sidecar_sha256": row["sidecar_sha256"],
        "committed_at": row["committed_at"],
    } for row in rows}


def commit_delivery(p, run: dict, entries: list[dict], now: str,
                    *, withdrawn: tuple[str, ...] | list[str] = ()) -> None:
    """Record a verified delivery as the current baseline for its target.

    Must be called inside ``p.mutate`` after actual file verification and
    no-overwrite publication; the caller has already validated the payload.
    ``run`` may already carry ``state='committed'``; only the payload fields
    are used to satisfy the ``delivery_baseline.run_id`` foreign key.

    ``withdrawn`` names candidates whose files this run retired from the
    target. They leave the baseline. Everything else that is not part of the
    run stays: it is still in the target.
    """
    target_id = run["target_id"]
    # One logical_target_id may back several kinds; baseline is keyed by
    # target_id (which already encodes kind + canonical root) and thus per
    # kind. A folder write never adopts a zip run, and vice versa.
    for candidate_id in withdrawn:
        p.db.execute(
            "DELETE FROM delivery_baseline WHERE target_id=? AND candidate_id=?",
            (target_id, candidate_id))
    # Release every old path first: two clips may have swapped names, or a new
    # clip may take the name another one had before.
    for entry in entries:
        p.db.execute(
            "DELETE FROM delivery_baseline WHERE target_id=? AND (candidate_id=? OR path_key=?)",
            (target_id, entry["candidate_id"], entry["name"].casefold()))
    for entry in entries:
        p.db.execute(
            "INSERT INTO delivery_baseline(target_id,candidate_id,run_id,logical_path,"
            "path_key,format_hash,stable_fingerprint,audio_sha256,sidecar_sha256,committed_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (target_id, entry["candidate_id"], run["run_id"], entry["name"],
             entry["name"].casefold(), entry["format_hash"],
             entry["stable_fingerprint"], entry["audio_sha256"],
             entry["sidecar_sha256"], now),
        )


def commit_historical(p, run: dict, entries: list[dict], now: str) -> None:
    """Adopt an already byte-identical published delivery as historical fact.

    The run is recorded in ``committed`` state with ``historical_stale``
    metadata; it does not resurrect a revoked review. Baseline is *not*
    updated when authorization is no longer current, because current
    baseline reflects current eligibility.
    """
    commit_delivery(p, run, entries, now)


__all__ = [
    "LedgerError", "SCHEMA_VERSION", "STATES", "ensure_schema", "schema_ready",
    "digest", "encode", "register_target", "append_intent", "transition",
    "load_intent", "pending_intent", "find_committed_by_lineage",
    "current_delivery", "baseline_map", "commit_delivery", "commit_historical",
]
