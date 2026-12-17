"""CLI-Tests fuer ``foley_engine.__main__``.

Die Tests decken die Aussenflaeche der Kommandozeile (doctor, verify, batch,
controller) und die Hilfsklassen fuer stdio/Argumentverarbeitung ab. Fuer
Fehler- und Verzweigungspfade werden schmale Fakes eingesetzt; der
doctor-Pfad wird zusaetzlich als echter Subprozess geprueft.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import queue
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import foley_engine.__main__ as cli
from foley_engine.lib.contracts import MAX_LINE
from foley_engine.lib.rpc import ServiceError, TransportError

HERE = Path(__file__).resolve()
ENGINE = HERE.parents[1]
REPO = ENGINE.parent


class FakeController:
    """Kleiner Controller-Ersatz fuer die CLI-Kommandos."""

    def __init__(self, *, project=None, dispatch=None, contract=None,
                 tick_error=None, shutdown=False):
        self.project = project
        self.calls = []
        self._dispatch = dispatch
        self._contract = dict(contract or {"ping": {}, "shutdown": {}})
        self._shutdown = shutdown
        self._tick_error = tick_error
        self.ticks = 0

    def dispatch(self, method, params):
        self.calls.append((method, params))
        if self._dispatch is not None:
            return self._dispatch(method, params)
        return {"ok": True}

    def tick(self):
        self.ticks += 1
        if self._tick_error is not None:
            raise self._tick_error

    @property
    def shutdown_requested(self):
        return self._shutdown


def _patch_build(monkeypatch, controller=None, exc=None):
    calls = []

    def fake_build(**kwargs):
        calls.append(kwargs)
        if exc is not None:
            raise exc
        return controller

    monkeypatch.setattr(cli, "build_controller", fake_build)
    return calls


def _batch_config(tmp_path, **overrides):
    doc = {"assignment_ids": ["a-1"], "profile": "general"}
    doc.update(overrides)
    path = tmp_path / "batch.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def _batch_controller(final):
    ctrl = FakeController()

    def dispatch(method, params):
        if method == "project.open":
            ctrl.project = object()
            return {"project_id": "p-1"}
        if method == "batch.create":
            return {"batch_id": "b-1"}
        if method == "batch.start":
            return {}
        if method == "batch.status":
            return final
        if method == "project.close":
            ctrl.project = None
            return {}
        if method == "shutdown":
            return {}
        raise AssertionError(f"unerwartete Methode {method}")

    ctrl._dispatch = dispatch
    return ctrl


def _run_batch(monkeypatch, capsys, tmp_path, final, **cfg_overrides):
    ctrl = _batch_controller(final)
    _patch_build(monkeypatch, ctrl)
    project = tmp_path / "project"
    project.mkdir()
    cfg = _batch_config(tmp_path, **cfg_overrides)
    rc = cli.cmd_batch(argparse.Namespace(project=str(project), config=str(cfg)))
    out = json.loads(capsys.readouterr().out)
    return rc, out, ctrl


# ---------------------------------------------------------------------------
# Argumente / main
# ---------------------------------------------------------------------------

def test_parser_requires_controller_stdio(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["controller"])
    assert exc.value.code == 2
    assert "controller benoetigt --stdio" in capsys.readouterr().err


def test_parser_requires_subcommand():
    with pytest.raises(SystemExit) as exc:
        cli.main([])
    assert exc.value.code == 2


def test_main_returns_int_and_handles_service_error(monkeypatch, capsys):
    monkeypatch.setattr(cli, "cmd_doctor", lambda _args: 7)
    assert cli.main(["doctor"]) == 7

    def boom(_args):
        raise ServiceError("CLI_TEST", "kaputt")

    monkeypatch.setattr(cli, "cmd_doctor", boom)
    assert cli.main(["doctor"]) == 1
    assert "CLI_TEST" in capsys.readouterr().err


def test_main_catches_unexpected_exception(monkeypatch, capsys):
    def boom(_args):
        raise RuntimeError("unerwartet")

    monkeypatch.setattr(cli, "cmd_doctor", boom)
    assert cli.main(["doctor"]) == 1
    assert "unerwartet" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# doctor
# ---------------------------------------------------------------------------

def test_doctor_reports_success(monkeypatch, capsys):
    ctrl = FakeController(dispatch=lambda _m, _p: {"ok": True, "python": "3"})
    _patch_build(monkeypatch, ctrl)
    assert cli.cmd_doctor(argparse.Namespace()) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] is True


def test_doctor_returns_one_for_not_ok(monkeypatch, capsys):
    ctrl = FakeController(dispatch=lambda _m, _p: {"ok": False})
    _patch_build(monkeypatch, ctrl)
    assert cli.cmd_doctor(argparse.Namespace()) == 1
    assert json.loads(capsys.readouterr().out)["ok"] is False


def test_doctor_build_error_is_reported(monkeypatch, capsys):
    _patch_build(monkeypatch, exc=ServiceError("TOOL_CONFIG_MISSING", "keine Tools"))
    assert cli.cmd_doctor(argparse.Namespace()) == 1
    report = json.loads(capsys.readouterr().out)
    assert report == {"ok": False, "error": "TOOL_CONFIG_MISSING",
                      "message": "keine Tools"}


@pytest.mark.skipif(not (REPO / ".local" / "tools.json").is_file(),
                    reason="lokale Toolkonfiguration fehlt")
def test_doctor_real_subprocess():
    """Echter CLI-Start ueber ``python -m foley_engine doctor``."""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ENGINE) + os.pathsep + env.get("PYTHONPATH", "")
    proc = subprocess.run(
        [sys.executable, "-m", "foley_engine", "doctor"],
        cwd=str(ENGINE), env=env, capture_output=True, timeout=120, check=False,
    )
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")[-2048:]
    report = json.loads(proc.stdout)
    assert report.get("ok") is True


# ---------------------------------------------------------------------------
# verify
# ---------------------------------------------------------------------------

def test_verify_relative_path_rejected(capsys):
    assert cli.cmd_verify(argparse.Namespace(export="out/export")) == 2
    assert json.loads(capsys.readouterr().out) == {
        "status": "invalid", "error": "BAD_PATH"}


def test_verify_success_and_invalid_report(monkeypatch, capsys, tmp_path):
    target = tmp_path / "export"
    monkeypatch.setattr(cli, "verify_export_dir",
                        lambda _path: {"status": "ok", "entries": 2})
    assert cli.cmd_verify(argparse.Namespace(export=str(target))) == 0
    assert json.loads(capsys.readouterr().out)["entries"] == 2

    monkeypatch.setattr(cli, "verify_export_dir",
                        lambda _path: {"status": "invalid", "error": "BAD"})
    assert cli.cmd_verify(argparse.Namespace(export=str(target))) == 2


@pytest.mark.parametrize("exc_code,expected", [("BAD_EXPORT", "BAD_EXPORT"),
                                                (None, "INTERNAL")])
def test_verify_exception_maps_code(monkeypatch, capsys, tmp_path, exc_code, expected):
    class Boom(Exception):
        if exc_code is not None:
            code = exc_code

    def fail(_path):
        raise Boom("kaputt")

    monkeypatch.setattr(cli, "verify_export_dir", fail)
    assert cli.cmd_verify(argparse.Namespace(export=str(tmp_path / "export"))) == 2
    assert json.loads(capsys.readouterr().out) == {
        "status": "invalid", "error": expected}


# ---------------------------------------------------------------------------
# batch-Konfiguration
# ---------------------------------------------------------------------------

def test_load_batch_config_missing(tmp_path):
    with pytest.raises(ServiceError) as exc:
        cli._load_batch_config(tmp_path / "fehlt.json")
    assert exc.value.code == "BATCH_CONFIG_MISSING"


@pytest.mark.parametrize("raw", [b"{", b"[]", b"null"])
def test_load_batch_config_invalid_json_or_shape(tmp_path, raw):
    path = tmp_path / "batch.json"
    path.write_bytes(raw)
    with pytest.raises(ServiceError) as exc:
        cli._load_batch_config(path)
    assert exc.value.code == "BATCH_CONFIG_INVALID"


@pytest.mark.parametrize("doc", [
    {},
    {"assignment_ids": []},
    {"assignment_ids": "a"},
    {"assignment_ids": ["a", ""]},
    {"assignment_ids": ["a", 2]},
    {"assignment_ids": ["a"] * 201},
    {"assignment_ids": ["a"], "profile": "unbekannt"},
    {"assignment_ids": ["a"], "profile": 3},
    {"assignment_ids": ["a"], "mutation_token": ""},
    {"assignment_ids": ["a"], "mutation_token": 5},
])
def test_load_batch_config_rejects_bad_fields(tmp_path, doc):
    path = tmp_path / "batch.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ServiceError) as exc:
        cli._load_batch_config(path)
    assert exc.value.code == "BATCH_CONFIG_INVALID"


def test_load_batch_config_defaults_and_token(tmp_path):
    path = _batch_config(tmp_path)
    assert cli._load_batch_config(path) == {
        "assignment_ids": ["a-1"], "profile": "general", "mutation_token": None}
    path = _batch_config(tmp_path, profile="texture", mutation_token="tok-1")
    assert cli._load_batch_config(path)["mutation_token"] == "tok-1"
    assert cli._load_batch_config(path)["profile"] == "texture"


# ---------------------------------------------------------------------------
# batch-Kommando
# ---------------------------------------------------------------------------

def test_batch_rejects_relative_and_missing_project(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(cli, "build_controller",
                        lambda **_kw: (_ for _ in ()).throw(AssertionError("darf nicht bauen")))
    cfg = _batch_config(tmp_path)
    assert cli.cmd_batch(argparse.Namespace(project="relativ", config=str(cfg))) == 1
    assert json.loads(capsys.readouterr().out) == {"ok": False, "error": "BAD_PROJECT"}
    assert cli.cmd_batch(argparse.Namespace(
        project=str(tmp_path / "does-not-exist"), config=str(cfg))) == 1
    assert json.loads(capsys.readouterr().out) == {"ok": False, "error": "PROJECT_MISSING"}


def test_batch_build_error_reported(monkeypatch, capsys, tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    cfg = _batch_config(tmp_path)
    _patch_build(monkeypatch, exc=ServiceError("TOOLS_MISSING", "keine Tools"))
    assert cli.cmd_batch(argparse.Namespace(project=str(project), config=str(cfg))) == 1
    assert json.loads(capsys.readouterr().out)["error"] == "TOOLS_MISSING"


def test_batch_already_open(monkeypatch, capsys, tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    ctrl = FakeController(project=object())
    _patch_build(monkeypatch, ctrl)
    cfg = _batch_config(tmp_path)
    assert cli.cmd_batch(argparse.Namespace(project=str(project), config=str(cfg))) == 1
    assert json.loads(capsys.readouterr().out)["error"] == "PROJECT_ALREADY_OPEN"
    assert ctrl.calls == []


@pytest.mark.parametrize("failure,code", [
    ("project.open", "OPEN_FAIL"),
    ("batch.create", "CREATE_FAIL"),
    ("batch.start", "START_FAIL"),
])
def test_batch_dispatch_failures_cleanup(monkeypatch, capsys, tmp_path,
                                          failure, code):
    project = tmp_path / "project"
    project.mkdir()
    cfg = _batch_config(tmp_path)
    ctrl = FakeController()

    def dispatch(method, params):
        if method == failure:
            raise ServiceError(code, "kaputt")
        if method in ("project.open",):
            ctrl.project = object()
            return {"project_id": "p-1"}
        if method == "batch.create":
            return {"batch_id": "b-1"}
        return {}

    ctrl._dispatch = dispatch
    _patch_build(monkeypatch, ctrl)
    assert cli.cmd_batch(argparse.Namespace(project=str(project), config=str(cfg))) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is False and out["error"] == code
    assert [c[0] for c in ctrl.calls][-2:] == ["project.close", "shutdown"]


def test_batch_timeout_cleans_up(monkeypatch, capsys, tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    cfg = _batch_config(tmp_path)
    ctrl = _batch_controller({"state": "running"})
    monkeypatch.setattr(cli, "_wait_batch_terminal",
                        lambda *_a, **_kw: (_ for _ in ()).throw(
                            ServiceError("BATCH_TIMEOUT", "zu langsam")))
    _patch_build(monkeypatch, ctrl)
    assert cli.cmd_batch(argparse.Namespace(project=str(project), config=str(cfg))) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["error"] == "BATCH_TIMEOUT"
    assert [c[0] for c in ctrl.calls][-2:] == ["project.close", "shutdown"]


def test_batch_swallows_cleanup_errors(monkeypatch, capsys, tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    cfg = _batch_config(tmp_path)

    # Fehlerpfad: der urspruengliche Batch-Fehler bleibt sichtbar, auch wenn
    # project.close/shutdown selbst fehlschlagen.
    ctrl = FakeController()

    def dispatch(method, params):
        if method == "project.open":
            ctrl.project = object()
            return {"project_id": "p-1"}
        if method == "batch.create":
            raise ServiceError("CREATE_FAIL", "kaputt")
        raise RuntimeError("cleanup kaputt")

    ctrl._dispatch = dispatch
    _patch_build(monkeypatch, ctrl)
    assert cli.cmd_batch(argparse.Namespace(project=str(project), config=str(cfg))) == 1
    assert json.loads(capsys.readouterr().out)["error"] == "CREATE_FAIL"

    # Erfolgspfad: Ergebnis wird trotz Cleanup-Fehler ausgegeben.
    ctrl2 = _batch_controller({"batch_id": "b-1", "state": "completed",
                               "review_needed": False, "total": 1,
                               "succeeded": 1, "failed": 0})

    def dispatch2(method, params):
        if method == "project.close":
            raise RuntimeError("close kaputt")
        return dispatch_real(method, params)

    dispatch_real = ctrl2._dispatch
    ctrl2._dispatch = dispatch2
    _patch_build(monkeypatch, ctrl2)
    assert cli.cmd_batch(argparse.Namespace(project=str(project), config=str(cfg))) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True


@pytest.mark.parametrize("state,failed,review_needed,rc", [
    ("completed", 0, False, 0),
    ("completed", 0, True, 2),
    ("completed", 0, None, 2),
    ("completed_with_issues", 1, False, 2),
    ("interrupted", 0, None, 1),
    ("failed", 1, None, 1),
    ("cancelled", 0, False, 1),
])
def test_batch_terminal_exit_codes(monkeypatch, capsys, tmp_path,
                                   state, failed, review_needed, rc):
    final = {"batch_id": "b-1", "state": state, "total": 2,
             "succeeded": 2 - failed, "failed": failed}
    if review_needed is not None:
        final["review_needed"] = review_needed
    got_rc, out, ctrl = _run_batch(monkeypatch, capsys, tmp_path, final)
    assert got_rc == rc
    assert out["state"] == state
    assert out["failed"] == failed
    assert out["review_needed"] is bool(review_needed if review_needed is not None
                                        else state in {"completed", "completed_with_issues", "interrupted"})
    assert [c[0] for c in ctrl.calls][-2:] == ["project.close", "shutdown"]


def test_batch_uses_configured_and_generated_tokens(monkeypatch, capsys, tmp_path):
    final = {"batch_id": "b-1", "state": "completed", "review_needed": False,
             "total": 1, "succeeded": 1, "failed": 0}
    rc, out, ctrl = _run_batch(monkeypatch, capsys, tmp_path, final,
                               mutation_token="cfg-token")
    assert rc == 0 and out["ok"] is True
    create = next(c for c in ctrl.calls if c[0] == "batch.create")
    start = next(c for c in ctrl.calls if c[0] == "batch.start")
    assert create[1]["mutation_token"] == "cfg-token"
    assert start[1]["mutation_token"].startswith("cli-") and start[1]["batch_id"] == "b-1"
    assert out["project_id"] == "p-1" and out["batch_id"] == "b-1"


def test_wait_batch_terminal_states(monkeypatch):
    for state in ("completed", "completed_with_issues", "cancelled",
                  "failed", "interrupted"):
        ctrl = FakeController(dispatch=lambda _m, _p, s=state: {"state": s})
        assert cli._wait_batch_terminal(ctrl, "b-1", timeout_s=1)["state"] == state


def test_wait_batch_terminal_ticks_and_tick_error():
    ctrl = FakeController(dispatch=lambda _m, _p: {"state": "completed"},
                          tick_error=RuntimeError("tick kaputt"))
    assert cli._wait_batch_terminal(ctrl, "b-1", timeout_s=1)["state"] == "completed"
    assert ctrl.ticks >= 1


def test_wait_batch_terminal_timeout():
    ctrl = FakeController(dispatch=lambda _m, _p: {"state": "running"})
    with pytest.raises(ServiceError) as exc:
        cli._wait_batch_terminal(ctrl, "b-1", timeout_s=-1)
    assert exc.value.code == "BATCH_TIMEOUT"
    assert exc.value.details == {"state": "running"}


def test_wait_batch_terminal_polls_until_terminal(monkeypatch):
    monkeypatch.setattr(cli, "_TICK_INTERVAL_S", 0)
    states = iter(["running", "completed"])
    ctrl = FakeController(dispatch=lambda _m, _p: {"state": next(states)})
    result = cli._wait_batch_terminal(ctrl, "b-1", timeout_s=1)
    assert result["state"] == "completed"
    assert ctrl.ticks == 2


# ---------------------------------------------------------------------------
# controller / Hilfsfunktionen
# ---------------------------------------------------------------------------

def test_methods_map_only_contract_methods():
    ctrl = FakeController(contract={"ping": {}, "shutdown": {}})
    methods = cli._methods_map(ctrl)
    assert sorted(methods) == ["ping", "shutdown"]
    assert methods["ping"]({"x": 1}) == {"ok": True}
    assert ctrl.calls == [("ping", {"x": 1})]


def test_default_project_root_variants(monkeypatch, tmp_path):
    monkeypatch.delenv("FOLEY_PROJECT_ROOT", raising=False)
    assert cli._default_project_root() is None
    monkeypatch.setenv("FOLEY_PROJECT_ROOT", "relativ")
    assert cli._default_project_root() is None
    monkeypatch.setenv("FOLEY_PROJECT_ROOT", "   ")
    assert cli._default_project_root() is None
    monkeypatch.setenv("FOLEY_PROJECT_ROOT", str(tmp_path))
    assert cli._default_project_root() == tmp_path


def test_controller_success_and_build_failures(monkeypatch, capsys, tmp_path):
    ctrl = FakeController()
    calls = _patch_build(monkeypatch, ctrl)
    seen = []
    monkeypatch.setattr(cli, "_run_controller_loop",
                        lambda controller, args: seen.append(controller) or 7)
    monkeypatch.setenv("FOLEY_PROJECT_ROOT", str(tmp_path))
    assert cli.cmd_controller(argparse.Namespace()) == 7
    assert calls == [{"initial_root": tmp_path}]
    assert seen == [ctrl]

    _patch_build(monkeypatch, exc=ServiceError("INIT_FAIL", "kein Start"))
    assert cli.cmd_controller(argparse.Namespace()) == 1
    _patch_build(monkeypatch, exc=RuntimeError("Store kaputt"))
    assert cli.cmd_controller(argparse.Namespace()) == 1
    assert "controller_init_failed" in capsys.readouterr().err


def test_close_project_quiet_swallows_errors(capsys):
    def fail(method, _params):
        raise ServiceError("FAIL", method)

    ctrl = FakeController(project=object(), dispatch=fail)
    cli._close_project_quiet(ctrl)
    assert [c[0] for c in ctrl.calls] == ["project.close", "shutdown"]

    ctrl2 = FakeController(project=None, dispatch=fail)
    cli._close_project_quiet(ctrl2)
    assert [c[0] for c in ctrl2.calls] == ["shutdown"]


# ---------------------------------------------------------------------------
# stdio-Helfer
# ---------------------------------------------------------------------------

def test_stdout_writer_encodes_and_falls_back_on_oversize():
    stream = io.BytesIO()
    writer = cli._StdoutWriter(stream)
    assert writer.write({"v": 1, "type": "response", "id": "r1", "result": {}})
    assert json.loads(stream.getvalue())["id"] == "r1"

    oversized = {"v": 1, "type": "response", "id": "r1",
                 "result": {"blob": "x" * (MAX_LINE + 16)}}
    fallback_stream = io.BytesIO()
    assert cli._StdoutWriter(fallback_stream).write(oversized)
    fallback = json.loads(fallback_stream.getvalue())
    assert fallback["error"]["code"] == "RESPONSE_TOO_LARGE"


def test_stdout_writer_returns_false_when_fallback_or_stream_fails():
    huge_id = {"v": 1, "type": "response", "id": "x" * (MAX_LINE + 16)}
    assert cli._StdoutWriter(io.BytesIO()).write(huge_id) is False

    class BadStream:
        def write(self, _data):
            raise OSError("full")

        def flush(self):
            pass

    assert cli._StdoutWriter(BadStream()).write({"ok": True}) is False


def test_stdin_reader_reads_message_and_eof():
    sink = queue.Queue()
    payload = {"v": 1, "type": "request", "id": "r1", "method": "ping", "params": {}}
    stream = io.BytesIO((json.dumps(payload) + "\n").encode("utf-8"))
    cli._StdinReader(stream, sink).run()
    assert sink.get_nowait() == payload
    assert sink.get_nowait() is None
    assert sink.empty()


def test_stdin_reader_reports_invalid_json_and_io_error():
    sink = queue.Queue()
    cli._StdinReader(io.BytesIO(b"{not json\n"), sink).run()
    failure = sink.get_nowait()
    assert isinstance(failure, cli._ReaderFailure)
    assert isinstance(failure.exc, TransportError)
    assert str(failure.exc) == "INVALID_JSON_FRAME"

    class BadRead:
        def readline(self, _limit=None):
            raise OSError("io")

    sink2 = queue.Queue()
    cli._StdinReader(BadRead(), sink2).run()
    failure2 = sink2.get_nowait()
    assert isinstance(failure2, cli._ReaderFailure)
    assert str(failure2.exc) == "IO"


# ---------------------------------------------------------------------------
# controller --stdio: Owner-Loop mit Fake-Streams
# ---------------------------------------------------------------------------

class _FakeStd:
    def __init__(self, data=b""):
        self.buffer = io.BytesIO(data)


def _run_loop(monkeypatch, controller, stdin=b"", sig=None):
    out = _FakeStd()
    monkeypatch.setattr(cli, "sys", SimpleNamespace(stdin=_FakeStd(stdin), stdout=out))
    monkeypatch.setattr(cli, "signal",
                        sig if sig is not None else SimpleNamespace(SIGINT=None, SIGTERM=None))
    return cli._run_controller_loop(controller, argparse.Namespace()), out


def _request(method, rid="r1"):
    return {"v": 1, "type": "request", "id": rid, "method": method, "params": {}}


def test_controller_loop_clean_eof(monkeypatch):
    ctrl = FakeController(contract={"shutdown": {}})
    rc, out = _run_loop(monkeypatch, ctrl)
    assert rc == 0
    assert out.buffer.getvalue() == b""
    assert ("shutdown", {}) in ctrl.calls
    assert ctrl.ticks >= 1


def test_controller_loop_request_then_shutdown(monkeypatch):
    ctrl = FakeController(contract={"ping": {}, "shutdown": {}})

    def dispatch(method, params):
        if method == "shutdown":
            ctrl._shutdown = True
            return {"ok": True}
        return {"echo": params}

    ctrl._dispatch = dispatch
    stdin = (json.dumps(_request("ping", "r1")) + "\n" +
             json.dumps(_request("shutdown", "r2")) + "\n").encode("utf-8")
    rc, out = _run_loop(monkeypatch, ctrl, stdin)
    assert rc == 0
    lines = [json.loads(line) for line in out.buffer.getvalue().splitlines()]
    assert [line["id"] for line in lines] == ["r1", "r2"]
    assert [line["type"] for line in lines] == ["response", "response"]


def test_controller_loop_tick_error_is_logged_and_eof_ends(monkeypatch):
    ctrl = FakeController(contract={"shutdown": {}}, tick_error=RuntimeError("tick"))
    rc, _ = _run_loop(monkeypatch, ctrl)
    assert rc == 0
    assert ctrl.ticks >= 1


def test_controller_loop_reader_failure_returns_one(monkeypatch):
    ctrl = FakeController(contract={"shutdown": {}})
    rc, _ = _run_loop(monkeypatch, ctrl, b"kein json\n")
    assert rc == 1
    assert ("shutdown", {}) in ctrl.calls


def test_controller_loop_dead_reader_returns_one(monkeypatch):
    class DeadReader:
        def __init__(self, _stream, _sink):
            pass

        def start(self):
            pass

        def is_alive(self):
            return False

    monkeypatch.setattr(cli, "_StdinReader", DeadReader)
    ctrl = FakeController(contract={"shutdown": {}})
    rc, _ = _run_loop(monkeypatch, ctrl)
    assert rc == 1


def test_controller_loop_alive_reader_continues_until_shutdown(monkeypatch):
    class AliveReader:
        def __init__(self, _stream, _sink):
            pass

        def start(self):
            pass

        def is_alive(self):
            return True

    monkeypatch.setattr(cli, "_StdinReader", AliveReader)
    ctrl = FakeController(contract={"shutdown": {}})

    def tick():
        ctrl.ticks += 1
        if ctrl.ticks >= 2:
            ctrl._shutdown = True

    ctrl.tick = tick
    rc, _ = _run_loop(monkeypatch, ctrl)
    assert rc == 0
    assert ctrl.ticks >= 2


def test_controller_loop_writer_failure_returns_one(monkeypatch):
    class FailWriter:
        def __init__(self, _stream):
            pass

        def write(self, _payload):
            return False

    monkeypatch.setattr(cli, "_StdoutWriter", FailWriter)
    ctrl = FakeController(contract={"ping": {}, "shutdown": {}})
    rc, _ = _run_loop(monkeypatch, ctrl,
                      (json.dumps(_request("ping")) + "\n").encode("utf-8"))
    assert rc == 1


def test_controller_loop_dispatch_transport_error_returns_one(monkeypatch):
    monkeypatch.setattr(cli, "dispatch_request",
                        lambda *_a: (_ for _ in ()).throw(TransportError("BAD_FRAME")))
    ctrl = FakeController(contract={"ping": {}, "shutdown": {}})
    rc, _ = _run_loop(monkeypatch, ctrl,
                      (json.dumps(_request("ping")) + "\n").encode("utf-8"))
    assert rc == 1


def test_controller_loop_signal_handler_marks_shutdown(monkeypatch):
    class SignalSpy:
        SIGINT = 1
        SIGTERM = 2

        def signal(self, signum, handler):
            if signum == self.SIGINT:
                raise OSError("blockiert")
            handler(signum, None)

    ctrl = FakeController(contract={"shutdown": {}})
    rc, _ = _run_loop(monkeypatch, ctrl, sig=SignalSpy())
    assert rc == 0
    assert ctrl.shutdown_requested is True
    assert ("shutdown", {}) in ctrl.calls
