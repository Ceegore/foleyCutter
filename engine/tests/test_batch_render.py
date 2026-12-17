"""Batch-Render, Abbruch, Finalize, Settle und Dispatch."""

from __future__ import annotations

import json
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


class _RDB:
    def __init__(self, **kw):
        self.kw = kw
        self.sql = []

    def execute(self, sql, params=None):
        self.sql.append(sql)
        if "SELECT id, stage, state, checkpoint_json" in sql:
            return _Cur(row=self.kw.get("job"))
        if "SELECT id FROM job_attempt" in sql:
            return _Cur(row=self.kw.get("active"))
        if "SELECT state FROM batch WHERE id=(SELECT batch_id FROM batch_item" in sql:
            return _Cur(row=self.kw.get("paused"))
        if "SELECT assignment_id FROM batch_item" in sql:
            return _Cur(row=self.kw.get("item"))
        if "FROM assignment a" in sql:
            return _Cur(row=self.kw.get("track"))
        if "SELECT b.snapshot_json FROM batch b JOIN batch_item" in sql:
            return _Cur(row=self.kw.get("snapshot"))
        if "SELECT id, batch_item_id FROM job" in sql:
            return _Cur(rows=self.kw.get("stalled", []))
        return _Cur()


def _env(monkeypatch, tmp_path, **kw):
    db = _RDB(**kw)
    p = SimpleNamespace(root=tmp_path, db=db)
    monkeypatch.setattr(batch._sched, "estimate_render_ram", lambda *a: 1)
    monkeypatch.setattr(batch._sched, "estimate_render_disk", lambda *a: 1)
    monkeypatch.setattr(batch._sched, "admit_render",
                        lambda *a, **k: SimpleNamespace(ok=True))
    monkeypatch.setattr(batch, "_release_render_reservation", lambda *a: None)
    return p, db


def _job(state="running", checkpoint=None, job_id="j1", item="i1"):
    return {"id": job_id, "state": state,
            "checkpoint_json": json.dumps(
                checkpoint if checkpoint is not None else {}),
            "batch_item_id": item}


def test_render_early_and_invalid_paths(monkeypatch, tmp_path):
    p, db = _env(monkeypatch, tmp_path, job=None)
    assert batch._render_one(p, {}, "j1") is True
    p, db = _env(monkeypatch, tmp_path, job=_job("queued"))
    assert batch._render_one(p, {}, "j1") is True

    calls = []
    monkeypatch.setattr(batch, "_transition_item",
                        lambda *a: calls.append(("t", a)))
    monkeypatch.setattr(batch, "_abort_attempt",
                        lambda *a: calls.append(("a", a)))
    monkeypatch.setattr(batch, "_abort_running_attempts",
                        lambda *a: calls.append(("r", a)))
    p, db = _env(monkeypatch, tmp_path,
                 job=_job(checkpoint=[]))
    assert batch._render_one(p, {}, "j1") is True

    p, db = _env(monkeypatch, tmp_path,
                 job=_job(checkpoint={"attempt_uuid": "u1", "events": []}),
                 active=None)
    assert batch._render_one(p, {}, "j1") is True

    p, db = _env(monkeypatch, tmp_path,
                 job=_job(checkpoint={"attempt_uuid": "u1", "events": []}),
                 active={"id": "at1"}, paused={"state": "paused"})
    assert batch._render_one(p, {}, "j1") is False

    p, db = _env(monkeypatch, tmp_path,
                 job=_job(checkpoint={"attempt_uuid": "u1", "events": []}),
                 active={"id": "at1"}, paused=None)
    assert batch._render_one(p, {}, "j1") is True


def test_render_cursor_and_item_track_errors(monkeypatch, tmp_path):
    monkeypatch.setattr(batch, "_transition_item", lambda *a: None)
    monkeypatch.setattr(batch, "_abort_attempt", lambda *a: None)
    events = [{"start_frame": 0, "end_frame": 1}]
    ckpt = {"attempt_uuid": "u1", "events": events, "render_cursor": "bad"}
    p, db = _env(monkeypatch, tmp_path, job=_job(checkpoint=ckpt),
                 active={"id": "at1"}, paused=None, item=None)
    assert batch._render_one(p, {}, "j1") is True

    ckpt = {"attempt_uuid": "u1", "events": events, "render_cursor": -1}
    p, db = _env(monkeypatch, tmp_path, job=_job(checkpoint=ckpt),
                 active={"id": "at1"}, paused=None, item=None)
    assert batch._render_one(p, {}, "j1") is True

    ckpt = {"attempt_uuid": "u1", "events": events, "render_cursor": 1}
    p, db = _env(monkeypatch, tmp_path, job=_job(checkpoint=ckpt),
                 active={"id": "at1"}, paused=None)
    assert batch._render_one(p, {}, "j1") is True

    ckpt = {"attempt_uuid": "u1", "events": events, "render_cursor": 0}
    p, db = _env(monkeypatch, tmp_path, job=_job(checkpoint=ckpt),
                 active={"id": "at1"}, paused=None,
                 item={"assignment_id": "a1"}, track=None)
    assert batch._render_one(p, {}, "j1") is True

    events[0] = {"end_frame": 1}
    p, db = _env(monkeypatch, tmp_path, job=_job(checkpoint=ckpt),
                 active={"id": "at1"}, paused=None,
                 item={"assignment_id": "a1"},
                 track={"id": "t1", "frame_count": 10, "channel_count": 1})
    assert batch._render_one(p, {}, "j1") is True
    events[0] = {"start_frame": 0, "end_frame": 0}
    p, db = _env(monkeypatch, tmp_path, job=_job(checkpoint=ckpt),
                 active={"id": "at1"}, paused=None,
                 item={"assignment_id": "a1"},
                 track={"id": "t1", "frame_count": 10, "channel_count": 1})
    assert batch._render_one(p, {}, "j1") is True


def test_render_admission_snapshot_and_cut(monkeypatch, tmp_path):
    monkeypatch.setattr(batch, "_transition_item", lambda *a: None)
    monkeypatch.setattr(batch, "_abort_attempt", lambda *a: None)
    events = [{"start_frame": 0, "end_frame": 1},
              {"start_frame": 1, "end_frame": 2}]
    ckpt = {"attempt_uuid": "u1", "events": events, "render_cursor": 0,
            "rendered": None}
    p, db = _env(monkeypatch, tmp_path, job=_job(checkpoint=ckpt),
                 active={"id": "at1"}, paused=None,
                 item={"assignment_id": "a1"},
                 track={"id": "t1", "frame_count": 10, "channel_count": 1},
                 snapshot=None)
    monkeypatch.setattr(batch._sched, "admit_render",
                        lambda *a, **k: SimpleNamespace(ok=False))
    assert batch._render_one(p, {}, "j1") is False

    p, db = _env(monkeypatch, tmp_path, job=_job(checkpoint=ckpt),
                 active={"id": "at1"}, paused=None,
                 item={"assignment_id": "a1"},
                 track={"id": "t1", "frame_count": 10, "channel_count": 1},
                 snapshot=None)
    monkeypatch.setattr(batch._cuts, "cut",
                        lambda *a: {"candidate_id": "c1",
                                    "revision_id": "r1",
                                    "proposal_id": "p1"})
    assert batch._render_one(p, {}, "j1") is True
    assert any("checkpoint_json" in sql for sql in db.sql)

    p, db = _env(monkeypatch, tmp_path, job=_job(checkpoint=ckpt),
                 active={"id": "at1"}, paused=None,
                 item={"assignment_id": "a1"},
                 track={"id": "t1", "frame_count": 10, "channel_count": 1},
                 snapshot={"snapshot_json": "[]"})
    assert batch._render_one(p, {}, "j1") is True

    ckpt2 = {**ckpt, "render_cursor": 0, "rendered": []}
    p, db = _env(monkeypatch, tmp_path, job=_job(checkpoint=ckpt2),
                 active={"id": "at1"}, paused=None,
                 item={"assignment_id": "a1"},
                 track={"id": "t1", "frame_count": 10, "channel_count": 1},
                 snapshot=None)
    monkeypatch.setattr(batch._cuts, "cut",
                        lambda *a: (_ for _ in ()).throw(ValueError("bad")))
    calls = []
    monkeypatch.setattr(batch, "_transition_item",
                        lambda *a: calls.append(a))
    monkeypatch.setattr(batch, "_abort_attempt",
                        lambda *a: calls.append(a))
    assert batch._render_one(p, {}, "j1") is True


def test_abort_cancel_settle_and_dispatch(monkeypatch, tmp_path):
    class DB:
        def __init__(self):
            self.sql = []
            self.row = {"batch_item_id": "i1"}

        def execute(self, sql, params=None):
            self.sql.append(sql)
            if "SELECT id, batch_item_id FROM job" in sql and self.row:
                return _Cur(row=self.row, rows=[self.row])
            return _Cur(row=self.row)

    p = SimpleNamespace(root=tmp_path, db=DB())
    batch._abort_running_attempts(p, "j1", "X")
    assert len(p.db.sql) == 2
    assert batch._cut_error_code("NO_EVENTS") == "NO_EVENTS"
    assert batch._cut_error_code("lowercase") == "RENDER_FAILED"

    class Tx:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, params=None):
            p.db.sql.append(sql)

    p = SimpleNamespace(root=tmp_path, db=DB(), transaction=lambda: Tx())
    p.db.row = None
    batch._cancel_render_job(p, "j1", code="CANCELLED")
    p.db.row = {"batch_item_id": "i1"}
    batch._cancel_render_job(p, "j1", code="PAUSED")
    assert any("UPDATE job_attempt" in sql for sql in p.db.sql)

    p = SimpleNamespace(root=tmp_path, db=DB(), transaction=lambda: Tx())
    monkeypatch.setattr(batch, "_count_items",
                        lambda *a: {"queued": 0, "running": 0,
                                    "failed": 0, "succeeded": 0})
    monkeypatch.setattr(batch, "_load_batch",
                        lambda *a: {"id": "b1", "state": "running"})
    p.db.row = {"id": "j1", "batch_item_id": "i1"}
    calls = []
    monkeypatch.setattr(batch, "_abort_running_attempts",
                        lambda *a: calls.append(a))
    monkeypatch.setattr(batch, "_transition_item",
                        lambda *a: calls.append(a))
    batch._settle_batch(p, "b1")
    assert calls

    p = SimpleNamespace(root=tmp_path, db=DB(), _recovery_done=True)
    with pytest.raises(ValueError, match="BAD_PARAMS"):
        batch.handle(p, {}, "batch.list", 1)
    monkeypatch.setattr(batch, "METHODS", frozenset({"bogus"}))
    with pytest.raises(ValueError, match="UNKNOWN_METHOD"):
        batch.handle(p, {}, "bogus", {})
    monkeypatch.setattr(batch, "METHODS", frozenset({"batch.log"}))
    with pytest.raises(ValueError, match="UNKNOWN_METHOD"):
        batch.handle(p, {}, "batch.log", {})

    class FailTx:
        def __enter__(self):
            raise RuntimeError("db")

        def __exit__(self, *a):
            return False

    p = SimpleNamespace(transaction=lambda: FailTx())
    batch._finalize_stopped(p, SimpleNamespace(attempt_uuid="u1",
                                               job_id="j1",
                                               batch_item_id="i1"),
                            batch_state="cancelling")
