"""Rollback-Fehlerpfade und Manifest-Wiederherstellung."""

from __future__ import annotations

import hashlib
import uuid

import pytest

from foley_engine import export_managed as em

UUID = "00000000-0000-4000-8000-000000000001"


class _P:
    def __init__(self, target):
        self._target = target
        self.id = UUID
        self.root = target

    def mutate(self, method, token, params, fn):
        return fn()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _layout(tmp_path):
    base = tmp_path / f"work-{uuid.uuid4().hex}"
    staged = base / "stage"
    retired = base / "retired"
    backup_new = base / "new-retired"
    staged.mkdir(parents=True)
    retired.mkdir()
    backup_new.mkdir()
    (base / "audio").mkdir()
    (base / "sidecar").mkdir()
    return {"base": base, "staged": staged, "retired": retired,
            "backup_new": backup_new, "backup_audio": base / "audio",
            "backup_sidecar": base / "sidecar",
            "staged_manifest": staged / "manifest.json"}


def _env(monkeypatch, tmp_path, intent, *, expected=None, layout=None):
    target = tmp_path / "target"
    target.mkdir(exist_ok=True)
    layout = layout or _layout(tmp_path)
    layout["staged_manifest"].write_bytes(b"{}")
    monkeypatch.setattr(em.mf, "parse", lambda _raw: {"run_id": "r1"})
    monkeypatch.setattr(em.mf, "expected_members",
                        lambda _doc: expected or {})
    monkeypatch.setattr(em.ledger, "transition", lambda *a: {})
    intent.setdefault("target_root_absolute", str(target))
    return _P(target), target, layout


def test_rollback_states(monkeypatch, tmp_path):
    intent = {"run_id": "r1", "state": "prepared", "entries_new": [],
              "entries_before": []}
    p, target, layout = _env(monkeypatch, tmp_path, intent)
    result = em._recover_rollback(p, {}, {"mutation_token": "t"}, intent,
                                  layout, target)
    assert result["action"] == "rollback"
    with pytest.raises(em.ExportError) as caught:
        em._recover_rollback(None, {}, {"mutation_token": "t"},
                             {"run_id": "r1", "state": "bad"}, {}, None)
    assert caught.value.code == "BAD_STATE"


def test_rollback_manifest_other_without_old(monkeypatch, tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    (target / "manifest.json").write_bytes(b"other")
    intent = {"run_id": "r1", "state": "rolling_back", "entries_new": [],
              "entries_before": [], "manifest_sha256": "new"}
    p, target, layout = _env(monkeypatch, tmp_path, intent)
    result = em._recover_rollback(p, {}, {"mutation_token": "t"}, intent,
                                  layout, target)
    assert result["action"] == "rollback"


def test_rollback_manifest_conflicts(monkeypatch, tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    (target / "manifest.json").write_bytes(b"other")
    intent = {"run_id": "r1", "state": "rolling_back", "entries_new": [],
              "entries_before": [], "manifest_sha256": "new",
              "old_manifest_sha256": "old"}
    p, target, layout = _env(monkeypatch, tmp_path, intent)
    with pytest.raises(em.ExportError) as caught:
        em._recover_rollback(p, {}, {"mutation_token": "t"}, intent, layout,
                             target)
    assert caught.value.code == "FOREIGN_BYTES"

    (target / "manifest.json").unlink()
    intent2 = {"run_id": "r1", "state": "rolling_back", "entries_new": [],
               "entries_before": [], "manifest_sha256": "new",
               "old_manifest_sha256": "old"}
    p, target, layout = _env(monkeypatch, tmp_path, intent2)
    with pytest.raises(em.ExportError) as caught:
        em._recover_rollback(p, {}, {"mutation_token": "t"}, intent2, layout,
                             target)
    assert caught.value.code == "BACKUP_MISSING"
    backup = layout["base"] / "backup.json"
    backup.write_bytes(b"wrong")
    intent3 = {"run_id": "r1", "state": "rolling_back", "entries_new": [],
               "entries_before": [], "manifest_sha256": "new",
               "old_manifest_sha256": "old"}
    layout["backup_manifest"] = backup
    p, target, layout2 = _env(monkeypatch, tmp_path, intent3, layout=layout)
    with pytest.raises(em.ExportError) as caught:
        em._recover_rollback(p, {}, {"mutation_token": "t"}, intent3, layout2,
                             target)
    assert caught.value.code == "BACKUP_DRIFT"


def _before():
    return {"audio_path": "a.wav", "audio_sha256": _sha(b"old"),
            "sidecar_sha256": _sha(b"side"), "state": "valid"}


def test_rollback_live_foreign_and_target_exists(monkeypatch, tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    (target / "a.wav").write_bytes(b"x")
    intent = {"run_id": "r1", "state": "rolling_back",
              "entries_new": [{"candidate_id": "c1", "name": "a.wav"}],
              "entries_before": []}
    p, target, layout = _env(
        monkeypatch, tmp_path, intent,
        expected={"a.wav": {"sha256": "0" * 64}})
    with pytest.raises(em.ExportError) as caught:
        em._recover_rollback(p, {}, {"mutation_token": "t"}, intent, layout,
                             target)
    assert caught.value.code == "FOREIGN_BYTES"

    before = _before()
    (target / "a.wav").write_bytes(b"side")
    intent2 = {"run_id": "r1", "state": "rolling_back",
               "entries_new": [{"candidate_id": "c1", "name": "a.wav"}],
               "entries_before": [{"candidate_id": "c1", "before": before}]}
    p, target, layout = _env(
        monkeypatch, tmp_path, intent2,
        expected={"a.wav": {"sha256": _sha(b"new")}})
    with pytest.raises(em.ExportError) as caught:
        em._recover_rollback(p, {}, {"mutation_token": "t"}, intent2, layout,
                             target)
    assert caught.value.code == "TARGET_EXISTS"


def test_rollback_restore_errors(monkeypatch, tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    before = _before()
    intent = {"run_id": "r1", "state": "rolling_back",
              "entries_new": [{"candidate_id": "c1", "name": "a.wav"}],
              "entries_before": [{"candidate_id": "c1", "before": before}]}
    p, target, layout = _env(monkeypatch, tmp_path, intent)
    with pytest.raises(em.ExportError) as caught:
        em._recover_rollback(p, {}, {"mutation_token": "t"}, intent, layout,
                             target)
    assert caught.value.code == "BACKUP_MISSING"

    layout["backup_audio"] = layout["base"] / "audio"
    (layout["backup_audio"] / "a.wav").write_bytes(b"wrong")
    intent2 = {"run_id": "r1", "state": "rolling_back",
               "entries_new": [{"candidate_id": "c1", "name": "a.wav"}],
               "entries_before": [{"candidate_id": "c1", "before": before}]}
    p, target, layout2 = _env(monkeypatch, tmp_path, intent2, layout=layout)
    with pytest.raises(em.ExportError) as caught:
        em._recover_rollback(p, {}, {"mutation_token": "t"}, intent2, layout2,
                             target)
    assert caught.value.code == "BACKUP_DRIFT"


def test_rollback_final_manifest_paths(monkeypatch, tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    (target / "manifest.json").write_bytes(b"old")
    old = _sha(b"old")
    intent = {"run_id": "r1", "state": "rolling_back", "entries_new": [],
              "entries_before": [], "manifest_sha256": "new",
              "old_manifest_sha256": old}
    real_sha = em._sha256_file
    calls = []

    def fake_sha(path):
        if path == target / "manifest.json":
            calls.append(path)
            return old if len(calls) == 1 else "other"
        return real_sha(path)

    p, target, layout = _env(monkeypatch, tmp_path, intent)
    monkeypatch.setattr(em, "_sha256_file", fake_sha)
    with pytest.raises(em.ExportError) as caught:
        em._recover_rollback(p, {}, {"mutation_token": "t"}, intent, layout,
                             target)
    assert caught.value.code == "FOREIGN_BYTES"

    def delete_sha(path):
        if path == target / "manifest.json":
            path.unlink()
            return old
        return real_sha(path)

    intent2 = {"run_id": "r1", "state": "rolling_back", "entries_new": [],
               "entries_before": [], "manifest_sha256": "new",
               "old_manifest_sha256": old}
    (target / "manifest.json").write_bytes(b"old")
    p, target, layout = _env(monkeypatch, tmp_path, intent2)
    monkeypatch.setattr(em, "_sha256_file", delete_sha)
    with pytest.raises(em.ExportError) as caught:
        em._recover_rollback(p, {}, {"mutation_token": "t"}, intent2, layout,
                             target)
    assert caught.value.code == "BACKUP_MISSING"

    intent3 = {"run_id": "r1", "state": "rolling_back", "entries_new": [],
               "entries_before": [], "manifest_sha256": "new",
               "old_manifest_sha256": old}
    (target / "manifest.json").write_bytes(b"old")
    backup = layout["base"] / "backup.json"
    backup.write_bytes(b"wrong")
    layout["backup_manifest"] = backup
    p, target, layout2 = _env(monkeypatch, tmp_path, intent3, layout=layout)
    with pytest.raises(em.ExportError) as caught:
        em._recover_rollback(p, {}, {"mutation_token": "t"}, intent3, layout2,
                             target)
    assert caught.value.code == "BACKUP_DRIFT"

    intent4 = {"run_id": "r1", "state": "rolling_back", "entries_new": [],
               "entries_before": [], "manifest_sha256": "new",
               "old_manifest_sha256": old}
    (target / "manifest.json").write_bytes(b"old")
    backup.write_bytes(b"old")
    target4 = tmp_path / "target-final"
    target4.mkdir()
    layout3 = _layout(tmp_path)
    layout3["backup_manifest"] = layout3["base"] / "backup-valid.json"
    layout3["backup_manifest"].write_bytes(b"old")

    def final_sha(path):
        if path == target4 / "manifest.json":
            path.unlink()
            return old
        return real_sha(path)

    monkeypatch.setattr(em, "_sha256_file", final_sha)
    monkeypatch.setattr(em, "_copy", lambda *a, **k: "wrong")
    p, target4, layout3 = _env(monkeypatch, tmp_path, intent4,
                              layout=layout3)
    with pytest.raises(em.ExportError) as caught:
        em._recover_rollback(p, {}, {"mutation_token": "t"}, intent4, layout3,
                             target4)
    assert caught.value.code == "BACKUP_DRIFT"
