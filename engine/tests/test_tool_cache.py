"""The tool hash that survives the process, and the FFmpeg registration built on it.

What matters: an unchanged tool is not read a second time, a changed one always
is, and a damaged cache can never make a wrong hash look right.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

import pytest

from foley_engine import __main__ as cli
from foley_engine import controller as ctl
from foley_engine import toolsetup
from foley_engine.lib import contracts
from foley_engine.lib.rpc import ServiceError

REPO = Path(__file__).resolve().parents[2]


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def reads(monkeypatch):
    """Counts how often a file is actually read for hashing."""
    seen = []
    real = contracts.sha256_file

    def counting(path):
        seen.append(str(path))
        return real(path)

    monkeypatch.setattr(contracts, "sha256_file", counting)
    return seen


@pytest.fixture
def cache(tmp_path, monkeypatch):
    path = tmp_path / "state" / "tools-cache.json"
    monkeypatch.setenv(contracts.TOOL_CACHE_ENV, str(path))
    contracts._TOOL_CACHE.clear()
    yield path
    contracts._TOOL_CACHE.clear()


def _new_process():
    """What a restart does to the in-process layer."""
    contracts._TOOL_CACHE.clear()


def test_unchanged_tool_is_read_once_across_restarts(tmp_path, cache, reads):
    tool = tmp_path / "ffmpeg.exe"
    tool.write_bytes(b"binary" * 1000)
    assert contracts.tool_sha256(tool) == _digest(b"binary" * 1000)
    assert len(reads) == 1
    stored = json.loads(cache.read_text(encoding="utf-8"))
    assert stored["version"] == 1
    assert stored["tools"][str(tool.resolve())]["sha256"] == _digest(b"binary" * 1000)
    for _ in range(3):
        _new_process()
        assert contracts.tool_sha256(tool) == _digest(b"binary" * 1000)
    assert len(reads) == 1, "an unchanged tool must not be read again"


def test_changed_content_is_read_again(tmp_path, cache, reads):
    tool = tmp_path / "ffmpeg.exe"
    tool.write_bytes(b"old build")
    assert contracts.tool_sha256(tool) == _digest(b"old build")
    tool.write_bytes(b"a newer and longer build")
    _new_process()
    assert contracts.tool_sha256(tool) == _digest(b"a newer and longer build")
    assert len(reads) == 2
    _new_process()
    assert contracts.tool_sha256(tool) == _digest(b"a newer and longer build")
    assert len(reads) == 2


def test_same_size_but_new_timestamp_is_read_again(tmp_path, cache, reads):
    tool = tmp_path / "ffprobe.exe"
    tool.write_bytes(b"AAAA")
    assert contracts.tool_sha256(tool) == _digest(b"AAAA")
    before = tool.stat()
    tool.write_bytes(b"BBBB")
    os.utime(tool, ns=(before.st_atime_ns, before.st_mtime_ns + 2_000_000_000))
    _new_process()
    assert contracts.tool_sha256(tool) == _digest(b"BBBB")
    assert len(reads) == 2


def test_replaced_file_with_restored_times_is_still_read_again(tmp_path, cache, reads):
    """Deleting and recreating a file gives it a new identity even with old times."""
    tool = tmp_path / "ffmpeg.exe"
    tool.write_bytes(b"AAAA")
    assert contracts.tool_sha256(tool) == _digest(b"AAAA")
    before = tool.stat()
    other = tmp_path / "other.exe"
    other.write_bytes(b"BBBB")
    tool.unlink()
    other.rename(tool)
    os.utime(tool, ns=(before.st_atime_ns, before.st_mtime_ns))
    _new_process()
    assert contracts.tool_sha256(tool) == _digest(b"BBBB")
    assert len(reads) == 2


@pytest.mark.parametrize("damage", [
    "not json at all",
    "[]",
    '{"version": 2, "tools": {}}',
    '{"version": 1, "tools": []}',
    '{"version": 1}',
])
def test_damaged_cache_is_ignored_and_replaced(tmp_path, cache, reads, damage):
    tool = tmp_path / "ffmpeg.exe"
    tool.write_bytes(b"payload")
    cache.parent.mkdir(parents=True)
    cache.write_text(damage, encoding="utf-8")
    assert contracts.tool_sha256(tool) == _digest(b"payload")
    assert len(reads) == 1
    assert json.loads(cache.read_text(encoding="utf-8"))["version"] == 1


def test_entry_with_wrong_shape_or_foreign_identity_is_not_trusted(tmp_path, cache, reads):
    tool = tmp_path / "ffmpeg.exe"
    tool.write_bytes(b"payload")
    key = str(tool.resolve())
    identity = list(contracts._tool_stat(tool))
    wrong = "f" * 64
    cache.parent.mkdir(parents=True)
    for entry in (
        {"identity": identity[:-1] + [identity[-1] + 1], "sha256": wrong},
        {"identity": identity, "sha256": "F" * 64},
        {"identity": identity, "sha256": "abc"},
        {"identity": identity},
        "text",
    ):
        cache.write_text(json.dumps({"version": 1, "tools": {key: entry}}), encoding="utf-8")
        _new_process()
        assert contracts.tool_sha256(tool) == _digest(b"payload")
    assert len(reads) == 5


def test_without_the_variable_nothing_is_written(tmp_path, monkeypatch, reads):
    monkeypatch.delenv(contracts.TOOL_CACHE_ENV, raising=False)
    contracts._TOOL_CACHE.clear()
    tool = tmp_path / "ffmpeg.exe"
    tool.write_bytes(b"payload")
    assert contracts.tool_sha256(tool) == _digest(b"payload")
    _new_process()
    assert contracts.tool_sha256(tool) == _digest(b"payload")
    assert len(reads) == 2
    assert [p.name for p in tmp_path.iterdir()] == ["ffmpeg.exe"]


def test_relative_cache_path_is_ignored(tmp_path, monkeypatch, reads):
    monkeypatch.setenv(contracts.TOOL_CACHE_ENV, "tools-cache.json")
    monkeypatch.chdir(tmp_path)
    contracts._TOOL_CACHE.clear()
    tool = tmp_path / "ffmpeg.exe"
    tool.write_bytes(b"payload")
    assert contracts.tool_sha256(tool) == _digest(b"payload")
    assert not (tmp_path / "tools-cache.json").exists()


def test_unwritable_cache_location_does_not_break_hashing(tmp_path, monkeypatch, reads):
    blocker = tmp_path / "file-not-folder"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setenv(contracts.TOOL_CACHE_ENV, str(blocker / "tools-cache.json"))
    contracts._TOOL_CACHE.clear()
    tool = tmp_path / "ffmpeg.exe"
    tool.write_bytes(b"payload")
    assert contracts.tool_sha256(tool) == _digest(b"payload")


def test_cache_keeps_a_bounded_number_of_tools(tmp_path, cache):
    for i in range(contracts._TOOL_CACHE_MAX + 5):
        tool = tmp_path / f"tool{i}.exe"
        tool.write_bytes(f"tool {i}".encode())
        contracts.tool_sha256(tool)
    stored = json.loads(cache.read_text(encoding="utf-8"))["tools"]
    assert len(stored) == contracts._TOOL_CACHE_MAX
    assert str((tmp_path / "tool0.exe").resolve()) not in stored
    last = tmp_path / f"tool{contracts._TOOL_CACHE_MAX + 4}.exe"
    assert str(last.resolve()) in stored
    assert not [p for p in cache.parent.iterdir() if p.suffix == ".tmp"]


# --- configuration location and the controller start -----------------------

def _fake_config(folder: Path, *, wrong_pin: bool = False) -> Path:
    tools = {}
    for name in ("ffmpeg", "ffprobe"):
        exe = folder / f"{name}.exe"
        exe.write_bytes(f"fake {name}".encode() * 100)
        pin = "0" * 64 if wrong_pin and name == "ffprobe" else _digest(exe.read_bytes())
        tools[name] = {"path": str(exe), "sha256": pin}
    config = folder / "tools.json"
    config.write_text(json.dumps({"schema_version": 1, "tools": tools}), encoding="utf-8")
    return config


def test_configuration_named_in_the_environment_wins(tmp_path, monkeypatch):
    config = tmp_path / "settings" / "tools.json"
    monkeypatch.setenv(ctl.TOOLS_CONFIG_ENV, str(config))
    assert ctl._resolve_tools_config() == config
    monkeypatch.setenv(ctl.TOOLS_CONFIG_ENV, "tools.json")
    with pytest.raises(ServiceError) as err:
        ctl._resolve_tools_config()
    assert err.value.code == "TOOLS_CONFIG_INVALID"
    monkeypatch.delenv(ctl.TOOLS_CONFIG_ENV)
    assert ctl._resolve_tools_config() == REPO / ".local" / "tools.json"
    assert ctl._resolve_tools_config(tmp_path) == tmp_path / ".local" / "tools.json"


def test_second_start_does_not_read_the_tools(tmp_path, monkeypatch, reads):
    monkeypatch.delenv(contracts.TOOL_CACHE_ENV, raising=False)
    config = _fake_config(tmp_path)
    contracts._TOOL_CACHE.clear()
    cache = ctl._use_tool_cache(config)
    assert cache == tmp_path / "tools-cache.json"
    assert os.environ[contracts.TOOL_CACHE_ENV] == str(cache)
    first = ctl._load_tools(config)
    assert len(reads) == 2
    _new_process()
    assert ctl._load_tools(config) == first
    assert len(reads) == 2, "the second start must take the hashes from the cache"
    monkeypatch.delenv(contracts.TOOL_CACHE_ENV)


def test_cache_does_not_hide_a_changed_or_wrongly_pinned_tool(tmp_path, monkeypatch, reads):
    monkeypatch.delenv(contracts.TOOL_CACHE_ENV, raising=False)
    config = _fake_config(tmp_path)
    contracts._TOOL_CACHE.clear()
    ctl._use_tool_cache(config)
    ctl._load_tools(config)
    (tmp_path / "ffmpeg.exe").write_bytes(b"swapped for something else")
    _new_process()
    with pytest.raises(ServiceError) as err:
        ctl._load_tools(config)
    assert err.value.code == "TOOLS_HASH_MISMATCH"

    other = tmp_path / "second"
    other.mkdir()
    wrong = _fake_config(other, wrong_pin=True)
    ctl._use_tool_cache(wrong)
    for _ in range(2):
        _new_process()
        with pytest.raises(ServiceError) as err:
            ctl._load_tools(wrong)
        assert err.value.code == "TOOLS_HASH_MISMATCH"
    monkeypatch.delenv(contracts.TOOL_CACHE_ENV)


# --- registering the user's FFmpeg -----------------------------------------

def _real_tools():
    pinned = REPO / ".local" / "tools.json"
    if not pinned.is_file():
        pytest.skip("no pinned FFmpeg on this machine")
    tools = json.loads(pinned.read_text(encoding="utf-8"))["tools"]
    return tools["ffmpeg"], tools["ffprobe"]


def test_register_writes_a_configuration_the_engine_accepts(tmp_path, monkeypatch, reads):
    monkeypatch.delenv(contracts.TOOL_CACHE_ENV, raising=False)
    ffmpeg, ffprobe = _real_tools()
    config = tmp_path / "user data" / "tools.json"
    contracts._TOOL_CACHE.clear()
    out = toolsetup.register(ffmpeg["path"], ffprobe["path"], str(config))
    assert out["ok"] is True
    assert out["tools"]["ffmpeg"]["sha256"] == ffmpeg["sha256"].lower()
    assert out["tools"]["ffprobe"]["sha256"] == ffprobe["sha256"].lower()
    assert out["tools"]["ffmpeg"]["version"].startswith("ffmpeg version ")
    assert out["tools"]["ffprobe"]["version"].startswith("ffprobe version ")
    doc = json.loads(config.read_text(encoding="utf-8"))
    assert doc["schema_version"] == 1 and set(doc["tools"]) == {"ffmpeg", "ffprobe"}
    assert (config.parent / "tools-cache.json").is_file()
    assert not [p for p in config.parent.iterdir() if p.suffix == ".tmp"]

    # A start after the registration finds both hashes in the cache.
    count = len(reads)
    _new_process()
    loaded = ctl._load_tools(config)
    assert loaded == {"ffmpeg": ffmpeg["path"], "ffprobe": ffprobe["path"]}
    assert len(reads) == count
    assert toolsetup.check(str(config))["ok"] is True

    doc["tools"]["ffprobe"]["sha256"] = "1" * 64
    config.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ServiceError) as err:
        toolsetup.check(str(config))
    assert err.value.code == "TOOLS_HASH_MISMATCH"
    monkeypatch.delenv(contracts.TOOL_CACHE_ENV)


def test_register_refuses_what_is_not_ffmpeg(tmp_path, monkeypatch):
    monkeypatch.delenv(contracts.TOOL_CACHE_ENV, raising=False)
    ffmpeg, ffprobe = _real_tools()
    config = tmp_path / "tools.json"
    cases = [
        ((sys.executable, ffprobe["path"]), "TOOLS_NOT_FFMPEG"),
        ((ffprobe["path"], ffmpeg["path"]), "TOOLS_NOT_FFMPEG"),
        ((str(tmp_path / "missing.exe"), ffprobe["path"]), "TOOLS_MISSING"),
        (("ffmpeg.exe", ffprobe["path"]), "TOOLS_CONFIG_INVALID"),
    ]
    for (one, two), code in cases:
        with pytest.raises(ServiceError) as err:
            toolsetup.register(one, two, str(config))
        assert err.value.code == code
        assert not config.exists(), "a refused registration must not leave a configuration"
    with pytest.raises(ServiceError) as err:
        toolsetup.register(ffmpeg["path"], ffprobe["path"], "tools.json")
    assert err.value.code == "TOOLS_CONFIG_INVALID"
    monkeypatch.delenv(contracts.TOOL_CACHE_ENV, raising=False)


def test_a_text_file_named_like_the_tool_is_refused(tmp_path, monkeypatch):
    monkeypatch.delenv(contracts.TOOL_CACHE_ENV, raising=False)
    fake = tmp_path / "ffmpeg.exe"
    fake.write_text("not a program", encoding="utf-8")
    probe = tmp_path / "ffprobe.exe"
    probe.write_text("not a program", encoding="utf-8")
    with pytest.raises(ServiceError) as err:
        toolsetup.register(str(fake), str(probe), str(tmp_path / "tools.json"))
    assert err.value.code == "TOOLS_NOT_FFMPEG"
    assert not (tmp_path / "tools.json").exists()
    monkeypatch.delenv(contracts.TOOL_CACHE_ENV, raising=False)


def test_command_line_reports_one_json_line_and_an_exit_code(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv(contracts.TOOL_CACHE_ENV, raising=False)
    missing = tmp_path / "tools.json"
    assert cli.main(["tools", "check", "--config", str(missing)]) == 1
    out = json.loads(capsys.readouterr().out.strip())
    assert out["ok"] is False and out["code"] == "TOOLS_CONFIG_MISSING" and out["message"]

    ffmpeg, ffprobe = _real_tools()
    assert cli.main(["tools", "register", "--ffmpeg", ffmpeg["path"],
                     "--ffprobe", ffprobe["path"], "--config", str(missing)]) == 0
    out = json.loads(capsys.readouterr().out.strip())
    assert out["ok"] is True and out["tools"]["ffmpeg"]["path"] == ffmpeg["path"]
    assert cli.main(["tools", "check", "--config", str(missing)]) == 0
    assert json.loads(capsys.readouterr().out.strip())["ok"] is True
    monkeypatch.delenv(contracts.TOOL_CACHE_ENV, raising=False)


# --- the check of the contract schemas --------------------------------------

def _contract():
    def obj(**props):
        return {"type": "object", "additionalProperties": False, "properties": props}
    return {
        "alpha.get": {"params": obj(id={"type": "string"}), "result": obj(n={"type": "integer"})},
        "beta.set": {"params": obj(on={"type": "boolean"}), "result": obj()},
    }


@pytest.fixture
def schema_checks(monkeypatch):
    """Counts the meta-schema checks that are actually carried out."""
    seen = []
    real = ctl.Draft202012Validator.check_schema

    def counting(schema, *args, **kwargs):
        seen.append(schema)
        return real(schema, *args, **kwargs)

    monkeypatch.setattr(ctl.Draft202012Validator, "check_schema", staticmethod(counting))
    return seen


def test_checked_schemas_are_not_checked_again(tmp_path, schema_checks):
    store = tmp_path / "state" / "contract-check.json"
    first = ctl._build_validators(_contract(), store)
    assert len(schema_checks) == 4
    doc = json.loads(store.read_text(encoding="utf-8"))
    assert doc["version"] == 1 and doc["jsonschema"] and len(doc["schemas"]) == 4
    second = ctl._build_validators(_contract(), store)
    assert len(schema_checks) == 4, "an unchanged contract must not be checked again"
    assert set(second) == set(first) == {"alpha.get", "beta.set"}
    # The validators still work when the check was skipped.
    assert not list(second["alpha.get"]["params"].iter_errors({"id": "x"}))
    assert list(second["alpha.get"]["params"].iter_errors({"id": 5}))
    assert not [p for p in store.parent.iterdir() if p.suffix == ".tmp"]


def test_only_a_changed_schema_is_checked_again(tmp_path, schema_checks):
    store = tmp_path / "contract-check.json"
    ctl._build_validators(_contract(), store)
    changed = _contract()
    changed["beta.set"]["params"]["properties"]["on"] = {"type": "integer"}
    ctl._build_validators(changed, store)
    assert len(schema_checks) == 5
    ctl._build_validators(changed, store)
    assert len(schema_checks) == 5


def test_invalid_schema_is_refused_every_time(tmp_path, schema_checks):
    import jsonschema
    store = tmp_path / "contract-check.json"
    ctl._build_validators(_contract(), store)
    broken = _contract()
    broken["beta.set"]["result"]["type"] = "no such type"
    for _ in range(2):
        with pytest.raises(jsonschema.exceptions.SchemaError):
            ctl._build_validators(broken, store)
    # The failed runs did not record anything new.
    ctl._build_validators(_contract(), store)
    assert len(json.loads(store.read_text(encoding="utf-8"))["schemas"]) == 4


@pytest.mark.parametrize("damage", [
    "not json", "[]", '{"version": 9, "jsonschema": "x", "schemas": []}',
    '{"version": 1, "jsonschema": "0.0.0-other", "schemas": ["' + "a" * 64 + '"]}',
    '{"version": 1, "schemas": "all"}',
])
def test_damaged_or_foreign_record_means_checking_everything(tmp_path, schema_checks, damage):
    store = tmp_path / "contract-check.json"
    store.write_text(damage, encoding="utf-8")
    ctl._build_validators(_contract(), store)
    assert len(schema_checks) == 4
    assert json.loads(store.read_text(encoding="utf-8"))["version"] == 1


def test_another_jsonschema_version_means_checking_everything(tmp_path, schema_checks, monkeypatch):
    store = tmp_path / "contract-check.json"
    ctl._build_validators(_contract(), store)
    monkeypatch.setattr(ctl, "_jsonschema_version", lambda: "99.0")
    ctl._build_validators(_contract(), store)
    assert len(schema_checks) == 8
    monkeypatch.setattr(ctl, "_jsonschema_version", lambda: "")
    ctl._build_validators(_contract(), store)
    assert len(schema_checks) == 12, "without a known version nothing counts as checked"


def test_without_a_record_file_every_start_checks(tmp_path, schema_checks):
    ctl._build_validators(_contract())
    ctl._build_validators(_contract())
    assert len(schema_checks) == 8
    assert list(tmp_path.iterdir()) == []


def test_unwritable_record_location_does_not_stop_the_start(tmp_path, schema_checks):
    blocker = tmp_path / "file-not-folder"
    blocker.write_text("x", encoding="utf-8")
    out = ctl._build_validators(_contract(), blocker / "contract-check.json")
    assert set(out) == {"alpha.get", "beta.set"}
    assert len(schema_checks) == 4


def test_real_contract_second_build_skips_every_check(tmp_path, schema_checks):
    contract = ctl._load_contract()
    store = tmp_path / "contract-check.json"
    ctl._build_validators(contract, store)
    total = len(schema_checks)
    assert total >= 2 * len(contract) - 1 or total > 20
    ctl._build_validators(ctl._load_contract(), store)
    assert len(schema_checks) == total
