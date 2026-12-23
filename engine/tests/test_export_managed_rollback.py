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
    result = em._recover_rollback(p, {}, {"mutation_token": "t"}, intent,
                                  layout, target)
    assert result["foreign"] == ["manifest.json"]
    assert (target / "manifest.json").read_bytes() == b"other"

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
    result = em._recover_rollback(p, {}, {"mutation_token": "t"}, intent,
                                  layout, target)
    assert result["foreign"] == ["a.wav"]
    assert (target / "a.wav").read_bytes() == b"x"

    before = _before()
    (target / "a.wav").write_bytes(b"side")
    intent2 = {"run_id": "r1", "state": "rolling_back",
               "entries_new": [{"candidate_id": "c1", "name": "a.wav"}],
               "entries_before": [{"candidate_id": "c1", "before": before}]}
    p, target, layout = _env(
        monkeypatch, tmp_path, intent2,
        expected={"a.wav": {"sha256": _sha(b"new")}})
    (layout["backup_sidecar"] / "a.wav.provenance.json").write_bytes(b"side")
    result = em._recover_rollback(p, {}, {"mutation_token": "t"}, intent2,
                                  layout, target)
    assert result["foreign"] == ["a.wav"]
    assert (target / "a.wav").read_bytes() == b"side"
    assert (target / "a.wav.provenance.json").read_bytes() == b"side"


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


def test_rollback_restores_old_manifest(monkeypatch, tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    old = _sha(b"old")

    def intent():
        (target / "manifest.json").write_bytes(b"new")
        return {"run_id": "r1", "state": "rolling_back", "entries_new": [],
                "entries_before": [], "manifest_sha256": _sha(b"new"),
                "old_manifest_sha256": old}

    def roll(row, layout):
        p, _target, layout = _env(monkeypatch, tmp_path, row, layout=layout)
        return em._recover_rollback(p, {}, {"mutation_token": "t"}, row,
                                    layout, target)

    layout = _layout(tmp_path)
    layout["backup_manifest"] = layout["base"] / "backup.json"
    layout["backup_manifest"].write_bytes(b"wrong")
    with pytest.raises(em.ExportError) as caught:
        roll(intent(), layout)
    assert caught.value.code == "BACKUP_DRIFT"
    # Erst pruefen, dann bewegen: das Ziel ist unveraendert.
    assert (target / "manifest.json").read_bytes() == b"new"

    layout["backup_manifest"].write_bytes(b"old")
    real_copy = em._copy
    monkeypatch.setattr(em, "_copy", lambda *a, **k: "wrong")
    with pytest.raises(em.ExportError) as caught:
        roll(intent(), layout)
    assert caught.value.code == "BACKUP_DRIFT"
    monkeypatch.setattr(em, "_copy", real_copy)
    result = roll(intent(), layout)
    assert result["foreign"] == [] and result["not_restored"] == []
    assert (target / "manifest.json").read_bytes() == b"old"


def test_rollback_without_work_data_frees_the_target(monkeypatch, tmp_path):
    intent = {"run_id": "r1", "state": "publishing",
              "manifest_sha256": "new", "old_manifest_sha256": "old",
              "entries_new": [{"candidate_id": "c1", "name": "a.wav",
                               "action": "changed",
                               "audio_sha256": _sha(b"new"),
                               "sidecar_sha256": _sha(b"new-side")}],
              "entries_before": [{"candidate_id": "c1", "before": _before()}]}
    p, target, layout = _env(monkeypatch, tmp_path, intent)
    em.shutil.rmtree(layout["base"])
    (target / "a.wav").write_bytes(b"new")
    result = em._recover_rollback(p, {}, {"mutation_token": "t"}, intent,
                                  layout, target)
    assert result["status"] == "ok"
    assert result["not_restored"] == ["a.wav", "a.wav.provenance.json",
                                      "manifest.json"]
    assert list(target.iterdir()) == []
