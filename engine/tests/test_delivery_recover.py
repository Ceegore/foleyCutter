"""Recovery-Aktionspfade (Rollback/Finish/Adopt/Abandon/Default)."""

from __future__ import annotations

import shutil
from types import SimpleNamespace

import pytest

from foley_engine import delivery

UUID = "00000000-0000-4000-8000-000000000001"


class _P:
    id = UUID
    root = None

    def mutate(self, method, token, params, fn):
        return fn()


def _env(monkeypatch, tmp_path, *, outcome, intent, preview=None,
         staging=None, publish=None, verify=None, load_states=None):
    target = tmp_path / "target"
    target.mkdir(exist_ok=True)
    monkeypatch.setattr(delivery, "recover_target", lambda *a: outcome)
    monkeypatch.setattr(delivery, "_staging_state",
                        lambda *a: staging or (None, "invalid"))
    monkeypatch.setattr(delivery, "_staged_source",
                        lambda *a: tmp_path / "source")
    monkeypatch.setattr(delivery, "_cleanup_staging", lambda *a: None)
    if preview is not None:
        monkeypatch.setattr(delivery, "preview", preview)
    if publish is not None:
        monkeypatch.setattr(delivery, "_publish_no_replace", publish)
    monkeypatch.setattr(delivery, "verify_export",
                        lambda *a: verify or {"status": "ok"})
    states = iter(load_states or [intent])

    def load(_p, _run):
        state = next(states, intent)
        return state if isinstance(state, dict) else {"state": state,
                                                      **intent}

    monkeypatch.setattr(delivery.ledger, "load_intent", load)
    monkeypatch.setattr(delivery.ledger, "transition", lambda *a: {})
    monkeypatch.setattr(delivery.ledger, "commit_historical",
                        lambda *a: None)
    return target, _P()


def _q(target, kind="folder", action="finish"):
    return {"kind": kind, "action": action, "mutation_token": "t",
            "target": str(target)}


def test_recover_rollback_paths(monkeypatch, tmp_path):
    outcome = {"action": "publish_after_guard", "run_id": "r1"}
    intent = {"run_id": "r1", "entries": [{"candidate_id": "c1"}],
              "preview_hash": "h", "published_physical_ref": "out"}
    target, p = _env(monkeypatch, tmp_path, outcome=outcome, intent=intent,
                     staging=(None, "invalid"))
    result = delivery.recover(p, {}, _q(target, action="rollback"))
    assert result["status"] == "invalid"

    root = tmp_path / "stage"
    root.mkdir()
    target, p = _env(monkeypatch, tmp_path, outcome=outcome, intent=intent,
                     staging=(root, "valid"))
    monkeypatch.setattr(delivery.shutil, "rmtree",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("x")))
    assert delivery.recover(p, {}, _q(target, action="rollback"))["status"] == "invalid"

    target, p = _env(monkeypatch, tmp_path, outcome=outcome, intent=intent,
                     staging=(root, "valid"))
    monkeypatch.setattr(delivery.shutil, "rmtree", lambda *a, **k: None)
    assert delivery.recover(p, {}, _q(target, action="rollback"))["status"] == "invalid"
    monkeypatch.undo()

    for state, expected_ok in (("committed", True), ("publishing", False)):
        stage = tmp_path / ("stage-" + state)
        stage.mkdir()
        target, p = _env(monkeypatch, tmp_path, outcome=outcome,
                         intent={**intent, "state": state},
                         staging=(stage, "valid"), load_states=[state])
        if expected_ok:
            assert delivery.recover(
                p, {}, _q(target, action="rollback"))["status"] == "ok"
        else:
            with pytest.raises(delivery.ledger.LedgerError) as caught:
                delivery.recover(p, {}, _q(target, action="rollback"))
            assert caught.value.code == "STALE_RUN"
        monkeypatch.undo()


def test_recover_finish_entry_and_authorization_paths(monkeypatch, tmp_path):
    outcome = {"action": "publish_after_guard", "run_id": "r1"}
    base = {"run_id": "r1", "entries": [], "preview_hash": "h",
            "published_physical_ref": "out"}
    root = tmp_path / "stage"
    root.mkdir()
    target, p = _env(monkeypatch, tmp_path, outcome=outcome, intent=base,
                     staging=(root, "valid"))
    assert delivery.recover(p, {}, _q(target))["status"] == "invalid"

    intent = {**base, "entries": [{"candidate_id": 1}]}
    target, p = _env(monkeypatch, tmp_path, outcome=outcome, intent=intent,
                     staging=(root, "valid"))
    assert delivery.recover(p, {}, _q(target))["status"] == "invalid"

    intent = {**base, "entries": [{"candidate_id": "c1"}],
              "candidate_ids": ["c1"], "zip_name": "z.zip",
              "preview_hash": "h"}
    target, p = _env(monkeypatch, tmp_path, outcome=outcome, intent=intent,
                     staging=(root, "valid"),
                     preview=lambda *a: (_ for _ in ()).throw(
                         RuntimeError("x")))
    with pytest.raises(delivery.ExportError) as caught:
        delivery.recover(p, {}, _q(target, kind="zip"))
    assert caught.value.code == "AUTHORIZATION_STALE"

    intent = {**base, "entries": [{"candidate_id": "c1"}],
              "candidate_ids": ["c1"], "preview_hash": "h"}
    no_ref = {**intent, "published_physical_ref": None}
    target, p = _env(monkeypatch, tmp_path, outcome=outcome, intent=no_ref,
                     staging=(root, "valid"),
                     preview=lambda *a: {"preview_hash": "h"})
    assert delivery.recover(p, {}, _q(target))["status"] == "invalid"

    (target / "out").write_bytes(b"exists")
    target, p = _env(monkeypatch, tmp_path, outcome=outcome, intent=intent,
                     staging=(root, "valid"),
                     preview=lambda *a: {"preview_hash": "h"})
    assert delivery.recover(p, {}, _q(target))["status"] == "invalid"


def test_recover_finish_publish_and_commit_paths(monkeypatch, tmp_path):
    outcome = {"action": "publish_after_guard", "run_id": "r1"}
    intent = {"run_id": "r1", "entries": [{"candidate_id": "c1"}],
              "candidate_ids": ["c1"], "preview_hash": "h",
              "published_physical_ref": "out"}
    root = tmp_path / "stage"
    root.mkdir()
    target, p = _env(monkeypatch, tmp_path, outcome=outcome, intent=intent,
                     staging=(root, "valid"),
                     preview=lambda *a: {"preview_hash": "h"},
                     publish=lambda *a, **k: (_ for _ in ()).throw(
                         OSError("pub")))
    with pytest.raises(delivery.ExportError) as caught:
        delivery.recover(p, {}, _q(target))
    assert caught.value.code == "PUBLISH_FAILED"

    target, p = _env(monkeypatch, tmp_path, outcome=outcome, intent=intent,
                     staging=(root, "valid"),
                     preview=lambda *a: {"preview_hash": "h"},
                     publish=lambda *a, **k: None,
                     verify={"status": "invalid"})
    with pytest.raises(delivery.ExportError) as caught:
        delivery.recover(p, {}, _q(target))
    assert caught.value.code == "POST_PUBLISH_CONFLICT"

    target, p = _env(monkeypatch, tmp_path, outcome=outcome,
                     intent={**intent, "state": "committed"},
                     staging=(root, "valid"),
                     preview=lambda *a: {"preview_hash": "h"},
                     publish=lambda *a, **k: None, load_states=["committed"])
    assert delivery.recover(p, {}, _q(target))["status"] == "ok"

    target, p = _env(monkeypatch, tmp_path, outcome=outcome,
                     intent={**intent, "state": "publishing"},
                     staging=(root, "valid"),
                     preview=lambda *a: {"preview_hash": "h"},
                     publish=lambda *a, **k: None, load_states=["publishing"])
    with pytest.raises(delivery.ledger.LedgerError) as caught:
        delivery.recover(p, {}, _q(target))
    assert caught.value.code == "STALE_RUN"


def test_recover_adopt_abandon_and_default(monkeypatch, tmp_path):
    outcome = {"action": "adopt_historical", "run_id": "r1"}
    target, p = _env(monkeypatch, tmp_path, outcome=outcome,
                     intent={"run_id": "r1", "entries": []},
                     staging=(None, "missing"), load_states=["committed"])
    assert delivery.recover(p, {}, _q(target))["status"] == "ok"

    target, p = _env(monkeypatch, tmp_path, outcome=outcome,
                     intent={"run_id": "r1", "entries": []},
                     staging=(None, "missing"), load_states=["publishing"])
    with pytest.raises(delivery.ledger.LedgerError) as caught:
        delivery.recover(p, {}, _q(target))
    assert caught.value.code == "STALE_RUN"

    root = tmp_path / "stage"
    root.mkdir()
    target, p = _env(monkeypatch, tmp_path, outcome=outcome,
                     intent={"run_id": "r1", "entries": [], "state": "prepared"},
                     staging=(root, "valid"), load_states=["prepared"])
    assert delivery.recover(p, {}, _q(target))["status"] == "ok"

    outcome = {"action": "abandon", "run_id": "r1"}
    target, p = _env(monkeypatch, tmp_path, outcome=outcome,
                     intent={"run_id": "r1", "state": "committed"},
                     load_states=["committed"])
    assert delivery.recover(p, {}, _q(target, action="rollback"))["status"] == "ok"
    target, p = _env(monkeypatch, tmp_path, outcome=outcome,
                     intent={"run_id": "r1", "state": "publishing"},
                     load_states=["publishing"])
    with pytest.raises(delivery.ledger.LedgerError) as caught:
        delivery.recover(p, {}, _q(target, action="rollback"))
    assert caught.value.code == "STALE_RUN"

    target, p = _env(monkeypatch, tmp_path,
                     outcome={"action": "weird", "run_id": "r1"},
                     intent={"run_id": "r1"})
    assert delivery.recover(p, {}, _q(target))["status"] == "invalid"
