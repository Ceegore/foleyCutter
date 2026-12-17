"""Rand- und Fehlerpfadtests fuer foley_engine.extras."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from foley_engine import extras


def _binding(**overrides):
    row = {"action": "play_pause", "code": "KeyA", "context": "global",
           "modifiers": []}
    row.update(overrides)
    return row


def test_helpers_validation():
    with pytest.raises(ValueError, match="BAD_SCOPE"):
        extras._scope("1bad")
    with pytest.raises(ValueError, match="BAD_KEY"):
        extras._key("bad key")
    with pytest.raises(ValueError, match="VALUE_NOT_JSON"):
        extras._json(object())
    with pytest.raises(ValueError, match="SETTINGS_CORRUPT"):
        extras._parse("{")


def test_validate_keymap_errors():
    with pytest.raises(ValueError, match="BAD_KEYMAP"):
        extras.validate_keymap("nope")
    with pytest.raises(ValueError, match="BAD_KEYMAP"):
        extras.validate_keymap([None] * (extras._MAX_KEYMAP + 1))
    with pytest.raises(ValueError, match="BAD_BINDING"):
        extras.validate_keymap(["nope"])
    with pytest.raises(ValueError, match="BAD_BINDING"):
        extras.validate_keymap([_binding(extra=1)])
    with pytest.raises(ValueError, match="BAD_BINDING"):
        extras.validate_keymap([_binding(context="nope")])
    with pytest.raises(ValueError, match="BAD_BINDING"):
        extras.validate_keymap([_binding(code="Nope")])
    with pytest.raises(ValueError, match="BAD_BINDING"):
        extras.validate_keymap([_binding(modifiers="Ctrl")])
    with pytest.raises(ValueError, match="BAD_BINDING"):
        extras.validate_keymap([_binding(modifiers=["Ctrl", "Ctrl"])])
    with pytest.raises(ValueError, match="BAD_BINDING"):
        extras.validate_keymap([_binding(modifiers=["Hyper"])])
    with pytest.raises(ValueError, match="RESERVED_SHORTCUT"):
        extras.validate_keymap([_binding(code="F5")])
    with pytest.raises(ValueError, match="RESERVED_SHORTCUT"):
        extras.validate_keymap([_binding(modifiers=["Meta"])])
    valid = extras.validate_keymap([_binding()])
    assert valid[0]["key"] == "KeyA"


def test_settings_get_and_set_errors():
    with pytest.raises(ValueError, match="BAD_KEYS"):
        extras._settings_get(None, {"scope": "app", "keys": "nope"})
    with pytest.raises(ValueError, match="BAD_KEYS"):
        extras._settings_get(None, {"scope": "app", "keys": ["k"] * 257})
    p = SimpleNamespace(db=object())
    assert extras._settings_get(p, {"scope": "app", "keys": []}) == {
        "scope": "app", "values": {}}

    with pytest.raises(ValueError, match="BAD_MUTATION_TOKEN"):
        extras._settings_set(None, {"scope": "app", "mutation_token": ""})
    with pytest.raises(ValueError, match="BAD_ENTRIES"):
        extras._settings_set(None, {"scope": "app", "mutation_token": "t",
                                    "entries": []})
    with pytest.raises(ValueError, match="BAD_ENTRIES"):
        extras._settings_set(None, {"scope": "app", "mutation_token": "t",
                                    "entries": [{"key": "k"}]})
    with pytest.raises(ValueError, match="VALUE_TOO_LARGE"):
        extras._settings_set(None, {"scope": "app", "mutation_token": "t",
                                    "entries": [{"key": "k",
                                                 "value": "x" * 65537}]})


def test_separator_and_calibration_errors():
    with pytest.raises(ValueError, match="BAD_JOB_ID"):
        extras._separator_cancel(None, {})
    with pytest.raises(ValueError, match="SEPARATOR_JOB_UNKNOWN"):
        extras._separator_cancel(None, {"job_id": "job"})
    with pytest.raises(ValueError, match="BAD_PROFILE_HASH"):
        extras._calibration_status(None, {"profile_hash": "nope"})
    with pytest.raises(ValueError, match="BAD_PROFILE_HASH"):
        extras._calibration_status(None, {"profile_hash": 1})


def test_settings_get_selected_keys():
    class Cur:
        def fetchall(self):
            return [{"key": "a", "value_json": "1"}]

    class DB:
        def execute(self, sql, params):
            assert "key IN (?)" in sql and params == ("app", "a")
            return Cur()

    p = SimpleNamespace(db=DB())
    assert extras._settings_get(p, {"scope": "app", "keys": ["a"]}) == {
        "scope": "app", "values": {"a": 1}}


def test_handle_dispatch_edge_paths(monkeypatch):
    monkeypatch.setattr(extras.loops, "handle",
                        lambda p, tools, method, q: {"routed": method})
    routed = extras.handle(None, {}, extras.loops.METHODS[0], {})
    assert routed["routed"] == extras.loops.METHODS[0]
    with pytest.raises(ValueError, match="UNKNOWN_METHOD"):
        extras.handle(None, {}, "nope", {})
    with pytest.raises(ValueError, match="BAD_PARAMS"):
        extras.handle(None, {}, "settings.get", [])
    monkeypatch.setattr(extras, "METHODS", extras.METHODS + ("extra",))
    with pytest.raises(ValueError, match="UNKNOWN_METHOD"):
        extras.handle(None, {}, "extra", {})
    view = extras._ProjectView(SimpleNamespace(root=Path("x")), object())
    assert view.root == Path("x")
