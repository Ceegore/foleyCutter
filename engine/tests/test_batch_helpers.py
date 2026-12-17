"""Batch-JSON, Worker-Lebenszyklus, Validatoren und DB-Helfer."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from foley_engine import batch


@pytest.mark.parametrize("value", [None, "x", 1, "{"])
def test_loads_paths(value):
    if value is None:
        assert batch._loads(value) is None
    else:
        with pytest.raises(ValueError, match="DB_JSON_INVALID"):
            batch._loads(value)


def test_shutdown_active_jobs_and_failure(monkeypatch):
    calls = []
    monkeypatch.setattr(batch, "_terminate_process",
                        lambda job: calls.append(("term", job)))
    monkeypatch.setattr(batch, "_release_reservation",
                        lambda job: calls.append(("release", job)))
    monkeypatch.setattr(batch, "_stop_worker", lambda *a, **k: None)

    class Tx:
        def __enter__(self):
            raise RuntimeError("db")

        def __exit__(self, *a):
            return False

    job = SimpleNamespace(job_id="j1")
    worker = SimpleNamespace()
    rt = batch._BatchRuntime(active={"j1": job}, workers=[worker])
    p = SimpleNamespace(id="shutdown-test", transaction=lambda: Tx())
    batch._RUNTIME[p.id] = rt
    batch.shutdown(p)
    assert p.id not in batch._RUNTIME
    assert calls == [("term", job), ("release", job)]
    assert rt.closed is True and rt.workers == []


def test_terminate_worker_and_process(monkeypatch):
    class Proc:
        def __init__(self, alive=True):
            self.alive = alive
            self.joined = []

        def is_alive(self):
            return self.alive

        def terminate(self):
            raise OSError("term")

        def kill(self):
            raise ValueError("kill")

        def join(self, timeout=None):
            self.joined.append(timeout)

    proc = Proc()
    batch._terminate_worker(proc, timeout=0.1)
    assert 0.1 in proc.joined and 2.0 in proc.joined

    class ProcDieOnAlive:
        def __init__(self):
            self.n = 0

        def is_alive(self):
            self.n += 1
            raise OSError("alive")

        def join(self, timeout=None):
            pass

    batch._terminate_worker(ProcDieOnAlive())
    batch._terminate_worker(SimpleNamespace(is_alive=lambda: False))
    batch._terminate_worker(None)

    calls = []

    class Conn:
        def close(self):
            raise ValueError("close")

    monkeypatch.setattr(batch, "_terminate_worker",
                        lambda *a, **k: calls.append(a))
    batch._terminate_process(SimpleNamespace(conn=Conn(), proc="p"))
    assert calls


def test_worker_selection_and_dispatch(monkeypatch):
    stopped = []
    removed = []
    monkeypatch.setattr(batch, "_stop_worker",
                        lambda *a, **k: stopped.append(a))
    monkeypatch.setattr(batch, "_remove_worker",
                        lambda *a, **k: removed.append(a))
    dead = SimpleNamespace(dead=True, task=None)
    busy = SimpleNamespace(dead=False, task=object())
    old = SimpleNamespace(dead=False, task=None, jobs_done=30, max_jobs=24)
    gone = SimpleNamespace(dead=False, task=None, jobs_done=0, max_jobs=24)
    alive = SimpleNamespace(dead=False, task=None, jobs_done=0, max_jobs=24,
                            conn=SimpleNamespace())
    monkeypatch.setattr(batch, "_is_worker_alive",
                        lambda w: w is not gone)
    rt = batch._BatchRuntime(workers=[dead, busy, old, gone, alive])
    assert batch._select_idle_worker(rt) is alive
    assert len(stopped) == 2 and len(removed) == 2
    assert batch._select_idle_worker(
        batch._BatchRuntime(workers=[dead])) is None
    monkeypatch.undo()

    class Proc:
        def is_alive(self):
            raise OSError("x")

    assert batch._is_worker_alive(SimpleNamespace(proc=Proc())) is False

    monkeypatch.setattr(batch, "_is_worker_alive", lambda w: False)
    assert batch._dispatch_task(alive, object()) is False
    monkeypatch.setattr(batch, "_is_worker_alive", lambda w: True)
    monkeypatch.setattr(batch._workers, "send_task", lambda *a: False)
    job = SimpleNamespace(payload={})
    assert batch._dispatch_task(alive, job) is False
    monkeypatch.setattr(batch._workers, "send_task", lambda *a: True)
    assert batch._dispatch_task(alive, job) is True
    assert alive.task is job


def test_stop_detach_and_worker_alive(monkeypatch):
    monkeypatch.setattr(batch._workers, "send_bye",
                        lambda *a: (_ for _ in ()).throw(ValueError("x")))
    class Conn:
        def close(self):
            raise ValueError("x")

    class Proc:
        def __init__(self):
            self.n = 0
            self.killed = False

        def is_alive(self):
            self.n += 1
            return self.n < 3

        def terminate(self):
            pass

        def kill(self):
            self.killed = True

        def join(self, timeout=None):
            pass

    proc = Proc()
    worker = batch._WarmWorker(proc=proc, conn=Conn(), project_root="r")
    batch._stop_worker(worker, graceful=True, wait=False)
    assert worker.dead and proc.killed

    terminated = []
    monkeypatch.setattr(batch, "_terminate_worker",
                        lambda *a, **k: terminated.append(a))
    w = batch._WarmWorker(proc=SimpleNamespace(), conn=Conn(),
                          project_root="r")
    batch._stop_worker(w, graceful=False, wait=True)
    assert terminated

    class RaiseProc:
        def is_alive(self):
            raise OSError("x")

    w2 = batch._WarmWorker(proc=RaiseProc(), conn=Conn(), project_root="r")
    batch._stop_worker(w2, graceful=False, wait=False)

    job = SimpleNamespace()
    no_worker = batch._BatchRuntime()
    assert batch._detach_worker_for(no_worker, job, kill=False,
                                    recycle=False) is None
    stops = []
    monkeypatch.setattr(batch, "_stop_worker", lambda *a, **k: stops.append(a))
    rt = batch._BatchRuntime()
    w3 = batch._WarmWorker(proc=SimpleNamespace(), conn=SimpleNamespace(),
                           project_root="r", task=job)
    rt.workers.append(w3)
    batch._detach_worker_for(rt, job, kill=True, recycle=False)
    assert rt.workers == [] and stops

    removed = []
    monkeypatch.setattr(batch, "_remove_worker",
                        lambda rt, w: removed.append(w))
    monkeypatch.setattr(batch, "_terminate_worker", lambda *a, **k: None)
    rt.workers.append(w3)
    w3.task = job
    batch._detach_worker_for(rt, job, kill=False, recycle=True)
    assert removed and w3.dead and not w3.task

    rt.workers.append(w3)
    w3.task = job
    batch._detach_worker_for(rt, job, kill=False, recycle=False)
    assert rt.workers and not w3.task


def test_count_items_unknown_state():
    conn = SimpleNamespace(execute=lambda *a: SimpleNamespace(
        fetchall=lambda: [{"state": "weird", "n": 2}]))
    counts = batch._count_items(conn, "b1")
    assert counts["total"] == 2


def test_validators_and_load_batch():
    with pytest.raises(ValueError, match="BAD_MUTATION_TOKEN"):
        batch._require_token({})
    assert batch._require_token({"mutation_token": "t"}) == "t"
    with pytest.raises(ValueError, match="BAD_BATCH_ID"):
        batch._require_uuid({}, "batch_id")
    value = "00000000-0000-4000-8000-000000000001"
    assert batch._require_uuid({"batch_id": value}, "batch_id") == value
    assert batch._strip({"mutation_token": "t", "a": 1}) == {"a": 1}

    class Conn:
        def execute(self, *a, **k):
            return SimpleNamespace(fetchone=lambda: None)

    with pytest.raises(ValueError, match="BATCH_NOT_FOUND"):
        batch._load_batch(Conn(), value)
