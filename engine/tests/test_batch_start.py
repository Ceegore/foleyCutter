"""Batch-Startanalyse: Worker-Cleanup, Queued-Prüfung, Spawn/Dispatch-Fehler."""

from __future__ import annotations

import itertools
from types import SimpleNamespace

import pytest

from foley_engine import batch


class _Cur:
    def __init__(self, row=None, rows=None):
        self.row = row
        self.rows = rows or []

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.rows


class _DB:
    def __init__(self, queued=(), ones=()):
        self.queued = list(queued)
        self.ones = list(ones)
        self.sql = []

    def execute(self, sql, params=None):
        self.sql.append(sql)
        if "FROM batch_item bi WHERE bi.batch_id" in sql:
            return _Cur(rows=self.queued)
        return _Cur(row=self.ones.pop(0) if self.ones else None)


def _setup(monkeypatch, tmp_path, queued=(), ones=()):
    p = SimpleNamespace(id="start-test", root=tmp_path, db=_DB(queued, ones))
    rt = batch._BatchRuntime()
    monkeypatch.setattr(batch, "_rt", lambda *a: rt)
    monkeypatch.setattr(batch, "_profile_of", lambda *a: "general")
    monkeypatch.setattr(batch, "_resolve_audio",
                        lambda *a: (tmp_path / "a.wav", tmp_path / "s"))
    monkeypatch.setattr(batch, "_begin_attempt",
                        lambda *a, **k: ("j1", "u1", "at1"))
    monkeypatch.setattr(batch._sched, "admit_analysis",
                        lambda *a, **k: SimpleNamespace(ok=True))
    monkeypatch.setattr(batch._sched, "estimate_analysis_ram",
                        lambda *a: 1)
    monkeypatch.setattr(batch._sched, "estimate_analysis_disk",
                        lambda *a: 1)
    monkeypatch.setattr(batch._sched, "release", lambda *a, **k: None)
    monkeypatch.setattr(batch, "_select_idle_worker", lambda *a: None)
    monkeypatch.setattr(batch, "_is_worker_alive", lambda *a: True)
    monkeypatch.setattr(batch, "_stop_worker", lambda *a, **k: None)
    monkeypatch.setattr(batch, "_remove_worker", lambda *a: None)
    return p, rt, {"ffmpeg": "f", "ffprobe": "p"}


def test_start_closed_state_and_worker_caps(monkeypatch, tmp_path):
    p, rt, tools = _setup(monkeypatch, tmp_path)
    rt.closed = True
    assert batch._start_analysis(
        p, tools, {"id": "b1", "state": "queued"}) is None
    rt.closed = False
    assert batch._start_analysis(
        p, tools, {"id": "b1", "state": "completed"}) is None

    dead = SimpleNamespace(dead=False, task=None)
    monkeypatch.setattr(batch, "_is_worker_alive", lambda w: False)
    stopped = []
    monkeypatch.setattr(batch, "_stop_worker",
                        lambda *a, **k: stopped.append(a))
    monkeypatch.setattr(batch, "_remove_worker", lambda *a: None)
    rt.workers = [dead]
    with pytest.raises(ValueError, match="TOOL_MISSING"):
        batch._start_analysis(p, {}, {"id": "b1", "state": "queued"})
    assert stopped

    busy = SimpleNamespace(dead=False, task=object())
    idle = SimpleNamespace(dead=False, task=None,
                           jobs_done=0, max_jobs=24)
    monkeypatch.setattr(batch, "MAX_ACTIVE_WORKERS", 2)
    monkeypatch.setattr(batch, "_is_worker_alive", lambda w: True)
    rt.workers = [busy, idle, busy, busy]
    stopped.clear()
    with pytest.raises(ValueError, match="TOOL_MISSING"):
        batch._start_analysis(p, {}, {"id": "b1", "state": "queued"})
    assert stopped


def test_start_queued_skip_track_and_resolve(monkeypatch, tmp_path):
    row = {"id": "i1", "assignment_id": "as1", "batch_id": "b1"}
    p, rt, tools = _setup(monkeypatch, tmp_path, queued=[row])
    rt.active["j"] = SimpleNamespace(batch_item_id="i1")
    assert batch._start_analysis(
        p, tools, {"id": "b1", "state": "queued"}) is None

    p, rt, tools = _setup(monkeypatch, tmp_path, queued=[row],
                          ones=[{"x": 1}])
    assert batch._start_analysis(
        p, tools, {"id": "b1", "state": "queued"}) is None

    p, rt, tools = _setup(monkeypatch, tmp_path, queued=[row],
                          ones=[None, None])
    failed = []
    monkeypatch.setattr(batch, "_mark_failed",
                        lambda *a: failed.append(a))
    assert batch._start_analysis(
        p, tools, {"id": "b1", "state": "queued"}) is None
    assert failed == [(p, "i1", "TRACK_MISSING")]

    track = {"id": "t1", "frame_count": 10, "sample_rate": 48000,
             "channel_count": 1, "audio_hash": "a"}
    p, rt, tools = _setup(monkeypatch, tmp_path, queued=[row],
                          ones=[None, track])
    monkeypatch.setattr(batch, "_resolve_audio",
                        lambda *a: (_ for _ in ()).throw(ValueError("bad")))
    failed.clear()
    assert batch._start_analysis(
        p, tools, {"id": "b1", "state": "queued"}) is None
    assert failed[-1][2] == "ARTIFACT_PATH_INVALID"


def test_start_attempt_and_spawn_errors(monkeypatch, tmp_path):
    row = {"id": "i1", "assignment_id": "as1", "batch_id": "b1"}
    track = {"id": "t1", "frame_count": 10, "sample_rate": 48000,
             "channel_count": 1, "audio_hash": "a"}
    p, rt, tools = _setup(monkeypatch, tmp_path, queued=[row],
                          ones=[None, track])
    monkeypatch.setattr(batch, "_begin_attempt",
                        lambda *a, **k: (_ for _ in ()).throw(
                            ValueError("JOB_ALREADY_RUNNING")))
    failed = []
    monkeypatch.setattr(batch, "_mark_failed", lambda *a: failed.append(a))
    assert batch._start_analysis(
        p, tools, {"id": "b1", "state": "queued"}) is None
    assert failed[-1][2] == "JOB_ALREADY_RUNNING"

    p, rt, tools = _setup(monkeypatch, tmp_path, queued=[row],
                          ones=[None, track])
    monkeypatch.setattr(batch, "_spawn_worker",
                        lambda *a: (_ for _ in ()).throw(OSError("spawn")))
    monkeypatch.setattr(batch, "_abort_attempt", lambda *a: None)
    failed.clear()
    assert batch._start_analysis(
        p, tools, {"id": "b1", "state": "queued"}) is None
    assert failed[-1][2] == "WORKER_SPAWN_FAILED"

    worker = SimpleNamespace(proc="p", conn="c")
    p, rt, tools = _setup(monkeypatch, tmp_path, queued=[row],
                          ones=[None, track])
    monkeypatch.setattr(batch, "_spawn_worker", lambda *a: worker)
    monkeypatch.setattr(batch, "_dispatch_task",
                        lambda *a: (_ for _ in ()).throw(OSError("pipe")))
    monkeypatch.setattr(batch, "_abort_attempt", lambda *a: None)
    failed.clear()
    assert batch._start_analysis(
        p, tools, {"id": "b1", "state": "queued"}) is None
    assert failed[-1][2] == "WORKER_SPAWN_FAILED"


def test_start_dispatch_retry_paths(monkeypatch, tmp_path):
    row = {"id": "i1", "assignment_id": "as1", "batch_id": "b1"}
    track = {"id": "t1", "frame_count": 10, "sample_rate": 48000,
             "channel_count": 1, "audio_hash": "a"}

    worker = SimpleNamespace(proc="p", conn="c")
    p, rt, tools = _setup(monkeypatch, tmp_path, queued=[row],
                          ones=[None, track])
    monkeypatch.setattr(batch, "_select_idle_worker", lambda *a: worker)
    monkeypatch.setattr(batch, "_dispatch_task", lambda *a: False)
    spawn = [0]

    def spawn_fail(*a):
        spawn[0] += 1
        raise OSError("spawn")

    monkeypatch.setattr(batch, "_spawn_worker", spawn_fail)
    monkeypatch.setattr(batch, "_abort_attempt", lambda *a: None)
    failed = []
    monkeypatch.setattr(batch, "_mark_failed", lambda *a: failed.append(a))
    assert batch._start_analysis(
        p, tools, {"id": "b1", "state": "queued"}) is None
    assert spawn[0] == 1 and failed[-1][2] == "WORKER_SPAWN_FAILED"

    p, rt, tools = _setup(monkeypatch, tmp_path, queued=[row],
                          ones=[None, track])
    monkeypatch.setattr(batch, "_select_idle_worker", lambda *a: worker)
    calls = itertools.count()

    def dispatch(*a):
        if next(calls) == 0:
            return False
        raise OSError("pipe")

    monkeypatch.setattr(batch, "_dispatch_task", dispatch)
    monkeypatch.setattr(batch, "_spawn_worker", lambda *a: worker)
    failed.clear()
    assert batch._start_analysis(
        p, tools, {"id": "b1", "state": "queued"}) is None
    assert failed[-1][2] == "WORKER_SPAWN_FAILED"

    p, rt, tools = _setup(monkeypatch, tmp_path, queued=[row],
                          ones=[None, track])
    monkeypatch.setattr(batch, "_select_idle_worker", lambda *a: worker)
    successes = itertools.count()

    def dispatch_success(*a):
        return next(successes) > 0

    monkeypatch.setattr(batch, "_dispatch_task", dispatch_success)
    monkeypatch.setattr(batch, "_spawn_worker", lambda *a: worker)
    assert batch._start_analysis(
        p, tools, {"id": "b1", "state": "queued"}) == "i1"
