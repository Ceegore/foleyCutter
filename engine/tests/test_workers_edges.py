"""Unit-/Fehlerpfadtests fuer foley_engine.workers.

Die Tests ersetzen nur Pipe-/Prozessgrenzen durch Fakes; die echte Worker-
Logik (Signalprüfung, Event-Zusammenfassung, Ergebnis-Envelope, Protokoll)
laeuft im Modul.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from foley_engine import workers
from foley_engine.lib import media as lib_media
from foley_engine.lib import segment as lib_segment


class SendConn:
    def __init__(self, fail=None):
        self.fail = fail
        self.sent = []
        self.closed = 0

    def send_bytes(self, raw):
        if self.fail is not None:
            raise self.fail
        self.sent.append(raw)

    def close(self):
        self.closed += 1


class ReadConn:
    def __init__(self, *, poll_values=None, raws=None, poll_exc=None,
                 recv_exc=None):
        self.poll_values = list(poll_values or [])
        self.raws = list(raws or [])
        self.poll_exc = poll_exc
        self.recv_exc = recv_exc
        self.polls = []

    def poll(self, budget):
        self.polls.append(budget)
        if self.poll_exc is not None:
            raise self.poll_exc
        if self.poll_values:
            return self.poll_values.pop(0)
        return bool(self.raws)

    def recv_bytes(self, *_args):
        if self.recv_exc is not None:
            raise self.recv_exc
        if not self.raws:
            raise EOFError("leer")
        return self.raws.pop(0)


class FakeProc:
    def __init__(self, alive=True, exc=None):
        self.alive = alive
        self.exc = exc

    def is_alive(self):
        if self.exc is not None:
            raise self.exc
        return self.alive


class WorkerConn:
    def __init__(self, items=None, *, close_raises=False, poll_exc=None):
        self.items = list(items or [])
        self.close_raises = close_raises
        self.poll_exc = poll_exc
        self.polls = []
        self.sent = []
        self.closed = 0

    def poll(self, budget):
        self.polls.append(budget)
        if self.poll_exc is not None:
            raise self.poll_exc
        return bool(self.items)

    def recv_bytes(self, *_args):
        if not self.items:
            raise EOFError("leer")
        item = self.items.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    def send_bytes(self, raw):
        self.sent.append(raw)

    def close(self):
        self.closed += 1
        if self.close_raises:
            raise OSError("close")


class PipeEnd:
    def __init__(self):
        self.closed = 0

    def close(self):
        self.closed += 1


class CloseRaisesPipe(PipeEnd):
    def close(self):
        self.closed += 1
        raise OSError("close")


class SpawnProc:
    def __init__(self, start_exc=None):
        self.start_exc = start_exc
        self.daemon = None
        self.started = False

    def start(self):
        if self.start_exc is not None:
            raise self.start_exc
        self.started = True


class SpawnContext:
    def __init__(self, *, start_exc=None, pipe_ends=None):
        self.start_exc = start_exc
        self.pipe_ends = pipe_ends or (PipeEnd(), PipeEnd())
        self.process_kwargs = None
        self.pipe_duplex = None

    def Pipe(self, duplex=False):
        self.pipe_duplex = duplex
        return self.pipe_ends

    def Process(self, *, target, args, name):
        self.process_kwargs = {"target": target, "args": args, "name": name}
        return SpawnProc(self.start_exc)


def _payload(**overrides):
    payload = {
        "audio_path": "audio.wav",
        "sidecar_path": "audio.wav.provenance.json",
        "ffmpeg": "ffmpeg",
        "ffprobe": "ffprobe",
        "audio_sha": "a" * 64,
        "frame_count": 10,
        "sample_rate": 48000,
        "channel_count": 1,
        "profile": "general",
        "attempt_uuid": "11111111-1111-4111-8111-111111111111",
    }
    payload.update(overrides)
    return payload


def _raw(obj):
    return json.dumps(obj).encode("utf-8")


def _decoded(conn):
    return [json.loads(raw.decode("utf-8")) for raw in conn.sent]


# ---------------------------------------------------------------------------
# Zustand, Signal und Event-Zusammenfassung
# ---------------------------------------------------------------------------

def test_worker_state_and_bootstrap(monkeypatch, tmp_path):
    monkeypatch.setattr(workers, "_WORKER_STATE", dict(workers._WORKER_STATE))
    conn = object()
    workers.set_worker_state(conn, tmp_path, max_jobs=0, idle_timeout=0)
    assert workers._WORKER_STATE["conn"] is conn
    assert workers._WORKER_STATE["project_root"] == str(tmp_path)
    assert workers._WORKER_STATE["max_jobs"] == 1
    assert workers._WORKER_STATE["idle_timeout"] == 1.0

    seen = {}
    monkeypatch.setattr(workers, "worker_loop_main",
                        lambda c, root, jobs, idle: seen.update(
                            conn=c, root=root, jobs=jobs, idle=idle))
    workers._worker_bootstrap(conn, str(tmp_path), 4, 2.5)
    assert seen == {"conn": conn, "root": str(tmp_path), "jobs": 4, "idle": 2.5}
    assert workers._WORKER_STATE["max_jobs"] == 4
    assert workers._WORKER_STATE["idle_timeout"] == 2.5


def test_load_signal_validation(tmp_path):
    import wave
    import numpy as np

    audio = tmp_path / "audio.wav"
    sidecar = tmp_path / "audio.wav.provenance.json"
    with pytest.raises(ValueError, match="ARTIFACT_MISSING"):
        workers._load_signal(audio, sidecar, "ff", "fp", "0" * 64, 10, 48000, 1)

    samples = (np.arange(10, dtype="<i2") * 1000).reshape(-1, 1)
    with wave.open(str(audio), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes(samples.tobytes())
    sha = hashlib.sha256(audio.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="ARTIFACT_MISSING"):
        workers._load_signal(audio, sidecar, "ff", "fp", sha, 10, 48000, 1)

    sidecar.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="HASH_MISMATCH"):
        workers._load_signal(audio, sidecar, "ff", "fp", "0" * 64, 10, 48000, 1)

    # The track is read directly (no FFmpeg, no second full-size copy).
    # ... as a lazy view: the analysis streams it block by block.
    x, rate = workers._load_signal(audio, sidecar, "ff", "fp", sha, 10, 48000, 1)
    assert rate == 48000 and tuple(x.shape) == (10, 1)
    np.testing.assert_allclose(np.asarray(x)[:, 0], samples[:, 0] / 32768.0)

    with pytest.raises(ValueError, match="HASH_MISMATCH"):
        workers._load_signal(audio, sidecar, "ff", "fp", sha, 9, 48000, 1)
    with pytest.raises(ValueError, match="FORMAT_MISMATCH"):
        workers._load_signal(audio, sidecar, "ff", "fp", sha, 10, 44100, 1)
    with pytest.raises(ValueError, match="FORMAT_MISMATCH"):
        workers._load_signal(audio, sidecar, "ff", "fp", sha, 10, 48000, 2)

    audio.write_bytes(b"not a wav file at all")
    junk = hashlib.sha256(audio.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="FORMAT_MISMATCH"):
        workers._load_signal(audio, sidecar, "ff", "fp", junk, 10, 48000, 1)


def test_summarize_events_filters_and_limits():
    events = [
        "kein Mapping",
        {"start_frame": "x", "end_frame": 2},
        {"start_frame": 5, "end_frame": 5},
        {"start_frame": -1, "end_frame": 2},
        {
            "start_frame": 1, "end_frame": 4, "score": "0.5",
            "flags": ["a", 3, "b"],
            "diagnostics": {"anchor_z": 1, "reason": "r", "profile": "general"},
            "alternatives": [
                "kein Mapping",
                {"hypothesis": "h" * 100, "start_frame": 2, "end_frame": 3},
                {"hypothesis": "h", "start_frame": "bad", "end_frame": 3},
            ],
        },
        {"start_frame": 2, "end_frame": 3, "score": "kein-float",
         "diagnostics": "kein Mapping"},
    ]
    out = workers._summarize_events(events)
    assert len(out) == 2
    assert out[0]["flags"] == ["a", "b"]
    assert out[0]["score"] == 0.5
    assert out[0]["diagnostics"] == {
        "anchor_proxy_frame": None, "anchor_z": 1, "reason": "r",
        "profile": "general", "event_index": None,
    }
    assert out[0]["alternatives"] == [
        {"hypothesis": "h" * 64, "start_frame": 2, "end_frame": 3}]
    assert out[1]["score"] is None and out[1]["diagnostics"]["profile"] is None

    many = [{"start_frame": i, "end_frame": i + 1} for i in range(workers.MAX_EVENTS + 1)]
    assert len(workers._summarize_events(many)) == workers.MAX_EVENTS


# ---------------------------------------------------------------------------
# _run / _run_task_safe / analyze_task
# ---------------------------------------------------------------------------

def _mock_signal(monkeypatch):
    monkeypatch.setattr(workers, "_load_signal",
                        lambda *_a: (object(), 48000))


def test_run_validation_errors(monkeypatch):
    with pytest.raises(ValueError, match="BAD_PAYLOAD"):
        workers._run({}, batch_result={})
    _mock_signal(monkeypatch)
    with pytest.raises(ValueError, match="UNSUPPORTED_PROFILE"):
        workers._run(_payload(profile="unbekannt"), batch_result={})
    with pytest.raises(ValueError, match="INVALID_TRACK"):
        workers._run(_payload(frame_count=0), batch_result={})


def test_run_segment_errors(monkeypatch):
    _mock_signal(monkeypatch)
    payload = _payload()

    def known(*_a):
        raise ValueError("INVALID_SIGNAL")

    monkeypatch.setattr(lib_segment, "analyze", known)
    with pytest.raises(ValueError, match="INVALID_SIGNAL"):
        workers._run(payload, batch_result={})

    def unknown(*_a):
        raise ValueError("irgendwas")

    monkeypatch.setattr(lib_segment, "analyze", unknown)
    with pytest.raises(ValueError, match="ANALYZE_FAILED"):
        workers._run(payload, batch_result={})


def test_run_no_events_cases(monkeypatch):
    _mock_signal(monkeypatch)
    payload = _payload()

    cases = [
        [{"flags": ["SILENCE"]}],
        [{"flags": ["SILENCE"]}, {"flags": ["EMPTY_SIGNAL"]}],
        [{"flags": [], "start_frame": "bad", "end_frame": 2}],
    ]
    for events in cases:
        monkeypatch.setattr(lib_segment, "analyze", lambda *_a, _e=events: _e)
        out = {}
        workers._run(payload, batch_result=out)
        assert out["kind"] == "error" and out["code"] == "NO_EVENTS"


def test_run_success(monkeypatch):
    _mock_signal(monkeypatch)
    events = [{"start_frame": 1, "end_frame": 4, "score": 0.25,
               "flags": ["TRANSIENT"]}]
    monkeypatch.setattr(lib_segment, "analyze", lambda *_a: events)
    out = {}
    workers._run(_payload(profile="impulse"), batch_result=out)
    assert out["kind"] == "ok"
    assert out["attempt_uuid"] == _payload()["attempt_uuid"]
    assert out["event_count"] == 1 and out["events"][0]["start_frame"] == 1
    assert out["profile"] == "impulse" and out["engine"]["segment_version"]


def test_run_task_safe_variants(monkeypatch):
    monkeypatch.setattr(workers, "_run",
                        lambda _p, batch_result: batch_result.update({"kind": "ok"}))
    assert workers._run_task_safe({}) ["kind"] == "ok"

    def noop(_p, batch_result):
        return None

    monkeypatch.setattr(workers, "_run", noop)
    assert workers._run_task_safe({})["code"] == "WORKER_EMPTY"

    def value_error(_p, batch_result):
        raise ValueError("BAD_X")

    monkeypatch.setattr(workers, "_run", value_error)
    assert workers._run_task_safe({})["code"] == "BAD_X"

    def empty_error(_p, batch_result):
        raise ValueError("")

    monkeypatch.setattr(workers, "_run", empty_error)
    assert workers._run_task_safe({})["code"] == "WORKER_ERROR"

    def crash(_p, batch_result):
        raise RuntimeError("boom")

    monkeypatch.setattr(workers, "_run", crash)
    error = workers._run_task_safe({})
    assert error["code"] == "WORKER_CRASH" and error["message"] == "RuntimeError"


def test_analyze_task_sends_and_closes(monkeypatch):
    monkeypatch.setattr(workers, "_run_task_safe", lambda _p: {"kind": "ok"})
    conn = SendConn()
    workers.analyze_task({}, conn)
    assert conn.closed == 1
    assert _decoded(conn) == [{"kind": "ok"}]

    class BadClose(SendConn):
        def close(self):
            raise OSError("close")

    conn2 = BadClose()
    workers.analyze_task({}, conn2)
    assert _decoded(conn2) == [{"kind": "ok"}]


# ---------------------------------------------------------------------------
# Senden, Parsen, Prozess-/Pipe-Helfer
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("exc", [OSError("x"), ValueError("x"), EOFError("x")])
def test_send_raw_failure(exc):
    assert workers._send_raw(SendConn(fail=exc), b"x") is False


def test_send_and_parse_edges(monkeypatch):
    conn = SendConn()
    workers._send_raw(conn, b"raw")
    assert conn.sent == [b"raw"]

    conn2 = SendConn()
    workers._send(conn2, {"a": 1})
    assert _decoded(conn2) == [{"a": 1}]

    conn3 = SendConn()
    workers._send(conn3, {"a": object()})
    assert _decoded(conn3)[0]["code"] == "WORKER_JSON"

    monkeypatch.setattr(workers, "RESULT_LIMIT", 20)
    conn4 = SendConn()
    workers._send(conn4, {"blob": "x" * 100})
    assert _decoded(conn4)[0]["code"] == "WORKER_RESULT_TOO_LARGE"

    assert workers._parse_message(b'{"a":1}') == {"a": 1}
    assert workers._parse_message(b"x" * 21)["code"] == "WORKER_RESULT_TOO_LARGE"
    assert workers._parse_message(b"\xff")["code"] == "WORKER_JSON"
    assert workers._parse_message(b"{")["code"] == "WORKER_JSON"
    assert workers._parse_message(b"[]")["code"] == "WORKER_JSON"


def test_proc_alive_and_poll_with_proc():
    assert workers._proc_alive(None) is False
    assert workers._proc_alive(FakeProc()) is True
    assert workers._proc_alive(FakeProc(False)) is False
    assert workers._proc_alive(FakeProc(exc=OSError("x"))) is False
    assert workers._proc_alive(FakeProc(exc=ValueError("x"))) is False

    assert workers._poll_with_proc(ReadConn(poll_values=[True]), 0.1, None) is True
    assert workers._poll_with_proc(ReadConn(poll_values=[False]), 0.1, None) is False
    assert workers._poll_with_proc(
        ReadConn(poll_values=[True]), 0.1, FakeProc()) is True
    assert workers._poll_with_proc(
        ReadConn(poll_values=[False]), 0.0, FakeProc()) is False
    assert workers._poll_with_proc(
        ReadConn(poll_exc=OSError("x")), 0.1, FakeProc()) is False
    assert workers._poll_with_proc(
        ReadConn(poll_values=[False]), 0.1, FakeProc(False)) is False


def test_read_result_paths(monkeypatch):
    proc = FakeProc()
    dead = FakeProc(False)
    raw_ok = _raw({"kind": "ok", "events": []})

    class RisingProc:
        def __init__(self):
            self.values = [True, False, False]

        def is_alive(self):
            return self.values.pop(0) if self.values else False

    assert workers.read_result(
        ReadConn(poll_exc=OSError("x")), 0.1, proc=dead)["code"] == "WORKER_CRASH"
    assert workers.read_result(
        ReadConn(poll_values=[False]), 0.1, proc=RisingProc())["code"] == "WORKER_CRASH"

    assert workers.read_result(
        ReadConn(poll_values=[True], raws=[raw_ok]), 0.1, proc=proc)["kind"] == "ok"
    assert workers.read_result(
        ReadConn(poll_values=[False]), 0.1, proc=proc)["kind"] == "timeout"
    assert workers.read_result(
        ReadConn(poll_values=[False]), 0.1, proc=dead)["code"] == "WORKER_CRASH"
    assert workers.read_result(
        ReadConn(poll_values=[True], raws=[raw_ok]), 0.1, proc=dead)["kind"] == "ok"
    assert workers.read_result(
        ReadConn(poll_values=[True], raws=[_raw({"kind": "error", "code": "X"})]),
        0.1, proc=proc)["code"] == "X"
    assert workers.read_result(
        ReadConn(poll_values=[True], recv_exc=EOFError("x")), 0.1, proc=proc
    )["code"] == "WORKER_PIPE"
    assert workers.read_result(
        ReadConn(poll_values=[True], raws=[_raw({"kind": "fremd"})]), 0.1,
        proc=proc)["code"] == "WORKER_PROTOCOL"

    monkeypatch.setattr(workers, "RESULT_LIMIT", 5)
    assert workers.read_result(
        ReadConn(poll_values=[True], raws=[b"x" * 6]), 0.1, proc=proc
    )["code"] == "WORKER_RESULT_TOO_LARGE"


def test_read_message_paths(monkeypatch):
    assert workers.read_message(ReadConn(poll_values=[False]), 0.1)["kind"] == "timeout"
    assert workers.read_message(
        ReadConn(poll_values=[True], recv_exc=OSError("x")), 0.1)["code"] == "WORKER_PIPE"
    assert workers.read_message(
        ReadConn(poll_values=[True], raws=[_raw({"kind": "fremd"})]), 0.1
    )["code"] == "WORKER_PROTOCOL"
    for kind in ("ok", "error", "ready", "bye"):
        assert workers.read_message(
            ReadConn(poll_values=[True], raws=[_raw({"kind": kind})]), 0.1
        )["kind"] == kind
    assert workers.read_message(
        ReadConn(poll_values=[True], raws=[_raw({"kind": "fremd"})]), 0.1
    )["code"] == "WORKER_PROTOCOL"
    monkeypatch.setattr(workers, "RESULT_LIMIT", 5)
    assert workers.read_message(
        ReadConn(poll_values=[True], raws=[b"x" * 6]), 0.1
    )["code"] == "WORKER_RESULT_TOO_LARGE"


def test_send_task_bye_and_priority(monkeypatch):
    conn = SendConn()
    assert workers.send_task(conn, {"x": 1}) is True
    assert _decoded(conn)[0]["kind"] == "task"
    assert workers.send_task(SendConn(), {"x": object()}) is False
    assert workers.send_task(SendConn(fail=OSError("x")), {"x": 1}) is False
    monkeypatch.setattr(workers, "RESULT_LIMIT", 5)
    assert workers.send_task(SendConn(), {"x": 1}) is False

    bye_conn = SendConn()
    workers.send_bye(bye_conn)
    assert _decoded(bye_conn)[0]["kind"] == "bye"
    monkeypatch.setattr(workers, "_send_raw",
                        lambda *_a: (_ for _ in ()).throw(OSError("x")))
    workers.send_bye(SendConn())
    assert workers._priority_bonus() == 0


# ---------------------------------------------------------------------------
# worker_loop_main
# ---------------------------------------------------------------------------

def test_worker_loop_eof_and_close_error(monkeypatch):
    monkeypatch.setattr(workers, "_WORKER_STATE", dict(workers._WORKER_STATE))
    conn = WorkerConn([], close_raises=True)
    workers.worker_loop_main(conn, "root", 2, 0.5)
    assert conn.closed == 1 and conn.sent == []
    assert workers._WORKER_STATE["conn"] is conn

    conn2 = WorkerConn([_raw({"kind": "bye"})], close_raises=True)
    workers.worker_loop_main(conn2, "root", 2, 0.5)
    assert conn2.closed == 1


def test_worker_loop_success_task_and_limit(monkeypatch):
    monkeypatch.setattr(workers, "_WORKER_STATE", dict(workers._WORKER_STATE))
    monkeypatch.setattr(workers, "_run_task_safe", lambda _p: {"kind": "ok"})
    payload = {"attempt_uuid": "att-1"}
    conn = WorkerConn([_raw({"kind": "task", "payload": payload})])
    workers.worker_loop_main(conn, "root", 1, 0.5)
    assert conn.closed == 1
    result = _decoded(conn)[0]
    assert result["kind"] == "ok" and result["attempt_uuid"] == "att-1"


@pytest.mark.parametrize("raw,code", [
    (_raw({"kind": "task", "payload": []}), "BAD_PAYLOAD"),
    (_raw({"kind": "fremd"}), "WORKER_PROTOCOL"),
    (b"[]", "WORKER_PROTOCOL"),
    (b"{", "WORKER_PROTOCOL"),
])
def test_worker_loop_protocol_errors(monkeypatch, raw, code):
    monkeypatch.setattr(workers, "_WORKER_STATE", dict(workers._WORKER_STATE))
    conn = WorkerConn([raw])
    workers.worker_loop_main(conn, "root", 2, 0.5)
    assert _decoded(conn)[0]["code"] == code
    assert conn.closed == 1


def test_worker_loop_bad_payload_counts_then_continues(monkeypatch):
    monkeypatch.setattr(workers, "_WORKER_STATE", dict(workers._WORKER_STATE))
    payload = _raw({"kind": "task", "payload": []})
    conn = WorkerConn([payload, _raw({"kind": "bye"})])
    workers.worker_loop_main(conn, "root", 2, 0.5)
    assert [_decoded(conn)[0]["code"]] == ["BAD_PAYLOAD"]
    assert conn.closed == 1


def test_worker_loop_bad_payload_at_limit_breaks(monkeypatch):
    monkeypatch.setattr(workers, "_WORKER_STATE", dict(workers._WORKER_STATE))
    conn = WorkerConn([_raw({"kind": "task", "payload": []})])
    workers.worker_loop_main(conn, "root", 1, 0.5)
    assert _decoded(conn)[0]["code"] == "BAD_PAYLOAD"
    assert conn.closed == 1


def test_worker_loop_success_then_continues_and_nonstring_attempt(monkeypatch):
    monkeypatch.setattr(workers, "_WORKER_STATE", dict(workers._WORKER_STATE))
    monkeypatch.setattr(workers, "_run_task_safe", lambda _p: {"kind": "ok"})
    conn = WorkerConn([
        _raw({"kind": "task", "payload": {"attempt_uuid": "att-1"}}),
        _raw({"kind": "bye"}),
    ])
    workers.worker_loop_main(conn, "root", 2, 0.5)
    assert _decoded(conn)[0]["attempt_uuid"] == "att-1"

    conn2 = WorkerConn([_raw({"kind": "task", "payload": {"attempt_uuid": 5}})])
    workers.worker_loop_main(conn2, "root", 1, 0.5)
    assert "attempt_uuid" not in _decoded(conn2)[0]


def test_worker_loop_payload_too_large(monkeypatch):
    monkeypatch.setattr(workers, "_WORKER_STATE", dict(workers._WORKER_STATE))
    monkeypatch.setattr(workers, "RESULT_LIMIT", 200)
    conn = WorkerConn([b"x" * 201])
    workers.worker_loop_main(conn, "root", 2, 0.5)
    assert _decoded(conn)[0]["code"] == "WORKER_PAYLOAD_TOO_LARGE"


def test_worker_loop_poll_and_recv_errors(monkeypatch):
    monkeypatch.setattr(workers, "_WORKER_STATE", dict(workers._WORKER_STATE))
    conn = WorkerConn([], poll_exc=OSError("poll"))
    workers.worker_loop_main(conn, "root", 2, 0.5)
    assert conn.closed == 1 and conn.sent == []

    conn2 = WorkerConn([OSError("recv")])
    workers.worker_loop_main(conn2, "root", 2, 0.5)
    assert conn2.closed == 1 and conn2.sent == []


# ---------------------------------------------------------------------------
# Spawn-Helfer
# ---------------------------------------------------------------------------

def test_spawn_context_returns_spawn_context():
    ctx = workers.spawn_context()
    assert ctx.get_start_method() == "spawn"


def test_spawn_process_success_and_failure(monkeypatch, tmp_path):
    ok_ctx = SpawnContext()
    monkeypatch.setattr(workers, "spawn_context", lambda: ok_ctx)
    conn = PipeEnd()
    proc = workers._spawn_process(conn, str(tmp_path), max_jobs=2,
                                  idle_timeout=5.0, name="w")
    assert proc.started and proc.daemon is False
    assert ok_ctx.process_kwargs["target"] is workers._worker_bootstrap

    bad_ctx = SpawnContext(start_exc=OSError("start"))
    monkeypatch.setattr(workers, "spawn_context", lambda: bad_ctx)
    bad_conn = PipeEnd()
    with pytest.raises(OSError):
        workers._spawn_process(bad_conn, str(tmp_path), max_jobs=2,
                               idle_timeout=5.0, name="w")
    assert bad_conn.closed == 1
    with pytest.raises(OSError):
        workers._spawn_process(CloseRaisesPipe(), str(tmp_path), max_jobs=2,
                               idle_timeout=5.0, name="w")


def test_spawn_warm_worker_closes_child_end(monkeypatch, tmp_path):
    parent, child = PipeEnd(), PipeEnd()
    ctx = SpawnContext(pipe_ends=(parent, child))
    monkeypatch.setattr(workers, "spawn_context", lambda: ctx)
    proc = object()
    calls = []

    def fake_spawn(conn, root, *, max_jobs, idle_timeout, name):
        calls.append((conn, root, max_jobs, idle_timeout, name))
        return proc

    monkeypatch.setattr(workers, "_spawn_process", fake_spawn)
    got_proc, got_conn = workers.spawn_warm_worker(str(tmp_path), max_jobs=3,
                                                    idle_timeout=7.0)
    assert got_proc is proc and got_conn is parent
    assert child.closed == 1 and parent.closed == 0
    assert calls[0][0] is child and calls[0][2] == 3

    parent2, child2 = PipeEnd(), CloseRaisesPipe()
    monkeypatch.setattr(workers, "spawn_context",
                        lambda: SpawnContext(pipe_ends=(parent2, child2)))
    workers.spawn_warm_worker(str(tmp_path), max_jobs=1, idle_timeout=1.0)
    assert child2.closed == 1


def test_spawn_analyze_success_and_failure(monkeypatch):
    read_conn, write_conn = PipeEnd(), PipeEnd()
    ctx = SpawnContext(pipe_ends=(read_conn, write_conn))
    monkeypatch.setattr(workers, "spawn_context", lambda: ctx)
    proc, got_read = workers.spawn_analyze({"attempt_uuid": "abcdef12"})
    assert got_read is read_conn and write_conn.closed == 1
    assert ctx.pipe_duplex is False
    assert ctx.process_kwargs["name"] == "foley-analysis-abcdef12"

    read2, write2 = PipeEnd(), PipeEnd()
    bad = SpawnContext(start_exc=RuntimeError("start"), pipe_ends=(read2, write2))
    monkeypatch.setattr(workers, "spawn_context", lambda: bad)
    with pytest.raises(RuntimeError):
        workers.spawn_analyze({"attempt_uuid": "x"})
    assert read2.closed == 1 and write2.closed >= 1

    read3, write3 = PipeEnd(), CloseRaisesPipe()
    monkeypatch.setattr(workers, "spawn_context",
                        lambda: SpawnContext(pipe_ends=(read3, write3)))
    proc3, got_read3 = workers.spawn_analyze({"attempt_uuid": "y"})
    assert got_read3 is read3 and write3.closed == 1
