"""Preview-/Start-Randpfade fuer verwaltete Exporte (gemockte Zustandsquellen)."""

from __future__ import annotations

import pytest

from foley_engine import export_managed as em


def _rule(cid="c1", name="a.wav", action="changed"):
    return {"candidate_id": cid, "name": name, "action": action,
            "revision_id": "r1", "artifact_id": "a1",
            "audio_sha256": "a" * 64, "sidecar_sha256": "b" * 64,
            "stable_fingerprint": "d" * 64}


def _base(logical_path="a.wav", path_key="a.wav", stable="d" * 64):
    return {"logical_path": logical_path, "path_key": path_key,
            "audio_sha256": "a" * 64, "sidecar_sha256": "b" * 64,
            "stable_fingerprint": stable}


def _preview(monkeypatch, tmp_path, *, folder, baseline=None, actual=None):
    monkeypatch.setattr(em, "_validate_args", lambda *a, **k: {
        "preview_args": {"candidate_ids": ["c1"], "mode": "full"},
        "target": tmp_path, "work_root": None})
    monkeypatch.setattr(em, "_folder_preview", lambda *a, **k: folder)
    monkeypatch.setattr(em, "_target_token", lambda *a, **k: "tok")
    monkeypatch.setattr(em, "_target_row", lambda *a, **k: "tid")
    monkeypatch.setattr(em, "_remembered_work_root", lambda *a: None)
    monkeypatch.setattr(em, "_withdrawal_reason", lambda *a: None)
    monkeypatch.setattr(em.ledger, "baseline_map",
                        lambda *a, **k: baseline or {})
    monkeypatch.setattr(em, "_actual_pair_state",
                        lambda *a, **k: actual or {})
    monkeypatch.setattr(em, "_preview_hash", lambda *a, **k: "H")
    return em.preview(None, {}, {})


def test_preview_selection_baseline_and_retention_paths(monkeypatch, tmp_path):
    skipped = _preview(monkeypatch, tmp_path, folder={
        "items": [_rule(action="conflict")], "blocked": [],
        "preview_hash": "F"})
    assert skipped["items"] == []

    conflict = _preview(monkeypatch, tmp_path, folder={
        "items": [_rule()], "blocked": [], "preview_hash": "F"},
        baseline={"c1": _base()}, actual={"c1": "conflict"})
    assert conflict["blocked"][0]["reasons"][0]["code"] == "foreign_or_changed"

    renamed = _preview(monkeypatch, tmp_path, folder={
        "items": [_rule(name="b.wav")], "blocked": [], "preview_hash": "F"},
        baseline={"c1": _base(logical_path="a.wav")}, actual={"c1": "valid"})
    assert renamed["items"][0]["action"] == "renamed"

    collision = _preview(monkeypatch, tmp_path, folder={
        "items": [_rule(cid="c1"), _rule(cid="c2")], "blocked": [],
        "preview_hash": "F"})
    assert any(b["reasons"][0]["code"] == "name_collision"
               for b in collision["blocked"])

    retention = _preview(monkeypatch, tmp_path, folder={
        "items": [_rule(cid="new", action="new")], "blocked": [],
        "preview_hash": "F"},
        baseline={"old": _base()}, actual={})
    assert any(b["reasons"][0]["code"] == "name_collision_retained"
               for b in retention["blocked"])


def _start_env(monkeypatch, tmp_path, *, current=None, ready=False,
               target_id=None, pending=None):
    monkeypatch.setattr(em, "_validate_args", lambda *a, **k: {
        "preview_args": {"candidate_ids": [], "mode": "full"},
        "target": tmp_path, "work_root": tmp_path})
    monkeypatch.setattr(em, "_target_token", lambda *a, **k: "tok")
    monkeypatch.setattr(em, "preview", lambda *a, **k: current or {
        "preview_hash": "a" * 64, "count": 1, "unchanged_count": 0,
        "blocked": [], "items": [], "authorization_hash": "auth",
        "logical_target_id": "lid"})
    monkeypatch.setattr(em.ledger, "schema_ready", lambda *a, **k: ready)
    monkeypatch.setattr(em, "_target_row", lambda *a, **k: target_id)
    monkeypatch.setattr(em, "_legacy_target_row", lambda *a, **k: None)
    monkeypatch.setattr(em, "_existing_unfinished_intent",
                        lambda *a, **k: pending)
    monkeypatch.setattr(em, "_work_layout", lambda *a, **k: {
        "base": tmp_path, "staged": tmp_path, "backup_audio": tmp_path,
        "backup_sidecar": tmp_path, "backup_new": tmp_path,
        "retired": tmp_path})
    monkeypatch.setattr(em, "_mkdir_private", lambda *a, **k: None)
    monkeypatch.setattr(em, "_same_volume", lambda *a, **k: False)


def test_start_validation_and_pending_paths(monkeypatch, tmp_path):
    with pytest.raises(em.ExportError) as caught:
        em.start(None, {}, {})
    assert caught.value.code == "BAD_TOKEN"

    _start_env(monkeypatch, tmp_path)
    with pytest.raises(em.ExportError) as caught:
        em.start(None, {}, {"mutation_token": "t", "preview_hash": "bad"})
    assert caught.value.code == "BAD_PREVIEW_HASH"

    _start_env(monkeypatch, tmp_path, current={
        "preview_hash": "b" * 64, "count": 1, "unchanged_count": 0,
        "blocked": [], "items": [], "authorization_hash": "auth",
        "logical_target_id": "lid"})
    with pytest.raises(em.ExportError) as caught:
        em.start(None, {}, {"mutation_token": "t",
                            "preview_hash": "a" * 64})
    assert caught.value.code == "STALE_PREVIEW"

    _start_env(monkeypatch, tmp_path, ready=True, target_id="tid",
               pending={"run_id": "r1"})
    with pytest.raises(em.ExportError) as caught:
        em.start(None, {}, {"mutation_token": "t",
                            "preview_hash": "a" * 64})
    assert caught.value.code == "DELIVERY_PENDING"

    _start_env(monkeypatch, tmp_path)
    with pytest.raises(em.ExportError) as caught:
        em.start(None, {}, {"mutation_token": "t",
                            "preview_hash": "a" * 64})
    assert caught.value.code == "VOLUME_MISMATCH"
