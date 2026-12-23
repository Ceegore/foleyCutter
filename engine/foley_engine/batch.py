"""Batch-Orchestrierung fuer P4 (Analyse -> Proposal-Erzeugung).

Der Controller treibt :func:`tick` periodisch. ``tick`` startet Analyse-
Worker (max 2), pollt Pipes ohne Blockade und erzeugt pro geticktem
Analyse-Ergebnis eine oder mehrere Revisions-Proposals im nächsten Tick
via :func:`foley_engine.cuts.cut`. Der Controller wird **nie** durch eine
Analyse blockiert.

API (strikt):

    METHODS = ("batch.create","batch.start","batch.pause","batch.resume",
               "batch.cancel","batch.retry","batch.status","batch.list")
    handle(p, tools, method, q) -> dict
    tick(p, tools) -> dict          (Controller-Thread, kein Sleep)
    shutdown(p) -> None             (beim Schliessen aufrufen)

Mutationen sind via ``p.mutate`` idempotent. Worker-Leases laufen ueber die
``job``/``job_attempt``-Tabellen; spaete Worker-Ergebnisse nach Cancel/Retry
werden verworfen. Retry-Strategie:

* transient IO/Lock (Retry-Code ``TRANSIENT``): max 2 Versuche gesamt;
* OOM (``OOM_RETRY``): genau ein Versuch mit kleinerer Einheit (halber
  Chunk = nur Analyse, kein Render in diesem Lauf);
* permanent: keine automatische Wiederholung.

Kein automatischer ML-Lauf.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import time
import traceback
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from . import cuts as _cuts
from . import recovery as _recovery
from . import rendering as _rendering
from .lib import contracts as _lib_contracts
from . import scheduler as _sched
from . import workers as _workers
from .lib import media as _lib_media

METHODS = (
    "batch.create", "batch.start", "batch.pause", "batch.resume",
    "batch.cancel", "batch.retry", "batch.status", "batch.list",
)

_PROFILES = ("general", "event", "impulse", "texture")
_VALID_BATCH_STATES = (
    "draft", "queued", "running", "paused", "pausing", "cancelling",
    "completed", "completed_with_issues", "cancelled", "interrupted",
)
_TERMINAL_STATES = ("completed", "completed_with_issues", "cancelled",
                    "interrupted")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_UUID4 = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
)

# Worker-Timeout pro Analyse (Sekunden). Segment.analyze prueft bis zu 900 s
# Material; wir geben dem Worker den Faktor 4 + Reserve, damit langsame
# Rechner zu keinem falschen Timeout fuehren.
ANALYSIS_TIMEOUT = 1800
# Grace-Zeit fuer Cancel (§7.3): 5 s, dann Prozessbaum beenden.
CANCEL_GRACE_SECONDS = 5.0
# Maximal gleichzeitig aktive Analyse-Worker.
MAX_ACTIVE_WORKERS = 2
# Poll-Budget pro Tick (Sekunden) fuer Pipe-Read; kein Sleep im Controller.
POLL_BUDGET = 0.0
# Hoechstzahl an Kandidaten-IDs in einer ``batch.status``-Antwort insgesamt.
_STATUS_ID_BUDGET = 4000
# Obergrenze Items pro Tick, damit der Controller nicht monopolisiert wird.
TICK_ITEM_BUDGET = 8
# So lange darf ein Item auf Speicher/Platz warten, den nur der Rechner (nicht
# ein eigener Job) freigeben kann. Danach schlaegt es mit dem Admission-Code
# fehl, statt den Stapel unbegrenzt in "running" zu halten.
ADMISSION_STARVATION_SECONDS = 60.0


def _clock() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _canonical_hash(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def _loads(value: Any) -> Any:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("DB_JSON_INVALID")
    try:
        return json.loads(value)
    except ValueError as exc:
        raise ValueError("DB_JSON_INVALID") from exc


def _uid() -> str:
    return str(uuid.uuid4())


# ---------------------------------------------------------------------------
# Runtime-State pro Projekt (nicht persistiert; bei Shutdown/Recovery Resets)
# ---------------------------------------------------------------------------

@dataclass
class _ActiveJob:
    job_id: str
    attempt_uuid: str
    attempt_id: str
    batch_item_id: str
    batch_id: str
    assignment_id: str
    track_id: str
    profile: str
    volume: str
    ram_bytes: int
    disk_bytes: int
    started_at: float
    proc: Any
    conn: Any
    payload: dict[str, Any]
    phase: str = "running"  # running | stopping
    kind: str = "analysis"  # analysis | render (disk release semantics)


@dataclass
class _WarmWorker:
    """Ein warmer, isolierter spawn-Worker mit Duplex-Pipe.

    ``task`` ist der aktuell laufende Analyse-Job (oder ``None`` im Idle).
    Der Prozess bleibt nach Abschluss einer Aufgabe am Leben und wird fuer
    die naechste Aufgabe wiederverwendet, bis er recycelt oder beendet wird.
    """
    proc: Any
    conn: Any
    project_root: str
    jobs_done: int = 0
    max_jobs: int = 24
    ready: bool = False
    task: Optional[_ActiveJob] = None
    dead: bool = False


@dataclass
class _BatchRuntime:
    active: dict[str, _ActiveJob] = field(default_factory=dict)
    cancel_deadline: dict[str, float] = field(default_factory=dict)
    render_pending: list[str] = field(default_factory=list)
    # Jobs, deren Admission (Analyse) dauerhaft scheitert und die deshalb
    # nicht endlos requeued werden duerfen.
    admission_blocked: dict[str, str] = field(default_factory=dict)
    # Beginn der Wartezeit je Item/Job, dessen Admission am Rechner (nicht an
    # eigenen Jobs) scheitert; siehe ``_admission_gives_up``.
    starved_since: dict[str, float] = field(default_factory=dict)
    # Automatische Wiederholungen je Item in diesem Lauf. Zaehlt bewusst nicht
    # ueber die Lebenszeit des Jobs: nach einem Absturz und "Wiederholen" hat
    # ein Item wieder Anspruch auf seinen automatischen zweiten Versuch.
    auto_retries: dict[str, int] = field(default_factory=dict)
    # Warme, isolierte spawn-Worker (Idle + laufende Aufgaben).
    workers: list[_WarmWorker] = field(default_factory=list)
    closed: bool = False


_RUNTIME: dict[str, _BatchRuntime] = {}


def _rt(p: Any) -> _BatchRuntime:
    key = str(getattr(p, "id", "?"))
    rt = _RUNTIME.get(key)
    if rt is None:
        rt = _BatchRuntime()
        _RUNTIME[key] = rt
    return rt


def shutdown(p: Any) -> None:
    """Beendet alle Worker dieses Projekts (Controller-Close).

    Setzt laufende Analyse-Jobs auf ``interrupted``, damit nach erneutem
    ``Project.open``/``tick`` die Recovery sie requeuen kann (Resume bleibt
    moeglich). Es werden nur Analyse-Jobs dieses Batches (``stage='analyze'``)
    angefasst; fremde Jobs, Renders und Exports bleiben unberuehrt.
    """
    key = str(getattr(p, "id", "?"))
    rt = _RUNTIME.pop(key, None)
    if rt is not None:
        rt.closed = True
        for job in list(rt.active.values()):
            _terminate_process(job)
            _release_reservation(job)
        rt.active.clear()
        rt.cancel_deadline.clear()
        rt.render_pending.clear()
        rt.admission_blocked.clear()
        for w in list(rt.workers):
            _stop_worker(w, graceful=True, wait=False)
        rt.workers.clear()
    # Persistierte laufende Analyse-Jobs kontrolliert als interrupted
    # markieren (auch wenn der Prozess nicht sauber beendet werden konnte).
    try:
        with p.transaction() as tx:
            tx.execute(
                "UPDATE job SET state='interrupted' WHERE project_id=? "
                "AND stage='analyze' AND state='running'",
                (p.id,),
            )
            tx.execute(
                "UPDATE job_attempt SET state='interrupted', ended_at=? "
                "WHERE state='running' AND job_id IN "
                "(SELECT id FROM job WHERE project_id=? AND stage='analyze' "
                "AND state='interrupted')",
                (_clock(), p.id),
            )
            tx.execute(
                "UPDATE batch_item SET state='interrupted', error_code='INTERRUPTED' "
                "WHERE state='running' AND batch_id IN "
                "(SELECT id FROM batch WHERE project_id=? "
                "AND state IN ('running','queued','pausing'))",
                (p.id,),
            )
    except Exception:
        pass


def _terminate_worker(proc: Any, timeout: float = CANCEL_GRACE_SECONDS) -> None:
    """Signalisiert Cancel und beendet nach Grace den Prozessbaum."""
    if proc is None:
        return
    try:
        if proc.is_alive():
            try:
                proc.terminate()
            except (OSError, ValueError):
                pass
            proc.join(timeout=timeout)
            if proc.is_alive():
                try:
                    proc.kill()
                except (OSError, ValueError):
                    pass
                proc.join(timeout=2.0)
    except (OSError, ValueError):
        pass


def _terminate_process(job: _ActiveJob) -> None:
    try:
        job.conn.close()
    except Exception:
        pass
    _terminate_worker(job.proc)


def _spawn_worker(rt: _BatchRuntime, p: Any) -> _WarmWorker:
    max_jobs = int(getattr(_workers, "BASE_MAX_JOBS", 24) or 24)
    proc, conn = _workers.spawn_warm_worker(str(p.root), max_jobs=max_jobs)
    worker = _WarmWorker(proc=proc, conn=conn, project_root=str(p.root),
                         max_jobs=max_jobs, ready=False)
    rt.workers.append(worker)
    return worker


def _select_idle_worker(rt: _BatchRuntime) -> Optional[_WarmWorker]:
    for w in list(rt.workers):
        if w.dead or w.task is not None:
            continue
        if w.jobs_done >= w.max_jobs:
            _stop_worker(w, graceful=False, wait=False)
            _remove_worker(rt, w)
            continue
        if not _is_worker_alive(w):
            _stop_worker(w, graceful=False, wait=False)
            _remove_worker(rt, w)
            continue
        return w
    return None


def _is_worker_alive(worker: _WarmWorker) -> bool:
    try:
        return bool(worker.proc.is_alive())
    except (OSError, ValueError):
        return False


def _stop_worker(worker: _WarmWorker, *, graceful: bool, wait: bool) -> None:
    """Beendet einen warmen Worker sicher (keine unbeendeten Join-Wartezeiten).

    Bei ``graceful`` wird zuerst ``bye`` gesendet; danach endet der Worker
    genau einmal von selbst. Erst nach Grace wird der Prozessbaum beendet.
    """
    worker.dead = True
    try:
        if graceful:
            _workers.send_bye(worker.conn)
    except Exception:
        pass
    try:
        worker.conn.close()
    except Exception:
        pass
    if wait:
        _terminate_worker(worker.proc, timeout=CANCEL_GRACE_SECONDS)
    else:
        try:
            if worker.proc is not None and worker.proc.is_alive():
                worker.proc.terminate()
                worker.proc.join(timeout=1.0)
                if worker.proc.is_alive():
                    worker.proc.kill()
                    worker.proc.join(timeout=1.0)
        except (OSError, ValueError):
            pass
    worker.task = None


def _remove_worker(rt: _BatchRuntime, worker: _WarmWorker) -> None:
    """Entfernt einen Worker anhand seiner Identitaet aus der Liste."""
    rt.workers[:] = [w for w in rt.workers if w is not worker]


def _find_worker_by_task(rt: _BatchRuntime, job: _ActiveJob) -> Optional[_WarmWorker]:
    """Findet den Worker, dem genau diese Aufgabe zugewiesen ist."""
    for w in rt.workers:
        if w.task is job:
            return w
    return None


def _detach_worker_for(rt: _BatchRuntime, job: _ActiveJob, *,
                       kill: bool, recycle: bool) -> None:
    """Loest die Aufgabe vom Worker und entsorgt den Prozess bei Bedarf.

    ``kill`` beendet den Prozess hart; ``recycle`` entfernt ihn aus der
    Worker-Liste. Ohne ``kill`` bleibt ein gesunder, jetzt freier Worker
    fuer die naechste Aufgabe erhalten.
    """
    worker = _find_worker_by_task(rt, job)
    if worker is None:
        return
    worker.task = None
    if kill:
        _stop_worker(worker, graceful=False, wait=False)
        _remove_worker(rt, worker)
    elif recycle:
        worker.dead = True
        try:
            worker.conn.close()
        except Exception:
            pass
        _terminate_worker(worker.proc, timeout=CANCEL_GRACE_SECONDS)
        _remove_worker(rt, worker)


def _dispatch_task(worker: _WarmWorker, job: _ActiveJob) -> bool:
    if not _is_worker_alive(worker):
        return False
    ok = _workers.send_task(worker.conn, job.payload)
    if not ok:
        return False
    worker.task = job
    worker.dead = False
    return True


def _admission_gives_up(rt: _BatchRuntime, key: str, admission: Any) -> bool:
    """Entscheidet, ob eine abgelehnte Admission endgueltig ist.

    ``wait="never"``: passt nie ins Budget -> sofort aufgeben.
    ``wait="starved"``: nur der Rechner kann die Ressource freigeben -> nach
    ``ADMISSION_STARVATION_SECONDS`` aufgeben.
    Alles andere (eigene Jobs belegen die Ressource): weiter warten.
    """
    wait = getattr(admission, "wait", "")
    if wait == "never":
        rt.starved_since.pop(key, None)
        rt.admission_blocked[key] = str(getattr(admission, "code", "") or "ADMISSION")
        return True
    if wait != "starved":
        rt.starved_since.pop(key, None)
        return False
    now = time.monotonic()
    first = rt.starved_since.setdefault(key, now)
    if now - first >= ADMISSION_STARVATION_SECONDS:
        rt.starved_since.pop(key, None)
        rt.admission_blocked[key] = str(getattr(admission, "code", "") or "ADMISSION")
        return True
    return False


def _release_reservation(job: _ActiveJob) -> None:
    _sched.release(Path(job.volume), ram_bytes=job.ram_bytes,
                   disk_bytes=job.disk_bytes, kind=job.kind)


def _release_render_reservation(p: Any, ram: int, disk: int) -> None:
    _sched.release(Path(p.root), ram_bytes=ram, disk_bytes=disk, kind="render")


# ---------------------------------------------------------------------------
# DB-Hilfen
# ---------------------------------------------------------------------------

def _require_uuid(params: Mapping[str, Any], key: str) -> str:
    value = params.get(key)
    if not isinstance(value, str) or not _UUID4.match(value):
        raise ValueError("BAD_" + key.upper())
    return value


def _require_token(params: Mapping[str, Any]) -> str:
    token = params.get("mutation_token")
    if not isinstance(token, str) or not token:
        raise ValueError("BAD_MUTATION_TOKEN")
    return token


def _strip(q: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in q.items() if k != "mutation_token"}


def _load_batch(conn: Any, batch_id: str) -> Any:
    row = conn.execute(
        "SELECT id, project_id, snapshot_json, snapshot_hash, policy, state, "
        "created_at, finished_at FROM batch WHERE id=?",
        (batch_id,),
    ).fetchone()
    if row is None:
        raise ValueError("BATCH_NOT_FOUND")
    return row


def _count_items(conn: Any, batch_id: str) -> dict[str, int]:
    rows = conn.execute(
        "SELECT state, COUNT(*) AS n FROM batch_item WHERE batch_id=? GROUP BY state",
        (batch_id,),
    ).fetchall()
    counts = {"total": 0, "succeeded": 0, "failed": 0, "running": 0,
              "queued": 0, "cancelled": 0, "interrupted": 0}
    for row in rows:
        n = int(row["n"])
        counts["total"] += n
        st = row["state"]
        if st in counts:
            counts[st] += n
    return counts


def _batch_state(conn: Any, batch: Any) -> str:
    # "draft"/"queued" bleiben; laufende Batches werden ueber Item-Zahlen
    # klassifiziert. Endzustand nur, wenn kein queued/running Item mehr aktiv
    # ist.
    state = batch["state"]
    if state in ("cancelling", "pausing", "paused", "interrupted",
                 "cancelled", "completed", "completed_with_issues", "draft",
                 "queued"):
        return state
    counts = _count_items(conn, batch["id"])
    if counts["queued"] == 0 and counts["running"] == 0:
        if counts["failed"] > 0:
            return "completed_with_issues"
        return "completed"
    return "running"


# ---------------------------------------------------------------------------
# batch.create
# ---------------------------------------------------------------------------

def _create(p: Any, q: Mapping[str, Any], token: str) -> dict[str, Any]:
    assignment_ids = q.get("assignment_ids")
    if not isinstance(assignment_ids, list) or not assignment_ids:
        raise ValueError("BAD_ASSIGNMENT_IDS")
    profile = q.get("profile", "general")
    if not isinstance(profile, str) or profile not in _PROFILES:
        raise ValueError("BAD_PROFILE")
    ids: list[str] = []
    for item in assignment_ids:
        if not isinstance(item, str) or not _UUID4.match(item):
            raise ValueError("BAD_ASSIGNMENT_IDS")
        if item in ids:
            raise ValueError("DUPLICATE_ASSIGNMENT")
        ids.append(item)
    if len(ids) > 500:
        raise ValueError("TOO_MANY_ASSIGNMENTS")

    params = {"assignment_ids": list(ids), "profile": profile}

    def _apply() -> Mapping[str, Any]:
        conn = p.db
        # Alle Assignments muessen zum Projekt gehoeren und eine
        # verifizierte PCM-Master-Track haben.
        rows = conn.execute(
            "SELECT a.id, a.source_id, a.stream_index, a.logical_key "
            "FROM assignment a WHERE a.project_id=? AND a.id IN (" +
            ",".join("?" for _ in ids) + ")",
            (p.id, *ids),
        ).fetchall()
        if len(rows) != len(ids):
            raise ValueError("ASSIGNMENT_NOT_FOUND")
        by_id = {row["id"]: row for row in rows}
        track_map: dict[str, Any] = {}
        for aid in ids:
            row = by_id[aid]
            t = conn.execute(
                "SELECT t.id, t.sample_rate, t.channel_count, t.frame_count, "
                "       t.artifact_id, ar.audio_hash, ar.sidecar_hash, "
                "       ar.relative_audio_path, ar.relative_sidecar_path, "
                "       ar.state AS artifact_state "
                "FROM track t JOIN artifact ar ON ar.id=t.artifact_id "
                "WHERE t.source_id=? AND t.stream_index=? "
                "AND ar.owner_type='track' AND ar.artifact_role='pcm_master' "
                "AND ar.state='published' "
                "ORDER BY t.created_at LIMIT 1",
                (row["source_id"], int(row["stream_index"])),
            ).fetchone()
            if t is None:
                raise ValueError("TRACK_MISSING")
            if int(t["frame_count"]) <= 0:
                raise ValueError("INVALID_TRACK")
            track_map[aid] = t

        now = _clock()
        batch_id = _uid()
        snapshot = {
            "version": "batch_snapshot_v1",
            "batch_id": batch_id,
            "profile": profile,
            "assignment_ids": list(ids),
            "created_at": now,
            "tracks": {
                aid: {
                    "track_id": track_map[aid]["id"],
                    "sample_rate": int(track_map[aid]["sample_rate"]),
                    "channel_count": int(track_map[aid]["channel_count"]),
                    "frame_count": int(track_map[aid]["frame_count"]),
                    "artifact_id": track_map[aid]["artifact_id"],
                    "audio_hash": track_map[aid]["audio_hash"],
                    "sidecar_hash": track_map[aid]["sidecar_hash"],
                }
                for aid in ids
            },
            "render_policy": {"container": "wav", "origin": "auto"},
            # Engine-/Prefix-/Export-Policy werden im Snapshot eingefroren;
            # P4 nutzt nur die Render-Policy, damit spaetere UI-Aenderungen
            # erst fuer neue Runs gelten.
        }
        # Snapshot-Hash deterministisch.
        snapshot_hash = _canonical_hash(snapshot)
        conn.execute(
            "INSERT INTO batch(id, project_id, snapshot_json, snapshot_hash, "
            "policy, state, created_at) VALUES(?,?,?,?,?,?,?)",
            (batch_id, p.id, _dumps(snapshot), snapshot_hash,
             "batch_v1", "draft", now),
        )
        order = 0
        for aid in ids:
            cfg = {"profile": profile, "assignment_id": aid}
            conn.execute(
                "INSERT INTO batch_item(id, batch_id, assignment_id, "
                "config_hash, item_order, state) VALUES(?,?,?,?,?,?)",
                (_uid(), batch_id, aid, _canonical_hash(cfg), order, "queued"),
            )
            order += 1
        return {"batch_id": batch_id, "state": "draft"}

    resp = p.mutate("batch.create", token, params, _apply)
    return {"batch_id": resp["batch_id"], "state": resp.get("state", "queued")}


# ---------------------------------------------------------------------------
# Simple state transitions
# ---------------------------------------------------------------------------

def _transition(p: Any, q: Mapping[str, Any], token: str, *,
                method: str, from_states: Iterable[str],
                to_state: str, extra_item: Optional[str] = None,
                result_state: Optional[str] = None) -> dict[str, Any]:
    batch_id = _require_uuid(q, "batch_id")
    params = {"batch_id": batch_id}

    def _apply() -> Mapping[str, Any]:
        conn = p.db
        batch = _load_batch(conn, batch_id)
        if batch["state"] not in from_states:
            raise ValueError("BATCH_STATE")
        conn.execute("UPDATE batch SET state=? WHERE id=?", (to_state, batch_id))
        if method in ("batch.resume", "batch.start"):
            # Requeue liegengebliebene Items (Cancel/Recovery unterbrochen);
            # nur interrupted Items, laufende Worker werden nicht angefasst.
            # Gilt auch fuer "start" auf einem unterbrochenen Stapel: sonst
            # blieben dessen Items "interrupted" und der Stapel endete sofort
            # mit 0 erfolgreichen und 0 fehlgeschlagenen Quellen.
            conn.execute(
                "UPDATE batch_item SET state='queued', error_code=NULL "
                "WHERE batch_id=? AND state='interrupted'",
                (batch_id,),
            )
        elif method == "batch.cancel":
            # Noch nicht gestartete oder interrupted Items sofort stornieren.
            conn.execute(
                "UPDATE batch_item SET state='cancelled', error_code='CANCELLED' "
                "WHERE batch_id=? AND state IN ('queued','interrupted')",
                (batch_id,),
            )
        if extra_item is not None:
            conn.execute(
                f"UPDATE batch_item SET state='{extra_item}' WHERE batch_id=? AND state='queued'",
                (batch_id,),
            )
        return {"batch_id": batch_id, "state": result_state or to_state}

    resp = p.mutate(method, token, params, _apply)
    return {"batch_id": resp["batch_id"], "state": resp["state"]}


def _start(p: Any, q: Mapping[str, Any], token: str) -> dict[str, Any]:
    return _transition(p, q, token, method="batch.start",
                       from_states=("draft", "queued", "interrupted"),
                       to_state="queued", result_state="running")


def _pause(p: Any, q: Mapping[str, Any], token: str) -> dict[str, Any]:
    return _transition(p, q, token, method="batch.pause",
                       from_states=("running", "queued"),
                       to_state="paused")


def _resume(p: Any, q: Mapping[str, Any], token: str) -> dict[str, Any]:
    return _transition(p, q, token, method="batch.resume",
                       from_states=("paused", "pausing", "interrupted"),
                       to_state="queued", result_state="running")


def _cancel(p: Any, q: Mapping[str, Any], token: str) -> dict[str, Any]:
    batch_id = _require_uuid(q, "batch_id")
    params = {"batch_id": batch_id}

    def _apply() -> Mapping[str, Any]:
        conn = p.db
        batch = _load_batch(conn, batch_id)
        state = batch["state"]
        if state in ("cancelled", "completed", "completed_with_issues"):
            raise ValueError("BATCH_STATE")
        if state == "draft":
            # Kein Item lief je; direkt Endzustand ohne Wartephase.
            conn.execute(
                "UPDATE batch_item SET state='cancelled', error_code='CANCELLED' "
                "WHERE batch_id=? AND state IN ('queued','running','interrupted')",
                (batch_id,),
            )
            conn.execute(
                "UPDATE batch SET state='cancelled', finished_at=? WHERE id=?",
                (_clock(), batch_id),
            )
            return {"batch_id": batch_id, "state": "cancelled"}
        if state not in ("queued", "running", "paused", "pausing",
                         "cancelling", "interrupted"):
            raise ValueError("BATCH_STATE")
        conn.execute("UPDATE batch SET state='cancelling' WHERE id=?", (batch_id,))
        # Nicht laufende Items sofort stornieren; laufende Items werden erst
        # vom Controller in ``tick`` nach Grace beendet.
        conn.execute(
            "UPDATE batch_item SET state='cancelled', error_code='CANCELLED' "
            "WHERE batch_id=? AND state IN ('queued','interrupted')",
            (batch_id,),
        )
        return {"batch_id": batch_id, "state": "cancelling"}

    resp = p.mutate("batch.cancel", token, params, _apply)
    return {"batch_id": resp["batch_id"], "state": resp["state"]}


def _retry(p: Any, q: Mapping[str, Any], token: str) -> dict[str, Any]:
    batch_id = _require_uuid(q, "batch_id")
    params = {"batch_id": batch_id}

    def _apply() -> Mapping[str, Any]:
        conn = p.db
        batch = _load_batch(conn, batch_id)
        if batch["state"] in ("cancelling", "cancelled"):
            raise ValueError("BATCH_STATE")
        rows = conn.execute(
            "SELECT id FROM batch_item WHERE batch_id=? AND state IN "
            "('failed','cancelled','interrupted')",
            (batch_id,),
        ).fetchall()
        for row in rows:
            conn.execute(
                "UPDATE batch_item SET state='queued', error_code=NULL WHERE id=?",
                (row["id"],),
            )
        if batch["state"] in _TERMINAL_STATES or batch["state"] == "paused":
            conn.execute(
                "UPDATE batch SET state='queued', finished_at=NULL WHERE id=?",
                (batch_id,),
            )
        return {"batch_id": batch_id,
                "state": "queued" if batch["state"] in _TERMINAL_STATES
                         or batch["state"] == "paused"
                         else batch["state"]}

    resp = p.mutate("batch.retry", token, params, _apply)
    return {"batch_id": resp["batch_id"], "state": resp["state"]}


# ---------------------------------------------------------------------------
# batch.status / batch.list
# ---------------------------------------------------------------------------

def _read_status(p: Any, q: Mapping[str, Any]) -> dict[str, Any]:
    batch_id = _require_uuid(q, "batch_id")
    conn = p.db
    batch = _load_batch(conn, batch_id)
    state = _batch_state(conn, batch)
    counts = _count_items(conn, batch_id)
    items: list[dict[str, Any]] = []
    rows = conn.execute(
        "SELECT id, assignment_id, state, error_code FROM batch_item "
        "WHERE batch_id=? ORDER BY item_order",
        (batch_id,),
    ).fetchall()
    # Die Antwort muss in einen 1-MiB-Rahmen passen. 500 Items mit je 64 IDs
    # waren 1,3 MB und endeten als RESPONSE_TOO_LARGE, also genau bei grossen
    # Stapeln ohne Statusanzeige. Die IDs sind nur eine Vorschau (die genaue
    # Anzahl steht in ``candidate_count``, die Liste liefert
    # ``candidates.list``); ihr Gesamtumfang ist deshalb gedeckelt.
    id_cap = max(0, min(64, _STATUS_ID_BUDGET // max(1, len(rows))))
    for row in rows:
        # Kandidaten-IDs ausschliesslich aus dem Job-Checkpoint dieses Items
        # (gerenderte Events). Stelle sicher, dass der Kandidat weiterhin
        # existiert; veraltete Eintraege werden uebersprungen. Die Liste im
        # RPC-Ergebnis ist aus Transportgruenden auf 64 begrenzt; die
        # vollstaendige Anzahl bleibt in ``candidate_count`` erhalten.
        cand_ids: list[str] = []
        job = conn.execute(
            "SELECT checkpoint_json FROM job WHERE batch_item_id=? LIMIT 1",
            (row["id"],),
        ).fetchone()
        if job is not None and job["checkpoint_json"] is not None:
            try:
                ckpt = _loads(job["checkpoint_json"])
            except ValueError:
                ckpt = None
            if isinstance(ckpt, dict):
                rendered = ckpt.get("rendered")
                if isinstance(rendered, list):
                    for entry in rendered:
                        if not isinstance(entry, dict):
                            continue
                        cid = entry.get("candidate_id")
                        if not isinstance(cid, str):
                            continue
                        exists = conn.execute(
                            "SELECT 1 FROM candidate WHERE id=?", (cid,),
                        ).fetchone()
                        if exists is None:
                            continue
                        if cid not in cand_ids:
                            cand_ids.append(cid)
        candidate_count = len(cand_ids)
        items.append({
            "assignment_id": row["assignment_id"],
            "state": row["state"],
            "error_code": row["error_code"],
            "candidate_ids": cand_ids[:id_cap],
            "candidate_count": candidate_count,
        })
    return {
        "batch_id": batch_id,
        "state": state,
        "total": counts["total"],
        "succeeded": counts["succeeded"],
        "failed": counts["failed"],
        "items": items,
    }


def _read_list(p: Any, q: Mapping[str, Any]) -> dict[str, Any]:
    limit = q.get("limit", 256)
    offset = q.get("offset", 0)
    if not isinstance(limit, int) or isinstance(limit, bool) or not (1 <= limit <= 256):
        raise ValueError("BAD_LIMIT")
    if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
        raise ValueError("BAD_OFFSET")
    conn = p.db
    total = int(conn.execute(
        "SELECT COUNT(*) FROM batch WHERE project_id=?", (p.id,),
    ).fetchone()[0])
    rows = conn.execute(
        "SELECT id, state FROM batch WHERE project_id=? "
        "ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
        (p.id, limit, offset),
    ).fetchall()
    out = []
    for row in rows:
        counts = _count_items(conn, row["id"])
        batch = _load_batch(conn, row["id"])
        out.append({
            "batch_id": row["id"],
            "state": _batch_state(conn, batch),
            "total": counts["total"],
            "succeeded": counts["succeeded"],
            "failed": counts["failed"],
        })
    return {"batches": out, "total": total}


# ---------------------------------------------------------------------------
# Dispatch: Analyse starten
# ---------------------------------------------------------------------------

def _resolve_audio(p: Any, row: Mapping[str, Any]) -> tuple[Path, Path]:
    audio_rel = row["relative_audio_path"]
    side_rel = row["relative_sidecar_path"]
    if not isinstance(audio_rel, str) or not isinstance(side_rel, str):
        raise ValueError("ARTIFACT_PATH_INVALID")
    for rel in (audio_rel, side_rel):
        if rel.startswith(("/", "\\")) or ".." in rel.split("/"):
            raise ValueError("ARTIFACT_PATH_INVALID")
    root = Path(p.root).resolve()
    audio = (root / audio_rel).resolve()
    side = (root / side_rel).resolve()
    for child in (audio, side):
        try:
            child.relative_to(root)
        except ValueError as exc:
            raise ValueError("ARTIFACT_PATH_INVALID") from exc
    return audio, side


def _start_analysis(p: Any, tools: Mapping[str, str], batch_row: Any) -> Optional[str]:
    """Startet genau einen Worker; liefert ``batch_item_id`` oder ``None``."""
    rt = _rt(p)
    if rt.closed:
        return None
    if batch_row["state"] not in ("queued", "running"):
        return None
    # Tote Worker entfernen und die Worker-Liste auf die Kapazitaetsgrenze
    # begrenzen, damit sie nicht unbegrenzt waechst.
    for w in list(rt.workers):
        if w.dead or w.task is None:
            if not _is_worker_alive(w):
                _stop_worker(w, graceful=False, wait=False)
                _remove_worker(rt, w)
    if len(rt.workers) > MAX_ACTIVE_WORKERS:
        for w in list(rt.workers)[: len(rt.workers) - MAX_ACTIVE_WORKERS]:
            if w.task is not None:
                continue
            _stop_worker(w, graceful=False, wait=False)
            _remove_worker(rt, w)
    conn = p.db
    # Faires Round-Robin pro Quelle: Order in ``batch_item`` beibehalten.
    queued = conn.execute(
        "SELECT bi.id, bi.assignment_id, bi.batch_id, bi.state, bi.error_code "
        "FROM batch_item bi WHERE bi.batch_id=? AND bi.state='queued' "
        "ORDER BY bi.item_order LIMIT 32",
        (batch_row["id"],),
    ).fetchall()
    ff = tools.get("ffmpeg")
    fp = tools.get("ffprobe")
    if not ff or not fp:
        raise ValueError("TOOL_MISSING")
    for row in queued:
        if row["id"] in {j.batch_item_id for j in rt.active.values()}:
            continue
        running = conn.execute(
            "SELECT 1 FROM job j JOIN job_attempt ja ON ja.job_id=j.id "
            "WHERE j.batch_item_id=? AND ja.state='running' LIMIT 1",
            (row["id"],),
        ).fetchone()
        if running is not None:
            continue
        track = conn.execute(
            "SELECT t.id, t.sample_rate, t.channel_count, t.frame_count, "
            "       t.artifact_id, ar.audio_hash, ar.sidecar_hash, "
            "       ar.relative_audio_path, ar.relative_sidecar_path "
            "FROM assignment a "
            "JOIN track t ON t.source_id=a.source_id AND t.stream_index=a.stream_index "
            "JOIN artifact ar ON ar.id=t.artifact_id "
            "WHERE a.id=? AND ar.state='published' AND ar.artifact_role='pcm_master' "
            "ORDER BY t.created_at LIMIT 1",
            (row["assignment_id"],),
        ).fetchone()
        if track is None:
            _mark_failed(p, row["id"], "TRACK_MISSING")
            continue
        try:
            audio_path, sidecar_path = _resolve_audio(p, track)
        except ValueError:
            _mark_failed(p, row["id"], "ARTIFACT_PATH_INVALID")
            continue
        ram = _sched.estimate_analysis_ram(int(track["frame_count"]),
                                           int(track["sample_rate"]),
                                           int(track["channel_count"]))
        disk = _sched.estimate_analysis_disk(int(track["frame_count"]),
                                             int(track["channel_count"]))
        volume = Path(p.root)
        # Ressourcen vor der Auftragsanlage reservieren. Bei Engpass bleibt
        # das Item queued und der naechste Tick versucht es erneut.
        admission = _sched.admit_analysis(volume, ram_bytes=ram, disk_bytes=disk)
        if not admission.ok:
            if _admission_gives_up(rt, row["id"], admission):
                # Kein stilles Verhungern: das Item endet mit dem Grund
                # (z. B. RAM_LOW, DISK_LOW, RAM_BUDGET_EXCEEDED) und der
                # Stapel kann abschliessen; "Wiederholen" bleibt moeglich.
                _mark_failed(p, row["id"], admission.code or "ADMISSION")
                continue
            return None
        rt.starved_since.pop(row["id"], None)
        # Leases + DB-Zustand setzen.
        try:
            job_id, attempt_uuid, attempt_id = _begin_attempt(
                p, batch_id=row["batch_id"], batch_item_id=row["id"],
                assignment_id=row["assignment_id"], profile=_profile_of(p, row["batch_id"]),
            )
        except ValueError as exc:
            _sched.release(volume, ram_bytes=ram, disk_bytes=disk, kind="analysis")
            code = str(exc) or "JOB_STATE"
            _mark_failed(p, row["id"], code)
            continue

        payload = {
            "audio_path": str(audio_path),
            "sidecar_path": str(sidecar_path),
            "ffmpeg": ff,
            "ffprobe": fp,
            "audio_sha": track["audio_hash"],
            "frame_count": int(track["frame_count"]),
            "sample_rate": int(track["sample_rate"]),
            "channel_count": int(track["channel_count"]),
            "profile": _profile_of(p, row["batch_id"]),
            "attempt_uuid": attempt_uuid,
        }
        # Einen freien warmen Worker waehlen oder einen frischen starten.
        worker = _select_idle_worker(rt)
        fresh_worker = worker is None
        if fresh_worker:
            try:
                worker = _spawn_worker(rt, p)
            except Exception:  # noqa: BLE001
                _sched.release(volume, ram_bytes=ram, disk_bytes=disk, kind="analysis")
                _abort_attempt(p, job_id, attempt_uuid, "WORKER_SPAWN_FAILED")
                _mark_failed(p, row["id"], "WORKER_SPAWN_FAILED")
                continue
        job = _ActiveJob(
            job_id=job_id, attempt_uuid=attempt_uuid, attempt_id=attempt_id,
            batch_item_id=row["id"], batch_id=row["batch_id"],
            assignment_id=row["assignment_id"], track_id=track["id"],
            profile=payload["profile"], volume=str(volume),
            ram_bytes=ram, disk_bytes=disk, started_at=time.time(),
            proc=worker.proc, conn=worker.conn, payload=payload, kind="analysis",
        )
        try:
            ok = _dispatch_task(worker, job)
        except Exception:  # noqa: BLE001
            ok = False
        if not ok:
            # Worker war tot; einmalig neu spawnen (kein Endlos-Respawn).
            if fresh_worker:
                _stop_worker(worker, graceful=False, wait=False)
                _remove_worker(rt, worker)
                _sched.release(volume, ram_bytes=ram, disk_bytes=disk, kind="analysis")
                _abort_attempt(p, job_id, attempt_uuid, "WORKER_SPAWN_FAILED")
                _mark_failed(p, row["id"], "WORKER_SPAWN_FAILED")
                continue
            _stop_worker(worker, graceful=False, wait=False)
            _remove_worker(rt, worker)
            try:
                worker = _spawn_worker(rt, p)
            except Exception:  # noqa: BLE001
                _sched.release(volume, ram_bytes=ram, disk_bytes=disk, kind="analysis")
                _abort_attempt(p, job_id, attempt_uuid, "WORKER_SPAWN_FAILED")
                _mark_failed(p, row["id"], "WORKER_SPAWN_FAILED")
                continue
            job.proc = worker.proc
            job.conn = worker.conn
            try:
                ok = _dispatch_task(worker, job)
            except Exception:  # noqa: BLE001
                ok = False
            if not ok:
                _stop_worker(worker, graceful=False, wait=False)
                _remove_worker(rt, worker)
                _sched.release(volume, ram_bytes=ram, disk_bytes=disk, kind="analysis")
                _abort_attempt(p, job_id, attempt_uuid, "WORKER_SPAWN_FAILED")
                _mark_failed(p, row["id"], "WORKER_SPAWN_FAILED")
                continue
        rt.active[job_id] = job
        _workers._trace("controller: task dispatched fresh_worker=" + str(fresh_worker))
        _transition_item(p, row["id"], "running", None)
        return row["id"]
    return None


def _profile_of(p: Any, batch_id: str) -> str:
    row = p.db.execute(
        "SELECT snapshot_json FROM batch WHERE id=?", (batch_id,),
    ).fetchone()
    if row is None:
        raise ValueError("BATCH_NOT_FOUND")
    snap = _loads(row["snapshot_json"])
    if not isinstance(snap, dict):
        raise ValueError("SNAPSHOT_INVALID")
    profile = snap.get("profile", "general")
    if profile not in _PROFILES:
        raise ValueError("SNAPSHOT_INVALID")
    return profile


def _begin_attempt(p: Any, *, batch_id: str, batch_item_id: str,
                   assignment_id: str, profile: str) -> tuple[str, str, str]:
    """Legt Job + Job-Attempt idempotent an oder nimmt einen vorhandenen Lauf auf.

    Gibt ``(job_id, attempt_uuid, attempt_id)`` zurueck. Ein vorhandener
    aktiver Job/Attempt aus einer frueheren Tick-Iteration wird verworfen
    (``interrupted``); ein neuer Versuch wird angelegt.
    """
    idem = _canonical_hash({
        "batch": batch_id, "assignment": assignment_id, "profile": profile,
        "stage": "analyze", "version": "batch_v1",
    })
    conn = p.db
    job = conn.execute(
        "SELECT id, state, attempt_no FROM job WHERE idempotency_key=?", (idem,),
    ).fetchone()
    if job is not None and job["state"] == "running":
        raise ValueError("JOB_ALREADY_RUNNING")
    if job is None:
        job_id = _uid()
        conn.execute(
            "INSERT INTO job(id, project_id, batch_item_id, role, stage, "
            "idempotency_key, state, attempt_no, created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (job_id, p.id, batch_item_id, "analysis", "analyze", idem,
             "queued", 0, _clock()),
        )
        attempt_no = 1
    else:
        job_id = job["id"]
        attempt_no = int(job["attempt_no"]) + 1
        conn.execute(
            "UPDATE job SET state='queued', attempt_no=?, next_retry_at=NULL "
            "WHERE id=?",
            (attempt_no, job_id),
        )
    attempt_uuid = _uid()
    attempt_id = _uid()
    conn.execute(
        "INSERT INTO job_attempt(id, job_id, attempt_no, attempt_uuid, "
        "controller_epoch, state, started_at) VALUES(?,?,?,?,?,?,?)",
        (attempt_id, job_id, attempt_no, attempt_uuid, int(p.epoch),
         "running", _clock()),
    )
    conn.execute(
        "UPDATE job SET state='running', attempt_no=? WHERE id=?",
        (attempt_no, job_id),
    )
    return job_id, attempt_uuid, attempt_id


def _abort_attempt(p: Any, job_id: str, attempt_uuid: str, code: str) -> None:
    conn = p.db
    conn.execute(
        "UPDATE job_attempt SET state='failed', ended_at=?, result_json=? "
        "WHERE attempt_uuid=? AND state='running'",
        (_clock(), _dumps({"code": code}), attempt_uuid),
    )
    conn.execute(
        "UPDATE job SET state='failed', error_code=? WHERE id=? AND state='running'",
        (code, job_id),
    )


def _mark_failed(p: Any, batch_item_id: str, code: str) -> None:
    _transition_item(p, batch_item_id, "failed", code)


def _transition_item(p: Any, batch_item_id: str, state: str,
                     error_code: Optional[str]) -> None:
    p.db.execute(
        "UPDATE batch_item SET state=?, error_code=? WHERE id=?",
        (state, error_code, batch_item_id),
    )


# ---------------------------------------------------------------------------
# Result-Verarbeitung / Render-Vorbereitung
# ---------------------------------------------------------------------------

_TRANSIENT_CODES = {"WORKER_PIPE", "WORKER_JSON", "WORKER_TIMEOUT",
                    "LOCKED", "IO", "TRANSIENT", "TOOL_FAILED"}
_ABORT_CODES = {"ATTEMPT_INVALID", "ATTEMPT_NOT_RUNNING", "STALE_REVISION",
                "LEASE_STALE"}


def _classify_error(code: str) -> str:
    if code in _TRANSIENT_CODES:
        return "transient"
    if code in ("WORKER_CRASH",):
        return "transient"
    if code in ("RAM_BUDGET_EXCEEDED", "MEMORY"):
        return "oom"
    if code in ("NO_EVENTS", "INVALID_TRACK", "UNSUPPORTED_PROFILE",
                "HASH_MISMATCH", "FORMAT_MISMATCH", "ARTIFACT_MISSING",
                "ANALYZE_FAILED", "BAD_PAYLOAD", "ARTIFACT_PATH_INVALID",
                "TRACK_MISSING", "TRACK_ARTIFACT_MISSING"):
        return "permanent"
    return "unknown"


def _handle_result(p: Any, rt: _BatchRuntime, job: _ActiveJob,
                   obj: Mapping[str, Any]) -> None:
    kind = obj.get("kind")
    if kind == "timeout":
        # Noch nicht fertig: Timeout-Grenze pruefen.
        if time.time() - job.started_at > ANALYSIS_TIMEOUT:
            _terminate_process(job)
            _release_reservation(job)
            _fail_and_free(p, job, "WORKER_TIMEOUT", kind="transient")
            rt.active.pop(job.job_id, None)
            _detach_worker_for(rt, job, kill=True, recycle=True)
        return
    # Antwort muss zum aktuellen Task gehoeren: die attempt_uuid ist Pflicht.
    # Fehlende oder fremde Antworten sind ein Protokollfehler -> als Fehler
    # behandeln und den Worker nicht wiederverwenden.
    resp_uuid = obj.get("attempt_uuid")
    transport_code = str(obj.get("code") or "")
    if kind == "error" and resp_uuid is None and transport_code.startswith("WORKER_"):
        # Vom Lesen der Pipe selbst gemeldet (Prozess tot, Pipe zu, Antwort zu
        # gross): das ist kein Protokollverstoss des Workers. Unter dem echten
        # Code fuehren, damit ein getoeteter Worker als WORKER_CRASH erscheint.
        _release_reservation(job)
        rt.active.pop(job.job_id, None)
        _detach_worker_for(rt, job, kill=True, recycle=True)
        _fail_and_free(p, job, transport_code, kind=_classify_error(transport_code))
        return
    if not isinstance(resp_uuid, str) or resp_uuid != job.attempt_uuid:
        _release_reservation(job)
        rt.active.pop(job.job_id, None)
        _detach_worker_for(rt, job, kill=True, recycle=True)
        _fail_and_free(p, job, "WORKER_PROTOCOL", kind="transient")
        return
    # Ab hier ist die Aufgabe beantwortet.
    _workers._trace("controller: result read kind=" + str(kind))
    _release_reservation(job)
    rt.active.pop(job.job_id, None)
    worker = _find_worker_by_task(rt, job)
    if worker is not None:
        if kind != "ok":
            # Nach einem Fehler den Worker nicht wiederverwenden.
            _detach_worker_for(rt, job, kill=True, recycle=True)
        else:
            worker.task = None
            worker.jobs_done += 1
            if not _is_worker_alive(worker) or worker.jobs_done >= worker.max_jobs:
                _stop_worker(worker, graceful=False, wait=False)
                _remove_worker(rt, worker)
    else:
        # Fallback: Legacy-Einmal-Worker (alter spawn_analyze-Pfad).
        try:
            job.proc.join(timeout=0.2)
        except (OSError, ValueError):
            pass

    lease = _recovery.publish_lease_check(p.db, job.attempt_uuid, stage="analyze")
    if not lease.get("valid"):
        # Ergebnis verworfen; UI sieht Item-Fehler als abgebrochen.
        _transition_item(p, job.batch_item_id, "interrupted",
                         "LEASE_STALE")
        return

    if kind != "ok":
        code = str(obj.get("code") or "WORKER_ERROR")
        if code.startswith("WORKER_"):
            code = code or "WORKER_ERROR"
        category = _classify_error(code)
        _fail_and_free(p, job, code, kind=category)
        return

    try:
        events = obj.get("events") or []
        if not isinstance(events, list) or not events:
            raise ValueError("NO_EVENTS")
        rate = int(obj.get("sample_rate"))
        if rate <= 0:
            raise ValueError("FORMAT_MISMATCH")
    except (TypeError, ValueError) as exc:
        _fail_and_free(p, job, str(exc) or "ANALYZE_FAILED", kind="permanent")
        return

    # Persistiere Diagnose plus Render-Kursor in checkpoint_json. Rendering
    # folgt im naechsten Tick (ein Event/Proposal pro Tick), damit der
    # Controller nicht blockiert. Der Kursor bleibt ueber Resume/Retry
    # erhalten, damit bereits gerenderte Events nicht doppelt erzeugt werden.
    dump = _dumps({
        "attempt_uuid": job.attempt_uuid,
        "profile": obj.get("profile", job.profile),
        "sample_rate": rate,
        "events": events,
        "event_total": int(obj.get("event_total") or len(events)),
        "engine": obj.get("engine", {}),
        "received_at": _clock(),
        "render_cursor": 0,
        "rendered": [],
    })
    p.db.execute(
        "UPDATE job SET checkpoint_json=?, state='running' WHERE id=?",
        (dump, job.job_id),
    )
    # Item bleibt "running" bis Render abgeschlossen; ein weiterer Tick
    # uebernimmt die Render-Phase.
    if job.job_id not in rt.render_pending:
        rt.render_pending.append(job.job_id)


def _fail_and_free(p: Any, job: _ActiveJob, code: str, *, kind: str) -> None:
    conn = p.db
    # Bei einem Fehler den Worker recyceln: der Prozess koennte defekt sein.
    rt = _rt(p)
    worker = _find_worker_by_task(rt, job)
    if worker is not None:
        _stop_worker(worker, graceful=False, wait=False)
        _remove_worker(rt, worker)
    # Lease pruefen: nur eingreifen, wenn dieser Attempt noch aktiv ist.
    lease = _recovery.publish_lease_check(conn, job.attempt_uuid, stage="analyze")
    if not lease.get("valid"):
        _transition_item(p, job.batch_item_id, "interrupted", "LEASE_STALE")
        return
    # Retry-Entscheidung.
    tries = rt.auto_retries.get(job.batch_item_id, 0)
    retryable = kind == "transient" and tries + 1 < _sched.TRANSIENT_RETRIES_MAX
    if kind == "oom" and tries < _sched.OOM_RETRIES_MAX:
        retryable = True
    if retryable:
        rt.auto_retries[job.batch_item_id] = tries + 1
        conn.execute(
            "UPDATE job_attempt SET state='failed', ended_at=?, result_json=? "
            "WHERE attempt_uuid=? AND state='running'",
            (_clock(), _dumps({"code": code, "retry": True}), job.attempt_uuid),
        )
        conn.execute(
            "UPDATE job SET state='queued', error_code=?, next_retry_at=? "
            "WHERE id=?",
            (code, _clock(), job.job_id),
        )
        _transition_item(p, job.batch_item_id, "queued", code)
        return
    # Permanent oder keine Retries mehr.
    rt.auto_retries.pop(job.batch_item_id, None)
    _abort_attempt(p, job.job_id, job.attempt_uuid, code)
    _transition_item(p, job.batch_item_id, "failed", code)


# ---------------------------------------------------------------------------
# Render: ein Proposal pro Tick aus checkpoint_json
# ---------------------------------------------------------------------------

def _render_one(p: Any, tools: Mapping[str, str], job_id: str) -> bool:
    """Rendert einen (ersten) Vorschlag fuer eine abgeschlossene Analyse.

    Liefert ``True``, wenn mindestens ein Event zu einer Revision wurde oder
    endgueltig fehlschlug. Die Render-Ausfuehrung nutzt ``cuts.cut``; der
    Kandidat wird bei jedem Job *frisch* angelegt (kein automatisches
    Adopt); zuvor gefaellte Entscheidungen bleiben unberuehrt.
    """
    conn = p.db
    job = conn.execute(
        "SELECT id, stage, state, checkpoint_json, batch_item_id, attempt_no "
        "FROM job WHERE id=?",
        (job_id,),
    ).fetchone()
    if job is None or job["state"] not in ("running", "interrupted"):
        return True
    ckpt = _loads(job["checkpoint_json"])
    if not isinstance(ckpt, dict):
        _transition_item(p, job["batch_item_id"], "failed", "CHECKPOINT_INVALID")
        _abort_running_attempts(p, job["id"], "CHECKPOINT_INVALID")
        return True
    attempt_uuid = str(ckpt.get("attempt_uuid") or "")
    active = conn.execute(
        "SELECT id FROM job_attempt WHERE attempt_uuid=? AND state='running'",
        (attempt_uuid,),
    ).fetchone()
    if active is None:
        _transition_item(p, job["batch_item_id"], "interrupted", "LEASE_STALE")
        return True
    # Pausierte Batches duerfen keine neuen Proposals veroeffentlichen.
    paused = conn.execute(
        "SELECT state FROM batch WHERE id=(SELECT batch_id FROM batch_item WHERE id=?)",
        (job["batch_item_id"],),
    ).fetchone()
    if paused is not None and paused["state"] in ("paused", "pausing",
                                                  "cancelling", "cancelled",
                                                  "interrupted"):
        return False

    events = ckpt.get("events") or []
    if not isinstance(events, list) or not events:
        _abort_attempt(p, job["id"], attempt_uuid, "NO_EVENTS")
        _transition_item(p, job["batch_item_id"], "failed", "NO_EVENTS")
        return True
    try:
        cursor = int(ckpt.get("render_cursor", 0))
    except (TypeError, ValueError):
        cursor = 0
    if cursor < 0:
        cursor = 0
    if cursor >= len(events):
        # Alle Events gerendert; Job/Attempt abschliessen.
        now = _clock()
        conn.execute(
            "UPDATE job_attempt SET state='succeeded', ended_at=? "
            "WHERE attempt_uuid=? AND state='running'",
            (now, attempt_uuid),
        )
        conn.execute(
            "UPDATE job SET state='succeeded', error_code=NULL WHERE id=?",
            (job["id"],),
        )
        _transition_item(p, job["batch_item_id"], "succeeded", _completion_note(ckpt, events))
        return True
    batch_item = conn.execute(
        "SELECT assignment_id FROM batch_item WHERE id=?",
        (job["batch_item_id"],),
    ).fetchone()
    if batch_item is None:
        _abort_attempt(p, job["id"], attempt_uuid, "ITEM_MISSING")
        _transition_item(p, job["batch_item_id"], "failed", "ITEM_MISSING")
        return True
    assignment_id = batch_item["assignment_id"]
    track = conn.execute(
        "SELECT t.id, t.frame_count, t.channel_count FROM assignment a "
        "JOIN track t ON t.source_id=a.source_id AND t.stream_index=a.stream_index "
        "JOIN artifact ar ON ar.id=t.artifact_id "
        "WHERE a.id=? AND ar.state='published' AND ar.artifact_role='pcm_master' "
        "ORDER BY t.created_at LIMIT 1",
        (assignment_id,),
    ).fetchone()
    if track is None:
        _abort_attempt(p, job["id"], attempt_uuid, "TRACK_MISSING")
        _transition_item(p, job["batch_item_id"], "failed", "TRACK_MISSING")
        return True

    ev = events[cursor]
    try:
        start = int(ev["start_frame"])
        end = int(ev["end_frame"])
    except (KeyError, TypeError, ValueError):
        _abort_attempt(p, job["id"], attempt_uuid, "EVENT_INVALID")
        _transition_item(p, job["batch_item_id"], "failed", "EVENT_INVALID")
        return True
    if start < 0 or end <= start or end > int(track["frame_count"]):
        _abort_attempt(p, job["id"], attempt_uuid, "EVENT_INVALID")
        _transition_item(p, job["batch_item_id"], "failed", "EVENT_INVALID")
        return True

    # Ressourcen fuer einen Render reservieren (tatsaechliche Kanalzahl).
    channels = max(1, int(track["channel_count"]))
    # Der Render liest nur den Schnitt, nicht den ganzen Track.
    ram = _sched.estimate_render_ram(end - start, channels,
                                     int(ckpt.get("sample_rate") or 48000))
    disk = _sched.estimate_render_disk(int(ckpt.get("sample_rate") or 48000),
                                       channels, (end - start) /
                                       max(1, int(ckpt.get("sample_rate") or 48000)))
    admission = _sched.admit_render(Path(p.root), ram_bytes=ram, disk_bytes=disk)
    if not admission.ok:
        rt = _rt(p)
        if _admission_gives_up(rt, "render:" + str(job["id"]), admission):
            code = admission.code or "ADMISSION"
            _abort_attempt(p, job["id"], attempt_uuid, code)
            _transition_item(p, job["batch_item_id"], "failed", code)
            return True
        # Bleibt in render_pending; naechster Tick versucht es erneut.
        return False
    _rt(p).starved_since.pop("render:" + str(job["id"]), None)

    # Automatische Schnitte heissen wie jeder andere Schnitt: nach dem
    # zugeordneten Auftrag, sonst nach der Quelldatei (``cuts`` waehlt den
    # Namen, wenn keiner uebergeben wird). Frueher hiessen sie
    # ``general_batch_<id>_v007.wav``: aus dem Namen war weder die Quelle noch
    # der Auftrag erkennbar.
    rate = max(1, int(ckpt.get("sample_rate") or 48000))
    recipe = _auto_recipe(ev, rate, end - start)

    # Deterministischer Token pro Job+Event-Index (bewusst ohne Attempt-UUID),
    # damit ein Resume/Retry desselben Events ueber ``p.mutate`` exakt einmal
    # persistiert und bei Wiederholung das urspruengliche Ergebnis liefert.
    token = "batchrender-" + hashlib.sha256(
        f"{job['id']}|{cursor}|{start}|{end}|{ckpt.get('profile')}"
        .encode("utf-8")
    ).hexdigest()[:48]

    q = {
        "assignment_id": assignment_id,
        "track_id": track["id"],
        "start_frame": start,
        "end_frame_exclusive": end,
        "mutation_token": token,
        "mode": "new",
        "origin": "auto",
        "recipe": recipe,
    }
    existing = _existing_auto_clip(conn, assignment_id, track["id"], start, end, recipe)
    if existing is not None:
        # Derselbe Schnitt (gleiche Grenzen, gleiches Rezept) liegt aus einem
        # frueheren Stapel bereits als automatischer Clip vor: nicht noch
        # einmal anlegen. Ein zweiter Lauf ueber dieselbe Quelle verdoppelte
        # sonst jede Variante.
        _release_render_reservation(p, ram, disk)
        result = existing
    else:
        result = None
    try:
        if result is None:
            result = _cuts.cut(p, tools, q)
    except Exception as exc:  # noqa: BLE001 - bewusst breit fuer Stabilität
        _release_render_reservation(p, ram, disk)
        code = _cut_error_code(exc)
        if code in _RENDER_TRANSIENT:
            # Ein Werkzeug hat nicht rechtzeitig geantwortet (ausgelasteter
            # Rechner, Virenscanner). Das ist kein Befund ueber die Quelle:
            # dasselbe Ereignis ein paar Mal erneut versuchen, bevor das
            # ganze Item aufgegeben wird.
            tries = int(ckpt.get("render_retries", 0)) + 1
            if tries <= RENDER_RETRIES_MAX:
                ckpt["render_retries"] = tries
                conn.execute("UPDATE job SET checkpoint_json=? WHERE id=?",
                             (_dumps(ckpt), job["id"]))
                _LOG.warning("render retry %s/%s after %s", tries, RENDER_RETRIES_MAX, code)
                return True
        else:
            # Unerwartete Ausnahme: der Code allein ("RENDER_FAILED") sagt
            # nichts. Die Ursache gehoert ins Protokoll.
            _LOG.error("render failed (%s): %s", code,
                       "".join(traceback.format_exception_only(type(exc), exc)).strip())
        _abort_attempt(p, job["id"], attempt_uuid, code)
        _transition_item(p, job["batch_item_id"], "failed", code)
        return True
    if existing is None:
        _release_render_reservation(p, ram, disk)
    ckpt.pop("render_retries", None)

    # Event-Ergebnis im Checkpoint persistieren (Kursor/gerenderte IDs),
    # damit Resume/Retry bereits erfolgte Proposals nicht erneut erzeugt.
    ckpt["render_cursor"] = cursor + 1
    rendered = ckpt.get("rendered")
    if not isinstance(rendered, list):
        rendered = []
    rendered.append({
        "candidate_id": result["candidate_id"],
        "revision_id": result["revision_id"],
        "proposal_id": result["proposal_id"],
        "start_frame": start,
        "end_frame": end,
        "reused": existing is not None,
    })
    ckpt["rendered"] = rendered
    conn.execute(
        "UPDATE job SET checkpoint_json=? WHERE id=?",
        (_dumps(ckpt), job["id"]),
    )
    # Weitere Events offen: naechster Tick rendert das naechste Event.
    if cursor + 1 < len(events):
        return True
    # Alle Events dieses Jobs gerendert; Job success (Commit vorhanden,
    # Artifact published durch cuts.cut). Adoption bleibt Review (kein auto
    # accept).
    now = _clock()
    conn.execute(
        "UPDATE job_attempt SET state='succeeded', ended_at=?, result_json=? "
        "WHERE attempt_uuid=? AND state='running'",
        (now, _dumps({"revision_id": result["revision_id"],
                      "proposal_id": result["proposal_id"],
                      "candidate_id": result["candidate_id"]}), attempt_uuid),
    )
    conn.execute(
        "UPDATE job SET state='succeeded', error_code=NULL WHERE id=?",
        (job["id"],),
    )
    _transition_item(p, job["batch_item_id"], "succeeded", _completion_note(ckpt, events))
    return True


_LOG = logging.getLogger("foley.batch")
# Fehler eines Renders, die am Rechner liegen und einen neuen Versuch lohnen.
_RENDER_TRANSIENT = frozenset({"TOOL_TIMEOUT", "DECODE_TIMEOUT", "TOOL_FAILED"})
RENDER_RETRIES_MAX = 3

def _completion_note(ckpt: Mapping[str, Any], events: list) -> Optional[str]:
    """Hinweis an einem erfolgreich beendeten Item (``error_code``), sonst None.

    Fand die Analyse mehr Ereignisse, als ein Lauf uebernimmt (``MAX_EVENTS``
    im Worker), ist die Quelle fertig, aber nicht vollstaendig geschnitten.
    Das wurde bisher still gekappt.
    """
    try:
        total = int(ckpt.get("event_total") or 0)
    except (TypeError, ValueError):
        total = 0
    return "EVENTS_TRUNCATED" if total > len(events) else None


def _existing_auto_clip(conn: Any, assignment_id: str, track_id: str,
                        start: int, end: int,
                        recipe: Mapping[str, Any]) -> Optional[dict[str, Any]]:
    """Aktiver automatischer Clip mit genau diesen Grenzen und diesem Rezept."""
    try:
        full = _rendering.recipe_from_params(recipe)
    except ValueError:
        return None
    recipe_hash = _lib_contracts.canonical_hash({"version": "recipe_v1", "recipe": dict(full)})
    row = conn.execute(
        "SELECT c.id AS candidate_id, r.id AS revision_id FROM candidate c "
        "JOIN revision r ON r.id=c.current_revision_id "
        "WHERE c.assignment_id=? AND c.lifecycle='active' AND r.track_id=? "
        "AND r.start_frame=? AND r.end_frame_exclusive=? AND r.origin='auto' "
        "AND r.recipe_hash=? ORDER BY c.created_at LIMIT 1",
        (assignment_id, track_id, start, end, recipe_hash),
    ).fetchone()
    if row is None:
        return None
    return {"candidate_id": row["candidate_id"], "revision_id": row["revision_id"],
            "proposal_id": None}


# Kurze Standard-Fades fuer automatische Schnitte (Millisekunden).
AUTO_FADE_IN_MS = 2
AUTO_FADE_OUT_MS = 5


def _auto_recipe(ev: Mapping[str, Any], rate: int, frames: int) -> dict[str, Any]:
    """Render-Rezept fuer einen automatisch erkannten Schnitt.

    Ein harter Schnitt klickt, sobald an der Schnittkante Signal anliegt.
    Jeder automatische Schnitt bekommt deshalb 2 ms Fade-in und 5 ms
    Fade-out (die Anfangswerte aus dem Masterkonzept). Die Analyse liefert, wie viele Frames an beiden Enden kein
    Nutzsignal enthalten (``safe_pre``/``safe_tail``); liegt der Fade darin,
    bleibt der Klang unberuehrt und es gibt keine Warnung. Musste die Analyse
    mitten im Klang schneiden (Dateianfang/-ende, ueberlappende Ereignisse),
    ist der sichere Bereich 0: der Fade wird trotzdem angewendet und der
    Render meldet ``ATTACK_TAIL_RISK`` zum Anhoeren.

    Fade-Laengen zaehlen in Ausgabe-Frames (48 kHz).
    """
    out_rate = 48000

    def to_out(native: Any) -> int:
        try:
            value = int(native)
        except (TypeError, ValueError):
            return 0
        return max(0, value) * out_rate // rate

    out_frames = max(1, frames * out_rate // rate)
    fade_in = AUTO_FADE_IN_MS * out_rate // 1000
    fade_out = AUTO_FADE_OUT_MS * out_rate // 1000
    if fade_in + fade_out >= out_frames:
        # Sehr kurzer Schnitt: Fades anteilig kuerzen statt weglassen.
        fade_in = out_frames // 8
        fade_out = out_frames // 4
    return {
        "container": "wav",
        "fade_in": fade_in,
        "fade_out": fade_out,
        "safe_pre": min(to_out(ev.get("safe_pre")), out_frames),
        "safe_tail": min(to_out(ev.get("safe_tail")), out_frames),
    }


def _abort_running_attempts(p: Any, job_id: str, code: str) -> None:
    p.db.execute(
        "UPDATE job_attempt SET state='failed', ended_at=?, result_json=? "
        "WHERE job_id=? AND state='running'",
        (_clock(), _dumps({"code": code}), job_id),
    )
    p.db.execute(
        "UPDATE job SET state='failed', error_code=? WHERE id=?",
        (code, job_id),
    )


def _cut_error_code(exc: BaseException) -> str:
    if isinstance(exc, subprocess.TimeoutExpired):
        return "TOOL_TIMEOUT"
    text = str(exc)
    if text and re.fullmatch(r"[A-Z0-9_]+", text):
        return text
    return "RENDER_FAILED"


# ---------------------------------------------------------------------------
# Dispatch-Hauptschleife (tick)
# ---------------------------------------------------------------------------

def tick(p: Any, tools: Mapping[str, str]) -> dict[str, Any]:
    """Ein Controller-Pump. Kein Sleep; non-blocking Poll der Worker."""
    rt = _rt(p)
    if rt.closed:
        return {"started": 0, "resulted": 0, "rendered": 0, "error": None}

    # 1) Watchdog: bei Shutdown/Neustart bereits laufende Laeufe nicht
    #    verlaengern; Recovery wird einmalig beim ersten Tick/Handle
    #    aufgerufen.
    if not getattr(p, "_recovery_done", False):
        try:
            _recovery.reconcile_after_crash(p)
        finally:
            setattr(p, "_recovery_done", True)

    now = time.time()
    # Cancel-/Pause-Pruefung fuer aktive Jobs.
    try:
        batches = p.db.execute(
            "SELECT id, state FROM batch WHERE project_id=? "
            "AND state IN ('running','queued','paused','pausing','cancelling',"
            "'interrupted','draft','cancelled','completed',"
            "'completed_with_issues')",
            (p.id,),
        ).fetchall()
    except Exception:
        batches = []

    # Fuer Dispatch nur aktiv laufende Batches; uebrige Zustaende nur fuer
    # Cancel-/Pause-Finalisierung einzelner Worker.
    dispatch_batches = {row["id"]: row["state"] for row in batches
                        if row["state"] in ("queued", "running")
                        or row["state"] == "interrupted"}
    all_states = {row["id"]: row["state"] for row in batches}

    # Aktive Jobs bewerten (Cancel/Pause).
    for job in list(rt.active.values()):
        bstate = all_states.get(job.batch_id)
        if bstate in ("cancelling",) or bstate is None:
            if job.phase == "running":
                job.phase = "stopping"
                rt.cancel_deadline[job.job_id] = now + CANCEL_GRACE_SECONDS
            deadline = rt.cancel_deadline.get(job.job_id, now)
            if now >= deadline:
                _terminate_process(job)
                _release_reservation(job)
                rt.active.pop(job.job_id, None)
                rt.cancel_deadline.pop(job.job_id, None)
                _detach_worker_for(rt, job, kill=True, recycle=True)
                _finalize_stopped(p, job, batch_state=bstate)
            # Waehrend der Grace kein Pipe-Read, damit das Ergebnis nach
            # Cancel nicht mehr verarbeitet wird.
            continue
        if bstate in ("paused", "pausing"):
            # Pause laesst den aktiven Worker weiterlaufen (kein Kill); sein
            # Ergebnis wird gepuffert bis Resume. Wir lesen die Pipe weiter,
            # verarbeiten das Ergebnis aber erst nach Resume.
            obj = _workers.read_result(job.conn, POLL_BUDGET, proc=job.proc)
            _handle_result(p, rt, job, obj)
            continue
        obj = _workers.read_result(job.conn, POLL_BUDGET, proc=job.proc)
        _handle_result(p, rt, job, obj)

    # 2) Dispatch: bis zu 2 aktive Worker.
    started = 0
    for batch_id, state in dispatch_batches.items():
        if state not in ("queued", "running"):
            continue
        if state == "queued":
            # Automatischer Uebergang queued->running (falls kein Cancel).
            with p.transaction() as tx:
                tx.execute(
                    "UPDATE batch SET state='running' WHERE id=? AND state='queued'",
                    (batch_id,),
                )
        active_limit = min(MAX_ACTIVE_WORKERS, max(1, _sched.current_cpu_workers()))
        while len(rt.active) < active_limit:
            batch_row = _load_batch(p.db, batch_id)
            if not _start_analysis(p, tools, batch_row):
                break
            started += 1

    # 3) Render: pro Tick hoechstens ein Proposal (ein Event); mehrere Events
    #    desselben Jobs werden ueber mehrere Ticks abgearbeitet.
    rendered = 0
    pending_budget = len(rt.render_pending)
    attempted = 0
    while rt.render_pending and rendered < 1 and attempted < pending_budget:
        job_id = rt.render_pending.pop(0)
        attempted += 1
        # Abgebrochene/pausierte Batches duerfen keine Proposals erzeugen;
        # pausierte Jobs bleiben pending und rotieren ans Ende der Liste.
        blocked = p.db.execute(
            "SELECT b.state FROM job j JOIN batch_item bi ON bi.id=j.batch_item_id "
            "JOIN batch b ON b.id=bi.batch_id WHERE j.id=?",
            (job_id,),
        ).fetchone()
        if blocked is not None and blocked["state"] in ("paused", "pausing"):
            rt.render_pending.append(job_id)
            continue
        if blocked is not None and blocked["state"] in (
                "cancelling", "cancelled", "interrupted"):
            _cancel_render_job(p, job_id, code="CANCELLED"
                               if blocked["state"] in ("cancelling", "cancelled")
                               else "PAUSED")
            continue
        try:
            done = _render_one(p, tools, job_id)
        except Exception as exc:  # noqa: BLE001
            code = _cut_error_code(exc)
            row = p.db.execute(
                "SELECT batch_item_id FROM job WHERE id=?", (job_id,),
            ).fetchone()
            if row is not None:
                _transition_item(p, row["batch_item_id"], "failed", code)
            _abort_running_attempts(p, job_id, code)
            rendered += 1
            continue
        if done:
            # Ein Event-Batch-Tick: Job bleibt in render_pending, solange
            # weitere Events offen sind. _render_one signalisiert dies via
            # "Job noch nicht succeeded", indem der Job-State nicht auf
            # succeeded wechselt.
            job_state = p.db.execute(
                "SELECT state FROM job WHERE id=?", (job_id,),
            ).fetchone()
            if job_state is not None and job_state["state"] in (
                    "succeeded", "failed", "cancelled", "interrupted"):
                pass
            else:
                rt.render_pending.append(job_id)
            rendered += 1
        else:
            # Admission blockiert; Job bleibt pending, naechster Tick erneut.
            rt.render_pending.append(job_id)
            break

    # 4) Batch-Endzustand pruefen (auch cancelling, damit es nach
    #    Beendigung der aktiven Worker finalisiert wird).
    for batch_id, state in all_states.items():
        if state not in ("running", "queued", "cancelling"):
            continue
        _settle_batch(p, batch_id)

    return {"started": started, "resulted": 0, "rendered": rendered,
            "active": len(rt.active), "error": None}


def _finalize_stopped(p: Any, job: _ActiveJob, *, batch_state: Optional[str]) -> None:
    """Setzt Job/Attempt/Item nach Cancel/Pause auf konsistenten Endzustand."""
    try:
        code = "CANCELLED" if batch_state in ("cancelling", "cancelled") else "PAUSED"
        state = "cancelled" if code == "CANCELLED" else "interrupted"
        with p.transaction() as tx:
            tx.execute(
                "UPDATE job_attempt SET state=?, ended_at=? "
                "WHERE attempt_uuid=? AND state='running'",
                (state, _clock(), job.attempt_uuid),
            )
            tx.execute(
                "UPDATE job SET state=?, error_code=? WHERE id=?",
                (state, code, job.job_id),
            )
            tx.execute(
                "UPDATE batch_item SET state=?, error_code=? WHERE id=?",
                (state, code, job.batch_item_id),
            )
    except Exception:
        # Kein DB-Schreibfehler soll Worker-Aufraeumen verhindern; der
        # naechste Recovery-Lauf reconcilen die Zustaende erneut.
        pass


def _cancel_render_job(p: Any, job_id: str, *, code: str) -> None:
    """Bricht ausstehende Render-/Analyse-Jobs eines Items sauber ab."""
    state = "cancelled" if code == "CANCELLED" else "interrupted"
    conn = p.db
    row = conn.execute(
        "SELECT batch_item_id FROM job WHERE id=?", (job_id,),
    ).fetchone()
    if row is None:
        return
    with p.transaction() as tx:
        tx.execute(
            "UPDATE job_attempt SET state=?, ended_at=? "
            "WHERE job_id=? AND state='running'",
            (state, _clock(), job_id),
        )
        tx.execute(
            "UPDATE job SET state=?, error_code=? WHERE id=? AND state='running'",
            (state, code, job_id),
        )
        tx.execute(
            "UPDATE batch_item SET state=?, error_code=? WHERE id=? AND state='running'",
            (state, code, row["batch_item_id"]),
        )


def _settle_batch(p: Any, batch_id: str) -> None:
    conn = p.db
    counts = _count_items(conn, batch_id)
    if counts["queued"] > 0 or counts["running"] > 0:
        return
    batch = _load_batch(conn, batch_id)
    if batch["state"] == "cancelling":
        new_state = "cancelled"
    elif counts["failed"] > 0:
        new_state = "completed_with_issues"
    elif counts["succeeded"] > 0:
        new_state = "completed"
    else:
        new_state = "completed_with_issues"
    with p.transaction() as tx:
        tx.execute(
            "UPDATE batch SET state=?, finished_at=? WHERE id=? "
            "AND state IN ('running','cancelling','queued')",
            (new_state, _clock(), batch_id),
        )
        # Beim Cancel alle noch offenen Items als cancelled markieren, damit
        # ``cancelling`` zuverlaessig in ``cancelled`` uebergeht.
        if new_state == "cancelled":
            tx.execute(
                "UPDATE batch_item SET state='cancelled', error_code='CANCELLED' "
                "WHERE batch_id=? AND state IN ('queued','interrupted')",
                (batch_id,),
            )
    # Beim Abschluss eines cancelled/pausierten Batches laufende Renders
    # ebenfalls als Endzustand markieren, damit keine Reset-haengenden
    # Running-Items verbleiben.
    stalled = conn.execute(
        "SELECT id, batch_item_id FROM job WHERE batch_item_id IN "
        "(SELECT id FROM batch_item WHERE batch_id=? AND state='running') "
        "AND state='running'",
        (batch_id,),
    ).fetchall()
    for row in stalled:
        _abort_running_attempts(p, row["id"], "INTERRUPTED")
        _transition_item(p, row["batch_item_id"], "interrupted", "INTERRUPTED")


# ---------------------------------------------------------------------------
# Public dispatch
# ---------------------------------------------------------------------------

def handle(p: Any, tools: Mapping[str, str], method: str,
           q: Mapping[str, Any]) -> dict[str, Any]:
    if method not in METHODS:
        raise ValueError("UNKNOWN_METHOD")
    if not isinstance(q, Mapping):
        raise ValueError("BAD_PARAMS")
    # Recovery ist auch auf Handle-Ebene idempotent.
    if not getattr(p, "_recovery_done", False):
        try:
            _recovery.reconcile_after_crash(p)
        finally:
            setattr(p, "_recovery_done", True)
    if method == "batch.create":
        token = _require_token(q)
        return _create(p, q, token)
    if method == "batch.start":
        token = _require_token(q)
        return _start(p, q, token)
    if method == "batch.pause":
        token = _require_token(q)
        return _pause(p, q, token)
    if method in ("batch.start", "batch.resume", "batch.retry"):
        # Ein ausdruecklicher Neustart durch den Nutzer: jedes Item hat wieder
        # Anspruch auf seine automatische Wiederholung.
        _rt(p).auto_retries.clear()
    if method == "batch.resume":
        token = _require_token(q)
        return _resume(p, q, token)
    if method == "batch.cancel":
        # Cancellation signalisiert zuerst; ``tick`` beendet nach Grace.
        token = _require_token(q)
        return _cancel(p, q, token)
    if method == "batch.retry":
        token = _require_token(q)
        return _retry(p, q, token)
    if method == "batch.status":
        return _read_status(p, q)
    if method == "batch.list":
        return _read_list(p, q)
    raise ValueError("UNKNOWN_METHOD")


__all__ = ["METHODS", "handle", "tick", "shutdown"]
