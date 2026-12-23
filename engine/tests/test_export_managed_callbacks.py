"""Start-Callbacks und _recover_finish-Randpfade."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from foley_engine import export_managed as em

UUID = "00000000-0000-4000-8000-000000000001"


class _P:
    id = UUID
    root = None
    db = None

    def mutate(self, method, token, params, fn):
        return fn()


def _start_env(monkeypatch, tmp_path, *, pending=None, report=None,
               load_state="publishing", ready=False, target_id="tid"):
    case = tmp_path / f"case-{uuid.uuid4().hex}"
    target = case / "target"
    work = case / "work"
    target.mkdir(parents=True)
    work.mkdir()
    staged = work / "stage"
    staged.mkdir()
    layout = {"base": work / "base", "staged": staged,
              "retired": work / "retired",
              "backup_audio": work / "retired" / "audio",
              "backup_sidecar": work / "retired" / "sidecar",
              "backup_new": work / "new-retired",
              "staged_manifest": staged / "manifest.json"}
    monkeypatch.setattr(em, "_validate_args", lambda *a, **k: {
        "preview_args": {"candidate_ids": [], "mode": "full"},
        "target": target, "work_root": work})
    monkeypatch.setattr(em, "_target_token", lambda *a, **k: "tok")
    monkeypatch.setattr(em, "preview", lambda *a, **k: {
        "preview_hash": "a" * 64, "count": 1, "unchanged_count": 0,
        "blocked": [], "items": [], "authorization_hash": "auth",
        "logical_target_id": "lid"})
    monkeypatch.setattr(em.ledger, "schema_ready", lambda *a, **k: ready)
    monkeypatch.setattr(em, "_target_row", lambda *a, **k: target_id)
    monkeypatch.setattr(em, "_legacy_target_row", lambda *a, **k: None)
    monkeypatch.setattr(em.ledger, "baseline_map", lambda *a, **k: {})
    monkeypatch.setattr(em, "_work_layout", lambda *a, **k: layout)
    monkeypatch.setattr(em, "_mkdir_private", lambda *a, **k: None)
    monkeypatch.setattr(em, "_same_volume", lambda *a, **k: True)
    monkeypatch.setattr(em, "_materialize", lambda *a, **k: [])
    monkeypatch.setattr(em, "_verify_stage", lambda *a, **k: None)
    monkeypatch.setattr(em, "_backup_old", lambda *a, **k: None)
    monkeypatch.setattr(em, "_existing_unfinished_intent",
                        lambda *a, **k: pending)
    monkeypatch.setattr(em.ledger, "ensure_schema", lambda *a, **k: None)
    monkeypatch.setattr(em, "_register", lambda *a, **k: "tid")
    monkeypatch.setattr(em.ledger, "append_intent", lambda *a, **k: None)
    monkeypatch.setattr(em.ledger, "transition", lambda *a, **k: {})
    monkeypatch.setattr(em.ledger, "load_intent",
                        lambda *a, **k: {"state": load_state})
    monkeypatch.setattr(em.ledger, "commit_delivery", lambda *a, **k: None)
    monkeypatch.setattr(em, "_publish", lambda *a, **k: None)
    monkeypatch.setattr(em, "_verify_target",
                        lambda *a, **k: report or {"status": "ok"})
    monkeypatch.setattr(em, "_cleanup", lambda *a, **k: None)
    return _P()


def test_start_callback_errors(monkeypatch, tmp_path):
    # Vor dem Lauf bekannt bzw. erst innerhalb der Mutation sichtbar.
    for target_id in ("tid", None):
        p = _start_env(monkeypatch, tmp_path, pending={"run_id": "other"},
                       target_id=target_id)
        with pytest.raises(em.ExportError) as caught:
            em.start(p, {}, {"mutation_token": "t", "preview_hash": "a" * 64})
        assert caught.value.code == "DELIVERY_PENDING"

    p = _start_env(monkeypatch, tmp_path, report={"status": "invalid"})
    with pytest.raises(em.ExportError) as caught:
        em.start(p, {}, {"mutation_token": "t", "preview_hash": "a" * 64})
    assert caught.value.code == "POST_PUBLISH_CONFLICT"

    p = _start_env(monkeypatch, tmp_path, load_state="prepared")
    with pytest.raises(em.ledger.LedgerError) as caught:
        em.start(p, {}, {"mutation_token": "t", "preview_hash": "a" * 64})
    assert caught.value.code == "STALE_RUN"

    p = _start_env(monkeypatch, tmp_path, ready=True, target_id=None,
                   report={"status": "invalid"})
    with pytest.raises(em.ExportError) as caught:
        em.start(p, {}, {"mutation_token": "t", "preview_hash": "a" * 64})
    assert caught.value.code == "POST_PUBLISH_CONFLICT"


def _finish_env(monkeypatch, tmp_path, *, intent, staged=(True, True),
                expected=None, report=None, load_state="publishing",
                folder_preview=None, preview_from_intent=None):
    target = tmp_path / "target"
    target.mkdir(exist_ok=True)
    intent.setdefault("target_root_absolute", str(target))
    layout = {"staged_manifest": tmp_path / "staged.json"}
    layout["staged_manifest"].write_bytes(b"{}")
    seq = iter(staged)
    monkeypatch.setattr(em, "_staged_intact", lambda *a, **k: next(seq))
    monkeypatch.setattr(em.mf, "parse", lambda _raw: {"run_id": "r1"})
    monkeypatch.setattr(em.mf, "expected_members",
                        lambda _doc: expected or {})
    monkeypatch.setattr(em, "_backup_missing_check", lambda *a, **k: None)
    monkeypatch.setattr(em, "_folder_preview",
                        lambda *a, **k: folder_preview or {
                            "preview_hash": "auth"})
    if preview_from_intent is not None:
        monkeypatch.setattr(em, "_folder_preview_from_intent",
                            lambda *a, **k: preview_from_intent)
    monkeypatch.setattr(em, "_publish_resume", lambda *a, **k: None)
    monkeypatch.setattr(em, "_verify_target",
                        lambda *a, **k: report or {"status": "ok"})
    monkeypatch.setattr(em, "_cleanup", lambda *a, **k: None)
    monkeypatch.setattr(em.ledger, "transition", lambda *a, **k: {})
    monkeypatch.setattr(em.ledger, "commit_delivery", lambda *a, **k: None)
    monkeypatch.setattr(em.ledger, "load_intent",
                        lambda *a, **k: {"state": load_state})
    return _P(), target, layout


def _finish_intent(state="publishing", *, candidate_auth=True, **overrides):
    intent = {"run_id": "r1", "state": state, "preview_hash": "prev",
              "entries_new": [], "entries_before": []}
    if candidate_auth:
        intent["candidate_ids"] = ["c1"]
        intent["authorization_hash"] = "auth"
    intent.update(overrides)
    return intent


def test_recover_finish_stage_and_authorization_errors(monkeypatch, tmp_path):
    p, target, layout = _finish_env(
        monkeypatch, tmp_path, intent=_finish_intent(), staged=(False,))
    with pytest.raises(em.ExportError) as caught:
        em._recover_finish(p, {}, {"mutation_token": "t"},
                           _finish_intent(), layout, target)
    assert caught.value.code == "STAGE_CORRUPT"

    p, target, layout = _finish_env(
        monkeypatch, tmp_path, intent=_finish_intent(candidate_auth=False),
        preview_from_intent={"preview_hash": "wrong", "blocked": []})
    with pytest.raises(em.ExportError) as caught:
        em._recover_finish(p, {}, {"mutation_token": "t"},
                           _finish_intent(candidate_auth=False), layout,
                           target)
    assert caught.value.code == "AUTHORIZATION_STALE"

    p, target, layout = _finish_env(
        monkeypatch, tmp_path, intent=_finish_intent(candidate_auth=False),
        preview_from_intent={"preview_hash": "prev",
                             "blocked": [{"candidate_id": "c1"}]})
    with pytest.raises(em.ExportError) as caught:
        em._recover_finish(p, {}, {"mutation_token": "t"},
                           _finish_intent(candidate_auth=False), layout,
                           target)
    assert caught.value.code == "AUTHORIZATION_STALE"

    p, target, layout = _finish_env(
        monkeypatch, tmp_path, intent=_finish_intent(), staged=(True, False))
    with pytest.raises(em.ExportError) as caught:
        em._recover_finish(p, {}, {"mutation_token": "t"},
                           _finish_intent(), layout, target)
    assert caught.value.code == "STAGE_CORRUPT"


def test_recover_finish_entry_errors(monkeypatch, tmp_path):
    entry = {"candidate_id": "c1", "name": "a.wav"}
    intent = _finish_intent(entries_new=[entry])
    p, target, layout = _finish_env(monkeypatch, tmp_path, intent=intent,
                                   expected={})
    with pytest.raises(em.ExportError) as caught:
        em._recover_finish(p, {}, {"mutation_token": "t"}, intent, layout,
                           target)
    assert caught.value.code == "STAGE_CORRUPT"

    (target / "a.wav").write_bytes(b"x")
    p, target, layout = _finish_env(
        monkeypatch, tmp_path, intent=intent,
        expected={"a.wav": {"size_bytes": 1, "sha256": "0" * 64}})
    with pytest.raises(em.ExportError) as caught:
        em._recover_finish(p, {}, {"mutation_token": "t"}, intent, layout,
                           target)
    assert caught.value.code == "FOREIGN_BYTES"


def test_recover_finish_manifest_and_blocked_branch_paths(monkeypatch, tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    (target / "manifest.json").write_bytes(b"x")
    live_sha = em.mf.sha256_bytes(b"x")
    intent = _finish_intent("bad", old_manifest_sha256=None,
                            manifest_sha256=live_sha)
    p, target, layout = _finish_env(monkeypatch, tmp_path, intent=intent)
    with pytest.raises(em.ExportError) as caught:
        em._recover_finish(p, {}, {"mutation_token": "t"}, intent, layout,
                           target)
    assert caught.value.code == "BAD_STATE"

    intent2 = _finish_intent("bad", candidate_auth=False)
    p, target, layout = _finish_env(
        monkeypatch, tmp_path, intent=intent2,
        preview_from_intent={"preview_hash": "prev",
                             "blocked": [{"candidate_id": None}]})
    with pytest.raises(em.ExportError) as caught:
        em._recover_finish(p, {}, {"mutation_token": "t"}, intent2, layout,
                           target)
    assert caught.value.code == "BAD_STATE"


def test_recover_finish_state_and_commit_paths(monkeypatch, tmp_path):
    intent = _finish_intent("prepared")
    p, target, layout = _finish_env(monkeypatch, tmp_path, intent=intent)
    result = em._recover_finish(p, {}, {"mutation_token": "t"},
                                intent, layout, target)
    assert result["action"] == "finish"

    p, target, layout = _finish_env(monkeypatch, tmp_path,
                                   intent=_finish_intent("bad"))
    with pytest.raises(em.ExportError) as caught:
        em._recover_finish(p, {}, {"mutation_token": "t"},
                           _finish_intent("bad"), layout, target)
    assert caught.value.code == "BAD_STATE"

    p, target, layout = _finish_env(monkeypatch, tmp_path,
                                   intent=_finish_intent(),
                                   report={"status": "invalid"})
    with pytest.raises(em.ExportError) as caught:
        em._recover_finish(p, {}, {"mutation_token": "t"},
                           _finish_intent(), layout, target)
    assert caught.value.code == "POST_PUBLISH_CONFLICT"

    p, target, layout = _finish_env(monkeypatch, tmp_path,
                                   intent=_finish_intent(),
                                   load_state="prepared")
    with pytest.raises(em.ledger.LedgerError) as caught:
        em._recover_finish(p, {}, {"mutation_token": "t"},
                           _finish_intent(), layout, target)
    assert caught.value.code == "STALE_RUN"
