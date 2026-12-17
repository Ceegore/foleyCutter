"""Batch-tick: Recovery, aktive Jobs, Dispatch-Skip und Render-Pending."""

from __future__ import annotations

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
    def __init__(self, batches=(), blocked=None, item_row=None,
                 job_state=None):
        self.batches = batches
        self.blocked = blocked
        self.item_row = item_row
        self.job_state = job_state
        self.sql = []

    def execute(self, sql, params=None):
        self.sql.append(sql)
        if "SELECT id, state FROM batch WHERE project_id=?" in sql:
            return _Cur(rows=self.batches)
        if "SELECT b.state FROM job j JOIN batch_item" in sql:
            return _Cur(row=self.blocked)
        if "SELECT batch_item_id FROM job WHERE id=?" in sql:
            return _Cur(row=self.item_row)
        if "SELECT state FROM job WHERE id=?" in sql:
            return _Cur(row=self.job_state)
        return _Cur()


def _setup(monkeypatch, tmp_path, db):
    p = SimpleNamespace(id="tick-test", root=tmp_path, db=db,
                        _recovery_done=True)
    rt = batch._BatchRuntime()
    monkeypatch.setattr(batch, "_rt", lambda *a: rt)
    return p, rt


def test_tick_closed_recovery_and_unknown(monkeypatch, tmp_path):
    p, rt = _setup(monkeypatch, tmp_path, _DB())
    rt.closed = True
    assert batch.tick(p, {})["started"] == 0

    p, rt = _setup(monkeypatch, tmp_path, _DB())
    p._recovery_done = False
    monkeypatch.setattr(batch._recovery, "reconcile_after_crash",
                        lambda *a: (_ for _ in ()).throw(RuntimeError("x")))
    with pytest.raises(RuntimeError):
        batch.tick(p, {})
    assert p._recovery_done is True

    p = SimpleNamespace(db=_DB(), _recovery_done=True)
    with pytest.raises(ValueError, match="UNKNOWN_METHOD"):
        batch.handle(p, {}, "unknown", {})


def test_tick_paused_active_and_interrupted_skip(monkeypatch, tmp_path):
    p, rt = _setup(monkeypatch, tmp_path, _DB(
        batches=[{"id": "b1", "state": "paused"}]))
    job = SimpleNamespace(batch_id="b1", job_id="j1", phase="running",
                          conn=None, proc=None)
    rt.active["j1"] = job
    monkeypatch.setattr(batch._workers, "read_result", lambda *a, **k: {})
    handled = []
    monkeypatch.setattr(batch, "_handle_result",
                        lambda *a: handled.append(a))
    tick = batch.tick(p, {})
    assert handled and tick["started"] == 0

    p, rt = _setup(monkeypatch, tmp_path, _DB(
        batches=[{"id": "b1", "state": "interrupted"}]))
    batch.tick(p, {})
    assert any("FROM batch WHERE project_id" in sql for sql in p.db.sql)


def test_tick_render_pending_blocked_and_done(monkeypatch, tmp_path):
    p, rt = _setup(monkeypatch, tmp_path, _DB(blocked={"state": "paused"}))
    rt.render_pending = ["j1"]
    batch.tick(p, {})
    assert rt.render_pending == ["j1"]

    cancelled = []
    monkeypatch.setattr(batch, "_cancel_render_job",
                        lambda *a, **k: cancelled.append(a))
    p, rt = _setup(monkeypatch, tmp_path, _DB(
        blocked={"state": "cancelling"}))
    rt.render_pending = ["j1"]
    batch.tick(p, {})
    assert cancelled

    p, rt = _setup(monkeypatch, tmp_path, _DB(blocked=None))
    rt.render_pending = ["j1"]
    monkeypatch.setattr(batch, "_render_one", lambda *a: False)
    batch.tick(p, {})
    assert rt.render_pending == ["j1"]

    p, rt = _setup(monkeypatch, tmp_path, _DB(
        blocked=None, job_state={"state": "running"}))
    rt.render_pending = ["j1"]
    monkeypatch.setattr(batch, "_render_one", lambda *a: True)
    batch.tick(p, {})
    assert rt.render_pending == ["j1"]


def test_tick_render_exception_and_mark_failed(monkeypatch, tmp_path):
    p, rt = _setup(monkeypatch, tmp_path, _DB(
        blocked=None, item_row={"batch_item_id": "i1"}))
    rt.render_pending = ["j1"]
    monkeypatch.setattr(batch, "_render_one",
                        lambda *a: (_ for _ in ()).throw(ValueError("bad")))
    calls = []
    monkeypatch.setattr(batch, "_transition_item",
                        lambda *a: calls.append(a))
    monkeypatch.setattr(batch, "_abort_running_attempts",
                        lambda *a: calls.append(a))
    batch.tick(p, {})
    assert calls

    p, rt = _setup(monkeypatch, tmp_path, _DB(blocked=None, item_row=None))
    rt.render_pending = ["j1"]
    monkeypatch.setattr(batch, "_render_one",
                        lambda *a: (_ for _ in ()).throw(ValueError("bad")))
    calls.clear()
    batch.tick(p, {})
    assert calls


def test_tick_db_error_falls_back(monkeypatch, tmp_path):
    class BadDB:
        def execute(self, *a, **k):
            raise RuntimeError("db")

    p = SimpleNamespace(id="tick-bad", root=tmp_path, db=BadDB(),
                        _recovery_done=True)
    rt = batch._BatchRuntime()
    monkeypatch.setattr(batch, "_rt", lambda *a: rt)
    result = batch.tick(p, {})
    assert result["started"] == 0


def test_mark_failed(tmp_path):
    db = _DB()
    p = SimpleNamespace(db=db, root=tmp_path)
    batch._mark_failed(p, "i1", "X")
    assert any("UPDATE batch_item" in sql for sql in db.sql)
