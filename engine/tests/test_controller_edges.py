"""Fehler- und Randpfadtests fuer foley_engine.controller."""

from __future__ import annotations

import hashlib
import json
import sys
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from foley_engine import batch, controller
from foley_engine.lib.rpc import ServiceError
from foley_engine.store import DB_NAME, META_NAME, Project, StoreError


def _entry():
    return {"params": {"type": "object"}, "result": {"type": "object"}}


def _contract(*methods):
    return {method: _entry() for method in methods}


def _controller(methods=("hello",), **kwargs):
    return controller.Controller(contract=_contract(*methods), tools={}, **kwargs)


@contextmanager
def _service_error(code):
    try:
        yield
    except ServiceError as exc:
        assert exc.code == code, (exc.code, code)
    else:
        raise AssertionError("ServiceError erwartet: " + str(code))


def _write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def _shared_dir(tmp_path):
    path = tmp_path / "shared"
    path.mkdir()
    return path


# ---------------------------------------------------------------------------
# Contract-Loader
# ---------------------------------------------------------------------------

def test_load_contract_missing_and_invalid(tmp_path, monkeypatch):
    path = tmp_path / "rpc.json"
    shared = _shared_dir(tmp_path)
    with _service_error("CONTRACT_MISSING"):
        controller._load_contract_map(path, shared_dir=shared)
    path.write_text("{", encoding="utf-8")
    with _service_error("CONTRACT_INVALID"):
        controller._load_contract_map(path, shared_dir=shared)
    for text in ("[]", "{}"):
        path.write_text(text, encoding="utf-8")
        with _service_error("CONTRACT_INVALID"):
            controller._load_contract_map(path, shared_dir=shared)

    path.write_text(json.dumps({"m": _entry()}), encoding="utf-8")
    original = Path.read_bytes

    def boom(_self):
        raise OSError("read")

    monkeypatch.setattr(Path, "read_bytes", boom)
    with _service_error("CONTRACT_UNREADABLE"):
        controller._load_contract_map(path, shared_dir=shared)
    monkeypatch.setattr(Path, "read_bytes", original)


def test_load_contract_ref_without_shared(tmp_path):
    path = tmp_path / "rpc.json"
    _write_json(path, {"m": {
        "params": {"$ref": "foley.candidate.dto"},
        "result": {"type": "object"}}})
    with _service_error("CONTRACT_INVALID"):
        controller._load_contract_map(path, shared_dir=tmp_path / "missing")


def test_load_shared_candidate_paths(tmp_path):
    shared = _shared_dir(tmp_path)
    assert controller._load_shared_candidate(shared) is None
    (shared / "candidate.dto.json").write_text("{", encoding="utf-8")
    with _service_error("CONTRACT_INVALID"):
        controller._load_shared_candidate(shared)
    (shared / "candidate.dto.json").write_text("[]", encoding="utf-8")
    with _service_error("CONTRACT_INVALID"):
        controller._load_shared_candidate(shared)
    _write_json(shared / "candidate.dto.json", {"type": "object", "$id": "id"})
    assert controller._load_shared_candidate(shared)["type"] == "object"


def test_resolve_candidate_refs_and_skip_shapes():
    shared = {"type": "object", "$id": "ignored", "title": "DTO"}
    doc = {
        "meta": "skip",
        "m": {"params": {"type": "object",
                         "properties": {"c": {"$ref": "foley.candidate.dto"}}},
              "result": {"$schema": "https://json-schema.org/draft/2020-12/schema",
                         "type": "object"}},
    }
    controller._resolve_candidate_refs(doc, shared)
    child = doc["m"]["params"]["properties"]["c"]
    assert child["type"] == "object" and "$id" not in child
    assert doc["m"]["result"]["type"] == "object"
    doc2 = {"m": {"params": "not-object", "result": {"$ref": "#/$defs/foley.candidate.dto"}}}
    controller._resolve_candidate_refs(doc2, shared)
    assert doc2["m"]["params"] == "not-object"
    assert doc2["m"]["result"]["title"] == "DTO"


def test_build_validators_errors_and_strip_local_ids(monkeypatch):
    monkeypatch.setattr(controller, "Draft202012Validator", None)
    with _service_error("JSONSCHEMA_MISSING"):
        controller._build_validators({})
    monkeypatch.undo()
    for contract in (
        {"m": {}},
        {"m": {"params": [], "result": {}}},
        {"m": {"params": {"$schema": "http://wrong", "type": "object"},
               "result": {"type": "object"}}},
    ):
        with _service_error("CONTRACT_INVALID"):
            controller._build_validators(contract)
    schema = {"$id": "root", "properties": {"x": {"$id": "child", "type": "object"}}}
    controller._strip_local_ids(schema)
    assert schema["$id"] == "root"
    assert "$id" not in schema["properties"]["x"]


# ---------------------------------------------------------------------------
# Tools-Loader
# ---------------------------------------------------------------------------

def _tool_config(tmp_path, tools):
    path = tmp_path / "tools.json"
    _write_json(path, {"tools": tools})
    return path


def _tool_entry(path, sha=None):
    if sha is None:
        sha = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    return {"path": str(path), "sha256": sha}


def test_load_tools_missing_and_structure_errors(tmp_path, monkeypatch):
    path = tmp_path / "tools.json"
    with _service_error("TOOLS_CONFIG_MISSING"):
        controller._load_tools(path)
    path.write_text("{", encoding="utf-8")
    with _service_error("TOOLS_CONFIG_INVALID"):
        controller._load_tools(path)
    for value in ([], {"tools": []}):
        _write_json(path, value)
        with _service_error("TOOLS_CONFIG_INVALID"):
            controller._load_tools(path)
    original = Path.read_text

    def boom(self, *a, **k):
        raise OSError("read")

    path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(Path, "read_text", boom)
    with _service_error("TOOLS_CONFIG_INVALID"):
        controller._load_tools(path)
    monkeypatch.setattr(Path, "read_text", original)


def test_load_tools_entry_errors(tmp_path):
    tool = tmp_path / "tool.exe"
    tool.write_bytes(b"tool")
    valid = _tool_entry(tool)
    cases = [
        ({}, "TOOLS_CONFIG_INVALID"),
        ({"ffmpeg": 1}, "TOOLS_CONFIG_INVALID"),
        ({"ffmpeg": {"path": "", "sha256": "a" * 64}}, "TOOLS_CONFIG_INVALID"),
        ({"ffmpeg": {"path": str(tool), "sha256": ""}}, "TOOLS_CONFIG_INVALID"),
        ({"ffmpeg": {"path": "tool.exe", "sha256": "a" * 64}}, "TOOLS_CONFIG_INVALID"),
        ({"ffmpeg": {"path": str(tmp_path / "missing.exe"), "sha256": "a" * 64}},
         "TOOLS_MISSING"),
        ({"ffmpeg": {"path": str(tool), "sha256": "0" * 64}},
         "TOOLS_HASH_MISMATCH"),
    ]
    for tools, code in cases:
        with _service_error(code):
            controller._load_tools(_tool_config(tmp_path, tools))
    loaded = controller._load_tools(_tool_config(
        tmp_path, {"ffmpeg": valid, "ffprobe": valid}))
    assert loaded == {"ffmpeg": str(tool), "ffprobe": str(tool)}


# ---------------------------------------------------------------------------
# Controller-Konstruktion und Dispatch
# ---------------------------------------------------------------------------

def test_controller_constructor_extra_errors():
    with _service_error("CONTRACT_INVALID"):
        controller.Controller(
            contract=_contract("hello"), tools={},
            extra_contracts={"x": {"x.method": _entry()}},
            extra_modules={})
    with _service_error("CONTRACT_INVALID"):
        controller.Controller(
            contract=_contract("hello"), tools={},
            extra_contracts={"x": {"hello": _entry()}},
            extra_modules={"x": lambda *a: {}})
    with _service_error("CONTRACT_INVALID"):
        controller.Controller(contract=_contract("hello", "ghost.method"),
                              tools={})


def test_controller_properties_and_tick_error(monkeypatch):
    fake_project = SimpleNamespace(epoch=3)
    ctrl = _controller(("hello",), project=fake_project)
    assert ctrl.project is fake_project
    assert ctrl.shutdown_requested is False
    assert ctrl.epoch == "3"
    assert "hello" in ctrl.contract

    def boom(_project, _tools):
        raise RuntimeError("tick")

    monkeypatch.setattr(batch, "tick", boom)
    ctrl.tick()


def test_dispatch_errors(monkeypatch):
    ctrl = _controller(("hello", "candidates.list"))
    with _service_error("UNKNOWN_METHOD"):
        ctrl.dispatch("nope", {})
    with _service_error("BAD_PARAMS"):
        ctrl.dispatch("hello", [])
    with _service_error("NO_PROJECT"):
        ctrl.dispatch("candidates.list", {})

    ctrl._project = SimpleNamespace(epoch=1)
    del ctrl._registry["candidates.list"]
    with _service_error("UNKNOWN_METHOD"):
        ctrl.dispatch("candidates.list", {})
    ctrl._registry["candidates.list"] = lambda *_a: []
    with _service_error("INTERNAL"):
        ctrl.dispatch("candidates.list", {})


def test_lifecycle_hello_and_unknown():
    ctrl = _controller()
    with _service_error("BAD_PARAMS"):
        ctrl._handle_lifecycle("hello", {"protocol_version": "1"})
    with _service_error("PROTOCOL_MISMATCH"):
        ctrl._handle_lifecycle("hello", {"protocol_version": 0})
    with _service_error("UNKNOWN_METHOD"):
        ctrl._handle_lifecycle("nope", {})


# ---------------------------------------------------------------------------
# Close-/Doctor-/State-Pfade
# ---------------------------------------------------------------------------

def test_close_project_safely_paths(monkeypatch):
    ctrl = _controller()
    ctrl._close_project_safely()

    events = []
    project = SimpleNamespace(epoch=1, close=lambda: events.append("close"))
    ctrl = _controller(project=project)
    monkeypatch.setattr(batch, "shutdown",
                        lambda _p: (_ for _ in ()).throw(RuntimeError("x")))
    ctrl._close_project_safely()
    assert events == ["close"]

    def close_boom():
        raise RuntimeError("close")

    project2 = SimpleNamespace(epoch=1, close=close_boom)
    ctrl2 = _controller(project=project2)
    monkeypatch.setattr(batch, "shutdown", lambda _p: None)
    ctrl2._close_project_safely()


def test_doctor_tool_failures(monkeypatch):
    ctrl = _controller()
    result = ctrl._doctor()
    assert result["checks"]
    tool_ctrl = _controller()
    tool_ctrl._tools = {"ffmpeg": "x", "ffprobe": "y"}
    monkeypatch.setattr(controller.subprocess, "run",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("x")))
    tool_ctrl._doctor()
    monkeypatch.setattr(controller.subprocess, "run",
                        lambda *a, **k: SimpleNamespace(returncode=1, stdout=b""))
    tool_ctrl._doctor()
    monkeypatch.setattr(controller.subprocess, "run",
                        lambda *a, **k: SimpleNamespace(returncode=0,
                                                        stdout=b"version\n"))
    tool_ctrl._doctor()


def test_state_paths():
    ctrl = _controller()
    assert ctrl._state()["project"] is None
    ctrl._project = SimpleNamespace(id="p1", root=SimpleNamespace(name="root"))
    state = ctrl._state()
    assert state["project"]["project_id"] == "p1"


# ---------------------------------------------------------------------------
# Projekt-Lifecycle
# ---------------------------------------------------------------------------

def test_project_create_errors_and_success(tmp_path, monkeypatch):
    ctrl = _controller()
    ctrl._project = object()
    with _service_error("PROJECT_ALREADY_OPEN"):
        ctrl._project_create({"root": str(tmp_path / "x")})
    ctrl._project = None

    with _service_error("BAD_NAME"):
        ctrl._project_create({"root": str(tmp_path / "x"), "name": "  "})
    file_root = tmp_path / "file"
    file_root.write_text("x", encoding="utf-8")
    with _service_error("BAD_ROOT"):
        ctrl._project_create({"root": str(file_root), "name": "P"})
    nonempty = tmp_path / "nonempty"
    nonempty.mkdir()
    (nonempty / "child").write_text("x", encoding="utf-8")
    with _service_error("ROOT_NOT_EMPTY"):
        ctrl._project_create({"root": str(nonempty), "name": "P"})

    new_root = tmp_path / "newproject"
    created = ctrl._project_create({"root": str(new_root), "name": "P"})
    assert created["name"] == "P" and ctrl.project is not None
    ctrl._project_close()

    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setattr(controller.Project, "create",
                        lambda *a, **k: (_ for _ in ()).throw(
                            StoreError("X", "x")))
    with _service_error("X"):
        ctrl._project_create({"root": str(empty), "name": "P"})


def test_project_open_errors_and_success(tmp_path, monkeypatch):
    ctrl = _controller()
    ctrl._project = object()
    with _service_error("PROJECT_ALREADY_OPEN"):
        ctrl._project_open({"root": str(tmp_path)})
    ctrl._project = None
    with _service_error("BAD_ROOT"):
        ctrl._project_open({"root": str(tmp_path / "missing")})
    empty = tmp_path / "empty"
    empty.mkdir()
    with _service_error("PROJECT_MISSING"):
        ctrl._project_open({"root": str(empty)})

    bad = tmp_path / "badproject"
    bad.mkdir()
    (bad / DB_NAME).write_bytes(b"")
    (bad / META_NAME).write_text("{}", encoding="utf-8")
    monkeypatch.setattr(controller.Project, "open",
                        lambda *a, **k: (_ for _ in ()).throw(
                            StoreError("X", "x")))
    with _service_error("X"):
        ctrl._project_open({"root": str(bad)})
    monkeypatch.undo()

    real = tmp_path / "real"
    real.mkdir()
    project = Project.create(real, name="Real")
    project.close()
    opened = ctrl._project_open({"root": str(real)})
    assert opened["name"] == "Real"
    ctrl._project_close()
    assert ctrl._project_close() == {"project_id": None, "closed": True}


# ---------------------------------------------------------------------------
# Helpers / built controller
# ---------------------------------------------------------------------------

def test_require_absolute_dir_path_and_tools_config(tmp_path):
    for value in (None, "", "a\x00b", "relative/path"):
        with _service_error("BAD_ROOT"):
            controller._require_absolute_dir_path(value)
    assert controller._require_absolute_dir_path(str(tmp_path)) == tmp_path
    assert controller._resolve_tools_config() == (
        controller._CTR_ROOT.parent / ".local" / "tools.json")
    assert controller._resolve_tools_config(tmp_path) == (
        tmp_path / ".local" / "tools.json")


def test_wrap_extra_without_project():
    ctrl = _controller()
    handler = ctrl._wrap_extra("x", lambda *_a: {})
    with _service_error("NO_PROJECT"):
        handler("x", {})


def test_discover_extra_contracts_missing_and_module_errors(monkeypatch, tmp_path):
    monkeypatch.setattr(controller, "_CTR_ROOT", tmp_path)
    monkeypatch.setattr(controller, "_EXTRA_MAPS",
                        (("absent", "foley_engine.batch"),))
    assert controller._discover_extra_contracts() == ({}, {})

    contracts = tmp_path / "contracts"
    _write_json(contracts / "foo.json", {"foo.method": _entry()})
    monkeypatch.setattr(controller, "_EXTRA_MAPS",
                        (("foo", "foley_engine.definitely_missing_map"),))
    assert controller._discover_extra_contracts() == ({}, {})

    monkeypatch.setattr(controller.importlib, "import_module",
                        lambda _name: (_ for _ in ()).throw(
                            ModuleNotFoundError("missing dep", name="dependency")))
    with _service_error("CONTRACT_INVALID"):
        controller._discover_extra_contracts()

    monkeypatch.setattr(controller.importlib, "import_module",
                        lambda _name: (_ for _ in ()).throw(ImportError("boom")))
    with _service_error("CONTRACT_INVALID"):
        controller._discover_extra_contracts()


def test_discover_extra_contracts_module_shape_and_success(monkeypatch, tmp_path):
    monkeypatch.setattr(controller, "_CTR_ROOT", tmp_path)
    monkeypatch.setattr(controller, "_EXTRA_MAPS",
                        (("foo", "fake_extra_mod"),))
    _write_json(tmp_path / "contracts" / "foo.json",
                {"foo.method": _entry()})
    monkeypatch.setitem(sys.modules, "fake_extra_mod",
                        SimpleNamespace(handle=None, METHODS=()))
    with _service_error("CONTRACT_INVALID"):
        controller._discover_extra_contracts()

    monkeypatch.setitem(sys.modules, "fake_extra_mod",
                        SimpleNamespace(handle=lambda *a: {}, METHODS=()))
    with _service_error("CONTRACT_INVALID"):
        controller._discover_extra_contracts()

    handle = lambda *a: {}
    monkeypatch.setitem(sys.modules, "fake_extra_mod",
                        SimpleNamespace(handle=handle, METHODS=("foo.method",)))
    contracts, modules = controller._discover_extra_contracts()
    assert "foo" in contracts and modules["foo"] is handle


def test_build_controller_initial_root_and_verify(monkeypatch, tmp_path):
    fake_project = SimpleNamespace(epoch=5)
    monkeypatch.setattr(controller, "_load_tools", lambda _cfg: {})
    monkeypatch.setattr(controller, "_load_contract", lambda: _contract("hello"))
    monkeypatch.setattr(controller, "_discover_extra_contracts",
                        lambda: ({}, {}))
    monkeypatch.setattr(controller.Project, "open",
                        lambda _root: fake_project)
    built = controller.build_controller(tools_config=tmp_path / "tools.json",
                                        initial_root=tmp_path)
    assert built.project is fake_project
    monkeypatch.setattr(controller.delivery, "verify_export",
                        lambda path: {"path": str(path)})
    assert controller.verify_export_dir(tmp_path) == {"path": str(tmp_path)}
