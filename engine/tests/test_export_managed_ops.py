"""Randpfadtests fuer Materialize, Stage, Backup, No-Replace und Zielverifikation."""

from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from foley_engine import export_managed as em
from foley_engine import manifest as mf
from foley_engine import rendering

U1 = "00000000-0000-4000-8000-000000000001"
U2 = "00000000-0000-4000-8000-000000000002"
U3 = "00000000-0000-4000-8000-000000000003"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _item(name="a.wav", *, audio_sha=None, sidecar_sha=None, action="new",
          candidate_id="c1", artifact_id="art1"):
    return {
        "candidate_id": candidate_id, "revision_id": "rev1",
        "artifact_id": artifact_id, "name": name, "action": action,
        "audio_sha256": audio_sha or _sha(b"audio"),
        "sidecar_sha256": sidecar_sha or _sha(b"sidecar"),
        "format_hash": "f" * 64, "sample_rate": 48000, "channels": 1,
        "frames": 1, "stable_fingerprint": "g" * 64,
    }


def _sources(tmp_path, audio_name="a.wav", sidecar_name="a.wav.provenance.json",
             audio=b"audio", sidecar=b"sidecar"):
    src = tmp_path / "src"
    src.mkdir()
    (src / audio_name).write_bytes(audio)
    (src / sidecar_name).write_bytes(sidecar)
    return src


def _stage(tmp_path):
    staged = tmp_path / "staged"
    staged.mkdir()
    return staged


def _mock_verify(monkeypatch, src, audio_name="a.wav",
                 sidecar_name="a.wav.provenance.json"):
    monkeypatch.setattr(rendering, "verify_artifact",
                        lambda *a, **k: {"audio": str(src / audio_name),
                                         "sidecar": str(src / sidecar_name)})


def test_materialize_error_paths(tmp_path, monkeypatch):
    src = _sources(tmp_path)
    staged = _stage(tmp_path)
    layout = {"staged": staged}
    _mock_verify(monkeypatch, src)
    with pytest.raises(em.ExportError) as caught:
        em._materialize(None, {}, [_item(), _item(candidate_id="c2")], layout)
    assert caught.value.code == "NAME_COLLISION"
    for path in staged.iterdir():
        path.unlink()

    monkeypatch.setattr(rendering, "verify_artifact",
                        lambda *a, **k: (_ for _ in ()).throw(ValueError("bad")))
    with pytest.raises(em.ExportError) as caught:
        em._materialize(None, {}, [_item()], layout)
    assert caught.value.code == "VERIFY_FAILED"

    _mock_verify(monkeypatch, src)
    (staged / "a.wav").write_bytes(b"existing")
    with pytest.raises(em.ExportError) as caught:
        em._materialize(None, {}, [_item()], layout)
    assert caught.value.code == "STAGING_CONFLICT"
    (staged / "a.wav").unlink()

    with pytest.raises(em.ExportError) as caught:
        em._materialize(None, {}, [_item(audio_sha="0" * 64)], layout)
    assert caught.value.code == "AUDIO_DRIFT"
    for path in staged.iterdir():
        path.unlink()
    with pytest.raises(em.ExportError) as caught:
        em._materialize(None, {}, [_item(sidecar_sha="0" * 64)], layout)
    assert caught.value.code == "SIDECAR_DRIFT"
    for path in staged.iterdir():
        path.unlink()

    wrong_audio = tmp_path / "wrong_audio"
    wrong_audio.mkdir()
    (wrong_audio / "wrong.wav").write_bytes(b"audio")
    (wrong_audio / "a.wav.provenance.json").write_bytes(b"sidecar")
    _mock_verify(monkeypatch, wrong_audio, audio_name="wrong.wav")
    with pytest.raises(em.ExportError) as caught:
        em._materialize(None, {}, [_item()], layout)
    assert caught.value.code == "NAME_BINDING"
    for path in staged.iterdir():
        path.unlink()

    wrong_side = tmp_path / "wrong_side"
    wrong_side.mkdir()
    (wrong_side / "a.wav").write_bytes(b"audio")
    (wrong_side / "wrong.provenance.json").write_bytes(b"sidecar")
    _mock_verify(monkeypatch, wrong_side, sidecar_name="wrong.provenance.json")
    with pytest.raises(em.ExportError) as caught:
        em._materialize(None, {}, [_item()], layout)
    assert caught.value.code == "NAME_BINDING"


def test_verify_stage_errors(tmp_path, monkeypatch):
    staged = _stage(tmp_path)
    (staged / "a.wav").write_bytes(b"xx")
    monkeypatch.setattr(em.mf, "expected_members",
                        lambda _doc: {"a.wav": {"size_bytes": 1,
                                                "sha256": _sha(b"x")}})
    with pytest.raises(em.ExportError) as caught:
        em._verify_stage({}, staged)
    assert caught.value.code == "STAGE_SIZE"

    (staged / "a.wav").write_bytes(b"x")
    monkeypatch.setattr(em.mf, "expected_members",
                        lambda _doc: {"a.wav": {"size_bytes": 1,
                                                "sha256": _sha(b"y")}})
    with pytest.raises(em.ExportError) as caught:
        em._verify_stage({}, staged)
    assert caught.value.code == "STAGE_HASH"

    (staged / "extra.bin").write_bytes(b"x")
    monkeypatch.setattr(em.mf, "expected_members", lambda _doc: {})
    with pytest.raises(em.ExportError) as caught:
        em._verify_stage({}, staged)
    assert caught.value.code == "STAGE_UNEXPECTED"


def test_backup_old_errors(tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    base = tmp_path / "work"
    base.mkdir()
    layout = {"backup_manifest": base / "old-manifest.json",
              "backup_audio": base / "audio",
              "backup_sidecar": base / "sidecar"}
    layout["backup_audio"].mkdir()
    layout["backup_sidecar"].mkdir()

    (target / "manifest.json").write_bytes(b"old")
    layout["backup_manifest"].write_bytes(b"old")
    with pytest.raises(em.ExportError) as caught:
        em._backup_old([], [], target, layout)
    assert caught.value.code == "BACKUP_COLLISION"
    layout["backup_manifest"].unlink()
    (target / "manifest.json").unlink()

    assert em._backup_old(
        [{"candidate_id": "c1", "action": "unchanged"}],
        [{"candidate_id": "c1", "before": None}], target, layout) is None

    audio = target / "a.wav"
    audio.write_bytes(b"audio")
    (layout["backup_audio"] / "a.wav").write_bytes(b"old")
    before = {"audio_path": "a.wav", "audio_sha256": _sha(b"audio"),
              "sidecar_sha256": _sha(b"sidecar"), "state": "valid"}
    with pytest.raises(em.ExportError) as caught:
        em._backup_old([{"candidate_id": "c1", "action": "new"}],
                       [{"candidate_id": "c1", "before": before}],
                       target, layout)
    assert caught.value.code == "BACKUP_COLLISION"
    (layout["backup_audio"] / "a.wav").unlink()

    missing_before = {"audio_path": "missing.wav",
                      "audio_sha256": _sha(b"audio"),
                      "sidecar_sha256": _sha(b"sidecar"), "state": "missing"}
    assert em._backup_old(
        [{"candidate_id": "c1", "action": "new"}],
        [{"candidate_id": "c1", "before": missing_before}],
        target, layout) is None
    with pytest.raises(em.ExportError) as caught:
        em._backup_old(
            [{"candidate_id": "c1", "action": "new"}],
            [{"candidate_id": "c1",
              "before": {**missing_before, "state": "valid"}}],
            target, layout)
    assert caught.value.code == "FILE_MISSING"
    drift_before = {**before, "audio_sha256": "0" * 64}
    with pytest.raises(em.ExportError) as caught:
        em._backup_old([{"candidate_id": "c1", "action": "new"}],
                       [{"candidate_id": "c1", "before": drift_before}],
                       target, layout)
    assert caught.value.code == "BACKUP_DRIFT"


def test_move_and_publish_no_replace(tmp_path, monkeypatch):
    src = tmp_path / "src"
    src.write_bytes(b"x")
    target = tmp_path / "target"
    target.write_bytes(b"y")
    with pytest.raises(em.ExportError) as caught:
        em._move_no_replace(src, target)
    assert caught.value.code == "TARGET_EXISTS"
    with pytest.raises(em.ExportError) as caught:
        em._publish_no_replace(src, target)
    assert caught.value.code == "TARGET_EXISTS"

    fake_os = SimpleNamespace(
        name="posix",
        link=lambda s, d, follow_symlinks=False: d.write_bytes(
            Path(s).read_bytes()))
    monkeypatch.setattr(em, "os", fake_os)
    dst = tmp_path / "moved"
    em._move_no_replace(src, dst)
    assert dst.read_bytes() == b"x" and not src.exists()
    src2 = tmp_path / "src2"
    src2.write_bytes(b"z")
    dst2 = tmp_path / "published"
    em._publish_no_replace(src2, dst2)
    assert dst2.read_bytes() == b"z" and not src2.exists()


def _manifest_doc(run_id=U1):
    entry = {
        "candidate_id": U2, "revision_id": U2, "artifact_id": U3,
        "format_hash": "f" * 64, "sample_rate": 48000, "channels": 1,
        "frames": 1, "name": "a.wav", "path": "a.wav",
        "audio_sha256": _sha(b"a"), "sidecar_sha256": _sha(b"s"),
        "size_bytes": 1, "sidecar_size_bytes": 1,
        "stable_fingerprint": "d" * 64, "action": "new",
    }
    return mf.build({"run_id": run_id, "project_id": U2, "target_id": U3,
                     "logical_target_id": "target", "delivery_kind": "folder",
                     "mode": "full", "created_at": "2026-01-01T00:00:00Z"},
                    [entry])


def test_verify_target_errors(tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    doc = _manifest_doc()
    missing = em._verify_target(doc, target, lenient=False)
    assert missing["status"] == "invalid"
    assert missing["issues"][0]["code"] == "manifest_missing"
    assert em._verify_target(doc, target, lenient=True)["status"] == "ok"

    manifest_path = target / "manifest.json"
    manifest_path.write_bytes(b"{")
    invalid = em._verify_target(doc, target, lenient=False)
    assert invalid["issues"][0]["code"] == "manifest_invalid"

    other = _manifest_doc(run_id=U3)
    manifest_path.write_bytes(mf.dumps(other))
    mismatch = em._verify_target(doc, target, lenient=False)
    assert mismatch["issues"][0]["code"] == "manifest_run_mismatch"

    manifest_path.write_bytes(b" " + mf.dumps(doc))
    drift = em._verify_target(doc, target, lenient=False)
    assert drift["issues"][0]["code"] == "manifest_drift"

    manifest_path.write_bytes(mf.dumps(doc))
    missing_member = em._verify_target(doc, target, lenient=False)
    assert missing_member["issues"][0]["code"] == "missing_member"

    (target / "a.wav").write_bytes(b"aa")
    (target / "a.wav.provenance.json").write_bytes(b"s")
    size = em._verify_target(doc, target, lenient=False)
    assert any(i["code"] == "size_mismatch" for i in size["issues"])

    (target / "a.wav").write_bytes(b"a")
    (target / "a.wav.provenance.json").write_bytes(b"s")
    ok = em._verify_target(doc, target, lenient=False)
    assert ok["status"] == "ok"

    doc2 = _manifest_doc()
    doc2["entries"][0]["audio_sha256"] = "0" * 64
    # Rewriting the document is unnecessary for a live manifest mismatch:
    # corrupt the live audio while keeping the valid manifest.
    (target / "a.wav").write_bytes(b"b")
    hash_bad = em._verify_target(doc, target, lenient=False)
    assert any(i["code"] == "hash_mismatch" for i in hash_bad["issues"])
