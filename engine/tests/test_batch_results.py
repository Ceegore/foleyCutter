"""Batch-Profil, Fehlerklassen, Attempt-Anlage, Results und Retry."""

from __future__ import annotations

import json
import time
from types import SimpleNamespace

import pytest

from foley_engine import batch


class _Cur:
    def __init__(self, row=None):
        self.row = row

    def fetchone(self):
        return self.row


class _DB:
    def __init__(self, rows=()):
        self.rows = list(rows)
        self.sql = []

    def execute(self, sql, params=None):
        self.sql.append(sql)
        row = self.rows.pop(0) if self.rows else None
        return _Cur(row)


def _job(**over):
    row = {"job_id": "j1", "attempt_uuid": "a1", "attempt_id": "at1",
           "batch_item_id": "i1", "batch_id": "b1", "assignment_id": "as1",
           "track_id": "t1", "profile": "general", "volume": ".",
           "ram_bytes": 1, "disk_bytes": 1, "started_at": time.time(),
           "proc": SimpleNamespace(join=lambda timeout=None: None),
           "conn": None, "payload": {}}
    row.update(over)
    return SimpleNamespace(**row)


def test_profile_and_error_classes():
    for rows, code in (
        ([None], "BATCH_NOT_FOUND"),
        ([{"snapshot_json": None}], "SNAPSHOT_INVALID"),
        ([{"snapshot_json": "[]"}], "SNAPSHOT_INVALID"),
        ([{"snapshot_json": json.dumps({"profile": "bad"})}],
         "SNAPSHOT_INVALID"),
    ):
        p = SimpleNamespace(db=_DB(rows))
        with pytest.raises(ValueError, match=code):
            batch._profile_of(p, "b1")
    p = SimpleNamespace(db=_DB([{"snapshot_json": json.dumps(
        {"profile": "general"})}]))
    assert batch._profile_of(p, "b1") == "general"

    assert batch._classify_error("WORKER_TIMEOUT") == "transient"
    assert batch._classify_error("WORKER_CRASH") == "transient"
    assert batch._classify_error("MEMORY") == "oom"
    assert batch._classify_error("NO_EVENTS") == "permanent"
    assert batch._classify_error("OTHER") == "unknown"


def test_begin_attempt_running_and_new():
    p = SimpleNamespace(id="p1", epoch=1,
                        db=_DB([{"id": "j1", "state": "running",
                                 "attempt_no": 1}]))
    with pytest.raises(ValueError, match="JOB_ALREADY_RUNNING"):
        batch._begin_attempt(p, batch_id="b1", batch_item_id="i1",
                             assignment_id="a1", profile="general")
    p = SimpleNamespace(id="p1", epoch=1, db=_DB([None]))
    batch._begin_attempt(p, batch_id="b1", batch_item_id="i1",
                         assignment_id="a1", profile="general")


def test_fail_and_free_worker_lease_and_retry(monkeypatch):
    p = SimpleNamespace(id="p1", db=_DB([]), root=".")
    rt = batch._BatchRuntime()
    monkeypatch.setattr(batch, "_rt", lambda *a: rt)
    worker = SimpleNamespace()
    monkeypatch.setattr(batch, "_find_worker_by_task",
                        lambda *a: worker)
    stopped = []
    monkeypatch.setattr(batch, "_stop_worker",
                        lambda *a, **k: stopped.append(a))
    monkeypatch.setattr(batch, "_remove_worker", lambda *a: None)
    monkeypatch.setattr(batch._recovery, "publish_lease_check",
                        lambda *a, **k: {"valid": False})
    batch._fail_and_free(p, _job(), "WORKER_TIMEOUT", kind="transient")
    assert stopped and any("UPDATE batch_item" in sql for sql in p.db.sql)

    monkeypatch.setattr(batch, "_find_worker_by_task", lambda *a: None)
    monkeypatch.setattr(batch._recovery, "publish_lease_check",
                        lambda *a, **k: {"valid": True})
    # First transient failure of an item in this run: queued again.
    p.db = _DB([])
    batch._fail_and_free(p, _job(), "WORKER_TIMEOUT", kind="transient")
    assert any("next_retry_at" in sql for sql in p.db.sql)
    assert rt.auto_retries == {_job().batch_item_id: 1}
    # Second failure of the same item in the same run: final.
    p.db = _DB([])
    batch._fail_and_free(p, _job(), "WORKER_TIMEOUT", kind="transient")
    assert not any("next_retry_at" in sql for sql in p.db.sql)
    assert rt.auto_retries == {}
    # After the user asked for a retry the counter starts again, however many
    # attempts the job has had in its lifetime (attempt_no is not consulted).
    p.db = _DB([{"attempt_no": 7}])
    batch._fail_and_free(p, _job(), "MEMORY", kind="oom")
    assert any("next_retry_at" in sql for sql in p.db.sql)


def test_handle_result_timeout_protocol_and_lease(monkeypatch):
    def env():
        p = SimpleNamespace(id="p1", db=_DB([]), root=".")
        rt = batch._BatchRuntime()
        fail = []
        monkeypatch.setattr(batch, "_fail_and_free",
                            lambda *a, **k: fail.append(a))
        monkeypatch.setattr(batch, "_release_reservation", lambda *a: None)
        detached = []
        monkeypatch.setattr(batch, "_detach_worker_for",
                            lambda *a, **k: detached.append(a))
        terminated = []
        monkeypatch.setattr(batch, "_terminate_process",
                            lambda *a: terminated.append(a))
        return p, rt, fail, detached, terminated

    p, rt, fail, detached, terminated = env()
    job = _job(started_at=time.time() - batch.ANALYSIS_TIMEOUT - 1)
    rt.active[job.job_id] = job
    batch._handle_result(p, rt, job, {"kind": "timeout"})
    assert terminated and fail and detached
    assert job.job_id not in rt.active

    p, rt, fail, detached, terminated = env()
    job = _job(attempt_uuid="good")
    rt.active[job.job_id] = job
    batch._handle_result(p, rt, job, {"kind": "ok", "attempt_uuid": "bad"})
    assert fail and fail[0][2] == "WORKER_PROTOCOL"
    assert job.job_id not in rt.active

    p, rt, fail, detached, terminated = env()
    job = _job()
    rt.active[job.job_id] = job
    monkeypatch.setattr(batch, "_find_worker_by_task", lambda *a: None)
    monkeypatch.setattr(batch._recovery, "publish_lease_check",
                        lambda *a, **k: {"valid": False})
    batch._handle_result(p, rt, job, {"kind": "ok",
                                      "attempt_uuid": "a1"})
    assert any("UPDATE batch_item" in sql for sql in p.db.sql)

    p, rt, fail, detached, terminated = env()
    job = _job(proc=SimpleNamespace(
        join=lambda timeout=None: (_ for _ in ()).throw(OSError("x"))))
    rt.active[job.job_id] = job
    monkeypatch.setattr(batch, "_find_worker_by_task", lambda *a: None)
    monkeypatch.setattr(batch._recovery, "publish_lease_check",
                        lambda *a, **k: {"valid": False})
    batch._handle_result(p, rt, job, {"kind": "ok",
                                      "attempt_uuid": "a1"})


def test_handle_result_worker_and_error_paths(monkeypatch):
    p = SimpleNamespace(id="p1", db=_DB([]), root=".")
    monkeypatch.setattr(batch, "_release_reservation", lambda *a: None)
    monkeypatch.setattr(batch._recovery, "publish_lease_check",
                        lambda *a, **k: {"valid": True})
    monkeypatch.setattr(batch, "_fail_and_free",
                        lambda *a, **k: None)
    job = _job()
    worker = SimpleNamespace(task=job, jobs_done=0, max_jobs=24)
    rt = batch._BatchRuntime(active={job.job_id: job})
    monkeypatch.setattr(batch, "_find_worker_by_task", lambda *a: worker)
    monkeypatch.setattr(batch, "_is_worker_alive", lambda w: False)
    monkeypatch.setattr(batch, "_stop_worker", lambda *a, **k: None)
    monkeypatch.setattr(batch, "_remove_worker", lambda *a: None)
    batch._handle_result(p, rt, job, {"kind": "ok",
                                      "attempt_uuid": "a1"})

    for obj in (
        {"kind": "error", "attempt_uuid": "a1", "code": "WORKER_X"},
        {"kind": "ok", "attempt_uuid": "a1", "events": [],
         "sample_rate": 48000},
        {"kind": "ok", "attempt_uuid": "a1", "events": [{"x": 1}],
         "sample_rate": 0},
    ):
        job = _job()
        rt = batch._BatchRuntime(active={job.job_id: job})
        monkeypatch.setattr(batch, "_find_worker_by_task", lambda *a: None)
        batch._handle_result(p, rt, job, obj)

    job = _job()
    rt = batch._BatchRuntime(active={job.job_id: job},
                             render_pending=[job.job_id])
    monkeypatch.setattr(batch, "_find_worker_by_task", lambda *a: None)
    batch._handle_result(p, rt, job, {
        "kind": "ok", "attempt_uuid": "a1",
        "events": [{"x": 1}], "sample_rate": 48000,
    })
    assert rt.render_pending == [job.job_id]
