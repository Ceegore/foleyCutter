"""Recovery-Helfer, Resume-Publish und Recovery-/Handle-Randpfade."""

from __future__ import annotations

import hashlib

import pytest

from foley_engine import export_managed as em


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _item(cid, name, action="new", stable="d" * 64):
    return {"candidate_id": cid, "name": name, "action": action,
            "stable_fingerprint": stable}


def _base(logical, stable="d" * 64, audio_sha=None, sidecar_sha=None):
    return {"logical_path": logical, "path_key": logical,
            "audio_sha256": audio_sha or _sha(b"old"),
            "sidecar_sha256": sidecar_sha or _sha(b"old-side"),
            "stable_fingerprint": stable}


def test_folder_preview_from_intent_actions(monkeypatch, tmp_path):
    items = [
        _item("none", "none.wav"),
        _item("conf", "conf.wav"),
        _item("ren", "new.wav"),
        _item("miss", "miss.wav"),
        _item("same", "same.wav"),
        _item("other", "other.wav", stable="e" * 64),
    ]
    current = {"items": items, "blocked": [], "preview_hash": "old"}
    baseline = {
        "conf": _base("conf.wav"), "ren": _base("old.wav"),
        "miss": _base("miss.wav"), "same": _base("same.wav"),
        "other": _base("other.wav"),
    }
    actual = {"conf": "conflict", "ren": "valid", "same": "valid",
              "other": "valid"}
    intent = {"entries_before": [{"candidate_id": x} for x in baseline],
              "entries_new": [], "work_root_absolute": str(tmp_path / "work"),
              "mode": "full", "target_root_absolute": str(tmp_path / "target")}
    monkeypatch.setattr(em, "preview", lambda *a: current)
    monkeypatch.setattr(em, "_target_token", lambda *a: "tok")
    monkeypatch.setattr(em, "_target_row", lambda *a: "tid")
    monkeypatch.setattr(em.ledger, "baseline_map", lambda *a: baseline)
    monkeypatch.setattr(em, "_actual_pair_state", lambda *a: actual)
    monkeypatch.setattr(em, "_preview_hash", lambda *a: "H")
    out = em._folder_preview_from_intent(None, {}, intent)
    actions = {i["candidate_id"]: i["action"] for i in out["items"]}
    assert actions == {"none": "new", "conf": "conflict",
                       "ren": "renamed", "miss": "changed",
                       "same": "unchanged", "other": "changed"}
    assert out["preview_hash"] == "H"

    fallback = {"items": [], "blocked": [], "preview_hash": "old"}
    monkeypatch.setattr(em, "preview", lambda *a: fallback)
    intent2 = {"entries_before": [], "entries_new": [{"candidate_id": "n1"}],
               "target_root_absolute": str(tmp_path / "target")}
    out2 = em._folder_preview_from_intent(None, {}, intent2)
    assert out2["preview_hash"] == "H"


def test_staged_intact_paths(monkeypatch, tmp_path):
    layout = {"staged": tmp_path / "stage",
              "staged_manifest": tmp_path / "manifest.json"}
    layout["staged"].mkdir()
    assert em._staged_intact(layout) is False

    layout["staged_manifest"].write_bytes(b"x")
    monkeypatch.setattr(em.mf, "parse",
                        lambda _raw: (_ for _ in ()).throw(
                            em.mf.ManifestError("bad")))
    assert em._staged_intact(layout) is False

    monkeypatch.setattr(em.mf, "parse", lambda _raw: {})
    monkeypatch.setattr(em.mf, "validate", lambda _doc: None)
    monkeypatch.setattr(em.mf, "expected_members",
                        lambda _doc: {"a.wav": {"size_bytes": 1,
                                                "sha256": _sha(b"x")}})
    assert em._staged_intact(layout) is False
    (layout["staged"] / "a.wav").write_bytes(b"xx")
    assert em._staged_intact(layout) is False
    (layout["staged"] / "a.wav").write_bytes(b"x")
    assert em._staged_intact(layout) is True


def test_backup_missing_check_errors(tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    base = tmp_path / "work"
    (base / "audio").mkdir(parents=True)
    (base / "sidecar").mkdir()
    (target / "a.wav").write_bytes(b"old")
    before = {"audio_path": "a.wav", "audio_sha256": _sha(b"old"),
              "sidecar_sha256": _sha(b"sidecar"), "state": "valid"}
    intent = {"entries_new": [{"candidate_id": "c1"}],
              "entries_before": [{"candidate_id": "c1", "before": before}],
              "target_root_absolute": str(target)}
    layout = {"backup_audio": base / "audio", "backup_sidecar": base / "sidecar"}
    with pytest.raises(em.ExportError) as caught:
        em._backup_missing_check(layout, intent)
    assert caught.value.code == "BACKUP_MISSING"
    (base / "audio" / "a.wav").write_bytes(b"wrong")
    with pytest.raises(em.ExportError) as caught:
        em._backup_missing_check(layout, intent)
    assert caught.value.code == "BACKUP_DRIFT"


def _resume_layout(tmp_path):
    base = tmp_path / "work"
    staged = base / "stage"
    retired = base / "retired"
    staged.mkdir(parents=True)
    retired.mkdir()
    return {"base": base, "staged": staged, "retired": retired,
            "staged_manifest": staged / "manifest.json"}


def test_publish_resume_retire_and_foreign(tmp_path, monkeypatch):
    layout = _resume_layout(tmp_path)
    layout["staged_manifest"].write_bytes(b"{}")
    target = tmp_path / "target"
    target.mkdir()
    (target / "a.wav").write_bytes(b"old")
    (layout["retired"] / "old-a.wav").write_bytes(b"previous")
    before = {"audio_path": "a.wav", "audio_sha256": _sha(b"old"),
              "sidecar_sha256": _sha(b"old-side")}
    entries = [{"candidate_id": "c1", "name": "a.wav", "action": "unchanged"}]
    by_id = {"c1": {"candidate_id": "c1", "before": before}}
    monkeypatch.setattr(em.mf, "expected_members", lambda _doc: {})
    em._publish_resume({}, entries, by_id, target, layout)
    assert not (target / "a.wav").exists()

    target2 = tmp_path / "target2"
    target2.mkdir()
    (target2 / "a.wav").write_bytes(b"unknown")
    monkeypatch.setattr(em.mf, "expected_members",
                        lambda _doc: {"a.wav": {"sha256": _sha(b"new")}})
    with pytest.raises(em.ExportError) as caught:
        em._publish_resume({}, entries, by_id, target2, layout)
    assert caught.value.code == "FOREIGN_BYTES"


def test_publish_resume_new_errors(tmp_path, monkeypatch):
    layout = _resume_layout(tmp_path)
    layout["staged_manifest"].write_bytes(b"{}")
    target = tmp_path / "target"
    target.mkdir()
    entry = {"candidate_id": "c1", "name": "a.wav", "action": "new"}
    by_id = {"c1": {"candidate_id": "c1", "before": None}}
    monkeypatch.setattr(em.mf, "expected_members",
                        lambda _doc: {"a.wav": {"sha256": "0" * 64}})
    (target / "a.wav").write_bytes(b"x")
    with pytest.raises(em.ExportError) as caught:
        em._publish_resume({}, [entry], by_id, target, layout)
    assert caught.value.code == "FOREIGN_BYTES"
    (target / "a.wav").unlink()
    with pytest.raises(em.ExportError) as caught:
        em._publish_resume({}, [entry], by_id, target, layout)
    assert caught.value.code == "STAGE_CORRUPT"
    (layout["staged"] / "a.wav").write_bytes(b"x")
    with pytest.raises(em.ExportError) as caught:
        em._publish_resume({}, [entry], by_id, target, layout)
    assert caught.value.code == "PUBLISH_DRIFT"
    monkeypatch.setattr(em.mf, "expected_members", lambda _doc: {})
    (layout["staged_manifest"]).write_bytes(b"{}")
    monkeypatch.setattr(em.mf, "dumps", lambda _doc: b"different")
    with pytest.raises(em.ExportError) as caught:
        em._publish_resume({}, [], {}, target, layout)
    assert caught.value.code == "MANIFEST_DRIFT"


def test_publish_resume_manifest_read_error(tmp_path, monkeypatch):
    layout = _resume_layout(tmp_path)
    layout["staged_manifest"].write_bytes(b"{}")
    target = tmp_path / "target"
    target.mkdir()
    live = target / "manifest.json"
    live.write_bytes(b"old-manifest")
    monkeypatch.setattr(em.mf, "expected_members", lambda _doc: {})
    real_sha = em._sha256_file

    def fake(path):
        if path == live:
            raise OSError("unreadable")
        return real_sha(path)

    monkeypatch.setattr(em, "_sha256_file", fake)
    em._publish_resume({}, [], {}, target, layout)
    assert live.exists()


def _recover_env(monkeypatch, tmp_path, *, intent, ready=True,
                 target_id="tid", layout=None):
    target = tmp_path / "target"
    work = tmp_path / "work"
    target.mkdir(exist_ok=True)
    work.mkdir(exist_ok=True)
    monkeypatch.setattr(em, "_validate_args", lambda *a, **k: {
        "target": target, "work_root": work, "preview_args": {}})
    monkeypatch.setattr(em, "_target_token", lambda *a: "tok")
    monkeypatch.setattr(em.ledger, "schema_ready", lambda *a: ready)
    monkeypatch.setattr(em, "_target_row", lambda *a: target_id)
    monkeypatch.setattr(em, "_legacy_target_row", lambda *a: None)
    monkeypatch.setattr(em, "_existing_unfinished_intent",
                        lambda *a: intent)
    monkeypatch.setattr(em, "_work_layout",
                        lambda *a: layout or {
                            "staged_manifest": tmp_path / "missing.json"})


def test_recover_validation_paths(monkeypatch, tmp_path):
    with pytest.raises(em.ExportError) as caught:
        em.recover(None, {}, {"action": "bad"})
    assert caught.value.code == "BAD_ACTION"
    with pytest.raises(em.ExportError) as caught:
        em.recover(None, {}, {"action": "finish"})
    assert caught.value.code == "BAD_TOKEN"
    _recover_env(monkeypatch, tmp_path, intent=None, ready=False)
    with pytest.raises(em.ExportError) as caught:
        em.recover(None, {}, {"action": "finish", "mutation_token": "t"})
    assert caught.value.code == "NO_LEDGER"
    _recover_env(monkeypatch, tmp_path, intent=None, target_id=None)
    with pytest.raises(em.ExportError) as caught:
        em.recover(None, {}, {"action": "finish", "mutation_token": "t"})
    assert caught.value.code == "NO_TARGET"
    _recover_env(monkeypatch, tmp_path, intent=None)
    with pytest.raises(em.ExportError) as caught:
        em.recover(None, {}, {"action": "finish", "mutation_token": "t"})
    assert caught.value.code == "NO_PENDING"
    _recover_env(monkeypatch, tmp_path, intent={
        "run_id": "r1", "work_root_absolute": str(tmp_path / "other")})
    with pytest.raises(em.ExportError) as caught:
        em.recover(None, {}, {"action": "finish", "mutation_token": "t"})
    # Es zaehlt das Arbeitsverzeichnis des unterbrochenen Laufs.
    assert caught.value.code == "WORK_ROOT_MISSING"


def test_recover_stage_errors(monkeypatch, tmp_path):
    work = tmp_path / "work"
    intent = {"run_id": "r1", "work_root_absolute": str(work),
              "manifest_sha256": "x"}
    _recover_env(monkeypatch, tmp_path, intent=intent)
    with pytest.raises(em.ExportError) as caught:
        em.recover(None, {}, {"action": "finish", "mutation_token": "t"})
    assert caught.value.code == "STAGE_MISSING"

    staged_manifest = tmp_path / "staged.json"
    staged_manifest.write_bytes(b"{}")
    layout = {"staged_manifest": staged_manifest}
    _recover_env(monkeypatch, tmp_path, intent=intent, layout=layout)
    monkeypatch.setattr(em.mf, "parse", lambda _raw: {"run_id": "other"})
    monkeypatch.setattr(em.mf, "validate", lambda _doc: None)
    with pytest.raises(em.ExportError) as caught:
        em.recover(None, {}, {"action": "finish", "mutation_token": "t"})
    assert caught.value.code == "STAGE_RUN_MISMATCH"

    monkeypatch.setattr(em.mf, "parse", lambda _raw: {"run_id": "r1"})
    with pytest.raises(em.ExportError) as caught:
        em.recover(None, {}, {"action": "finish", "mutation_token": "t"})
    assert caught.value.code == "STAGE_CORRUPT"


def test_handle_dispatch_errors():
    with pytest.raises(em.ExportError) as caught:
        em.handle(None, {}, 1, {})
    assert caught.value.code == "BAD_METHOD"
    with pytest.raises(em.ExportError) as caught:
        em.handle(None, {}, "export.status", [])
    assert caught.value.code == "BAD_PARAMS"
    with pytest.raises(em.ExportError) as caught:
        em.handle(None, {}, "unknown", {})
    assert caught.value.code == "UNKNOWN_METHOD"
