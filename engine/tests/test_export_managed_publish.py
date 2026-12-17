"""Fehlerpfadtests fuer `_publish` (foreign/retired/drift/manifest)."""

from __future__ import annotations

import hashlib

import pytest

from foley_engine import export_managed as em


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _layout(tmp_path):
    base = tmp_path / "work"
    staged = base / "stage"
    retired = base / "retired"
    staged.mkdir(parents=True)
    retired.mkdir()
    return {"base": base, "staged": staged, "retired": retired,
            "staged_manifest": staged / "manifest.json"}


def _before(audio_sha="0" * 64):
    return {"audio_path": "a.wav", "audio_sha256": audio_sha,
            "sidecar_sha256": "1" * 64, "state": "valid"}


def test_publish_unchanged_and_missing_live(tmp_path, monkeypatch):
    layout = _layout(tmp_path)
    target = tmp_path / "target"
    target.mkdir()
    layout["staged_manifest"].write_bytes(b"{}")
    monkeypatch.setattr(em.mf, "expected_members", lambda _doc: {})
    em._publish({}, [{"candidate_id": "c1", "action": "unchanged",
                      "name": "a.wav"}],
                [{"candidate_id": "c1", "before": None}], target, layout)
    assert (target / "manifest.json").exists()

    target2 = tmp_path / "target2"
    target2.mkdir()
    em._publish({}, [], [{"candidate_id": "c1", "action": "new",
                          "before": _before()}], target2, layout)
    assert (target2 / "manifest.json").exists()


def test_publish_old_live_missing_then_publish(tmp_path, monkeypatch):
    layout = _layout(tmp_path)
    target = tmp_path / "target"
    target.mkdir()
    layout["staged_manifest"].write_bytes(b"{}")
    (layout["staged"] / "a.wav").write_bytes(b"x")
    (layout["staged"] / "a.wav.provenance.json").write_bytes(b"s")
    monkeypatch.setattr(em.mf, "expected_members", lambda _doc: {
        "a.wav": {"sha256": _sha(b"x")},
        "a.wav.provenance.json": {"sha256": _sha(b"s")}})
    entry = {"candidate_id": "c1", "action": "new", "name": "a.wav"}
    items = [{"candidate_id": "c1", "action": "new", "before": _before()}]
    em._publish({}, [entry], items, target, layout)
    assert (target / "a.wav").read_bytes() == b"x"


def test_publish_foreign_before_none(tmp_path, monkeypatch):
    layout = _layout(tmp_path)
    target = tmp_path / "target"
    target.mkdir()
    (target / "a.wav").write_bytes(b"x")
    layout["staged_manifest"].write_bytes(b"{}")
    monkeypatch.setattr(em.mf, "expected_members", lambda _doc: {})
    with pytest.raises(em.ExportError) as caught:
        em._publish({}, [{"candidate_id": "c1", "action": "new",
                          "name": "a.wav"}],
                    [{"candidate_id": "c1", "before": None}], target, layout)
    assert caught.value.code == "FOREIGN_BYTES"


def test_publish_foreign_old_hash_and_retired_collision(tmp_path, monkeypatch):
    layout = _layout(tmp_path)
    target = tmp_path / "target"
    target.mkdir()
    (target / "a.wav").write_bytes(b"x")
    layout["staged_manifest"].write_bytes(b"{}")
    monkeypatch.setattr(em.mf, "expected_members", lambda _doc: {})
    with pytest.raises(em.ExportError) as caught:
        em._publish({}, [{"candidate_id": "c1", "action": "new",
                          "name": "a.wav"}],
                    [{"candidate_id": "c1", "before": _before()}],
                    target, layout)
    assert caught.value.code == "FOREIGN_BYTES"

    target2 = tmp_path / "target2"
    target2.mkdir()
    (target2 / "a.wav").write_bytes(b"x")
    (layout["retired"] / "old-a.wav").write_bytes(b"old")
    em._publish({}, [], [{"candidate_id": "c1", "action": "new",
                          "before": _before()}], target2, layout)
    assert not (target2 / "a.wav").exists()


def test_publish_drift_and_manifest_errors(tmp_path, monkeypatch):
    real_dumps = em.mf.dumps
    layout = _layout(tmp_path)
    target = tmp_path / "target"
    target.mkdir()
    layout["staged_manifest"].write_bytes(b"{}")
    (layout["staged"] / "a.wav").write_bytes(b"x")
    monkeypatch.setattr(em.mf, "expected_members",
                        lambda _doc: {"a.wav": {"sha256": "0" * 64}})
    with pytest.raises(em.ExportError) as caught:
        em._publish({}, [{"candidate_id": "c1", "action": "new",
                          "name": "a.wav"}],
                    [{"candidate_id": "c1", "before": None}], target, layout)
    assert caught.value.code == "PUBLISH_DRIFT"

    target2 = tmp_path / "target2"
    target2.mkdir()
    monkeypatch.setattr(em.mf, "expected_members", lambda _doc: {})
    monkeypatch.setattr(em.mf, "dumps", lambda _doc: b"different")
    with pytest.raises(em.ExportError) as caught:
        em._publish({}, [], [], target2, layout)
    assert caught.value.code == "MANIFEST_DRIFT"

    target3 = tmp_path / "target3"
    target3.mkdir()
    monkeypatch.setattr(em.mf, "dumps", real_dumps)
    monkeypatch.setattr(em, "_publish_no_replace",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("x")))
    with pytest.raises(em.ExportError) as caught:
        em._publish({}, [], [], target3, layout)
    assert caught.value.code == "PUBLISH_MANIFEST_FAILED"
