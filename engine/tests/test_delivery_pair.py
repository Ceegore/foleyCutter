"""Pair-Resolution, Sidecar, Delta-Klassifikation und Baseline-State."""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

import pytest

from foley_engine import delivery


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _output(container="wav", bits=24, channels=2):
    return {"container": container,
            "codec": f"pcm_s{bits}le" if container == "wav" else "flac",
            "bits": bits, "sample_rate": 48000, "channels": channels,
            "frames": 10}


def _pair(monkeypatch, tmp_path, *, audio_name="a_v001.wav",
          sidecar_name=None, audio=b"audio", sidecar=b"side",
          audio_hash=None, sidecar_hash=None, output=None,
          audio_dir=None, sidecar_dir=None):
    audio_dir = audio_dir or tmp_path
    sidecar_dir = sidecar_dir or tmp_path
    audio_path = audio_dir / audio_name
    sidecar_path = sidecar_dir / (sidecar_name or audio_name + ".provenance.json")
    audio_path.write_bytes(audio)
    sidecar_path.write_bytes(sidecar)
    artifact = {"id": "art1", "audio_hash": audio_hash or _sha(audio),
                "sidecar_hash": sidecar_hash or _sha(sidecar)}
    monkeypatch.setattr(delivery, "_verify_artifact_pair",
                        lambda *a, **k: {"audio": str(audio_path),
                                         "sidecar": str(sidecar_path)})
    monkeypatch.setattr(delivery, "_read_sidecar",
                        lambda *a, **k: {"output": output or _output()})
    # Der Exportname kommt aus der Reservierung, nicht aus dem Artefaktordner.
    monkeypatch.setattr(delivery, "_export_name", lambda *a: audio_name)
    return artifact, {"revision_id": "rev1"}, {"candidate_id": "cand1"}


def test_resolve_pair_success_and_errors(monkeypatch, tmp_path):
    artifact, rev, dto = _pair(monkeypatch, tmp_path)
    out = delivery._resolve_pair(None, {}, dto, artifact, rev)
    assert out["name"] == "a_v001.wav" and out["sample_rate"] == 48000

    artifact, rev, dto = _pair(monkeypatch, tmp_path, audio_hash="0" * 64)
    with pytest.raises(delivery.ExportError) as caught:
        delivery._resolve_pair(None, {}, dto, artifact, rev)
    assert caught.value.code == "AUDIO_HASH_MISMATCH"

    artifact, rev, dto = _pair(monkeypatch, tmp_path, sidecar_hash="0" * 64)
    with pytest.raises(delivery.ExportError) as caught:
        delivery._resolve_pair(None, {}, dto, artifact, rev)
    assert caught.value.code == "SIDECAR_HASH_MISMATCH"

    dir1 = tmp_path / "one"
    dir2 = tmp_path / "two"
    dir1.mkdir()
    dir2.mkdir()
    artifact, rev, dto = _pair(monkeypatch, tmp_path, audio_dir=dir1,
                               sidecar_dir=dir2)
    with pytest.raises(delivery.ExportError) as caught:
        delivery._resolve_pair(None, {}, dto, artifact, rev)
    assert caught.value.code == "PAIR_DIRECTORY_MISMATCH"

    artifact, rev, dto = _pair(monkeypatch, tmp_path,
                               sidecar_name="other.provenance.json")
    with pytest.raises(delivery.ExportError) as caught:
        delivery._resolve_pair(None, {}, dto, artifact, rev)
    assert caught.value.code == "SIDECAR_NAME_BINDING"

    artifact, rev, dto = _pair(monkeypatch, tmp_path, audio_name="a.wav")
    with pytest.raises(delivery.ExportError) as caught:
        delivery._resolve_pair(None, {}, dto, artifact, rev)
    assert caught.value.code == "BAD_AUDIO_NAME"

    artifact, rev, dto = _pair(monkeypatch, tmp_path,
                               output=_output(container="flac", bits=16))
    with pytest.raises(delivery.ExportError) as caught:
        delivery._resolve_pair(None, {}, dto, artifact, rev)
    assert caught.value.code == "BAD_AUDIO_NAME"


def test_read_sidecar_and_channels(tmp_path, monkeypatch):
    missing = tmp_path / "missing.json"
    with pytest.raises(delivery.ExportError) as caught:
        delivery._read_sidecar(missing)
    assert caught.value.code == "SIDECAR_UNREADABLE"
    big = tmp_path / "big.json"
    big.write_bytes(b"x" * (2 * 1024 * 1024 + 1))
    with pytest.raises(delivery.ExportError) as caught:
        delivery._read_sidecar(big)
    assert caught.value.code == "SIDECAR_LIMIT"
    bad = tmp_path / "bad.json"
    bad.write_bytes(b"{")
    with pytest.raises(delivery.ExportError) as caught:
        delivery._read_sidecar(bad)
    assert caught.value.code == "SIDECAR_JSON"
    array = tmp_path / "array.json"
    array.write_bytes(b"[]")
    with pytest.raises(delivery.ExportError) as caught:
        delivery._read_sidecar(array)
    assert caught.value.code == "SIDECAR_JSON"
    good = tmp_path / "good.json"
    good.write_text(json.dumps({"output": {}}), encoding="utf-8")
    assert delivery._read_sidecar(good) == {"output": {}}

    for data, expected in (
        ({"output": {"channels": 2}}, 2),
        ({"output": "x", "track": {"channels": 1}}, 1),
        ({"output": None, "channels": 3}, 3),
    ):
        monkeypatch.setattr(delivery, "_read_sidecar", lambda *a, **k: data)
        assert delivery._channels_from_sidecar("x") == expected
    monkeypatch.setattr(delivery, "_read_sidecar", lambda *a, **k: {"output": {}})
    with pytest.raises(delivery.ExportError) as caught:
        delivery._channels_from_sidecar("x")
    assert caught.value.code == "SIDECAR_CHANNELS"


def test_classify_actions():
    baseline = {
        "conf": {"logical_path": "c.wav", "stable_fingerprint": "s",
                 "audio_sha256": "a"},
        "miss": {"logical_path": "m.wav", "stable_fingerprint": "s",
                 "audio_sha256": "a"},
        "ren": {"logical_path": "old.wav", "stable_fingerprint": "s",
                "audio_sha256": "a"},
        "stable": {"logical_path": "stable.wav", "stable_fingerprint": "s",
                   "audio_sha256": "a"},
        "audio": {"logical_path": "audio.wav", "stable_fingerprint": "s",
                  "audio_sha256": "a"},
        "same": {"logical_path": "same.wav", "stable_fingerprint": "s",
                 "audio_sha256": "a"},
    }
    current = {
        "new": {"name": "new.wav", "stable_fingerprint": "s",
                "audio_sha256": "a"},
        "conf": {"name": "c.wav", "stable_fingerprint": "s",
                 "audio_sha256": "a"},
        "miss": {"name": "m.wav", "stable_fingerprint": "s",
                 "audio_sha256": "a"},
        "ren": {"name": "ren.wav", "stable_fingerprint": "s",
                "audio_sha256": "a"},
        "stable": {"name": "stable.wav", "stable_fingerprint": "t",
                   "audio_sha256": "a"},
        "audio": {"name": "audio.wav", "stable_fingerprint": "s",
                  "audio_sha256": "b"},
        "same": {"name": "same.wav", "stable_fingerprint": "s",
                 "audio_sha256": "a"},
    }
    actions = {row["candidate_id"]: row["action"] for row in delivery._classify(
        current, baseline, actual={"conf": "conflict", "miss": "missing"})}
    assert actions == {"new": "new", "conf": "conflict", "miss": "changed",
                       "ren": "renamed", "stable": "changed",
                       "audio": "changed", "same": "unchanged"}


def test_resolve_baseline_state(monkeypatch, tmp_path):
    root = tmp_path / "target"
    (root / "ref").mkdir(parents=True)
    audio = root / "ref" / "a.wav"
    audio.write_bytes(b"audio")
    sidecar = root / "ref" / "a.wav.provenance.json"
    sidecar.write_bytes(b"side")
    baseline = {"c1": {"run_id": "r1", "logical_path": "a.wav",
                       "audio_sha256": _sha(b"audio"),
                       "sidecar_sha256": _sha(b"side")}}
    monkeypatch.setattr(delivery.ledger, "load_intent",
                        lambda *a: {"published_physical_ref": "ref",
                                    "target_root_absolute": str(root)})
    assert delivery._resolve_baseline_state(None, baseline, "folder") == {}
    both = {**baseline,
            "c2": {"run_id": "r1", "logical_path": "a.wav",
                   "audio_sha256": _sha(b"audio"),
                   "sidecar_sha256": _sha(b"side")}}
    assert delivery._resolve_baseline_state(None, both, "folder") == {}
    sidecar.write_bytes(b"edited")
    assert delivery._resolve_baseline_state(
        None, baseline, "folder") == {"c1": "conflict"}
    sidecar.unlink()
    assert delivery._resolve_baseline_state(
        None, baseline, "folder") == {"c1": "missing"}
    sidecar.write_bytes(b"side")

    monkeypatch.setattr(delivery.ledger, "load_intent",
                        lambda *a: (_ for _ in ()).throw(
                            delivery.ledger.LedgerError("X")))
    assert delivery._resolve_baseline_state(
        None, baseline, "folder") == {"c1": "missing"}

    monkeypatch.setattr(delivery.ledger, "load_intent",
                        lambda *a: {"published_physical_ref": "bad",
                                    "target_root_absolute": str(root)})
    assert delivery._resolve_baseline_state(
        None, baseline, "folder") == {"c1": "missing"}
    zip_root = tmp_path / "ziproot"
    zip_root.mkdir()
    with zipfile.ZipFile(zip_root / "ref", "w") as archive:
        archive.writestr("a.wav", b"audio")
        archive.writestr("a.wav.provenance.json", b"side")
    zip_baseline = baseline
    monkeypatch.setattr(delivery.ledger, "load_intent",
                        lambda *a: {"published_physical_ref": "ref",
                                    "target_root_absolute": str(zip_root)})
    assert delivery._resolve_baseline_state(
        None, zip_baseline, "zip") == {}
    (zip_root / "ref").write_bytes(b"not a zip")
    assert delivery._resolve_baseline_state(
        None, zip_baseline, "zip") == {"c1": "missing"}
    missing_zip_root = tmp_path / "emptyzip"
    missing_zip_root.mkdir()
    monkeypatch.setattr(delivery.ledger, "load_intent",
                        lambda *a: {"published_physical_ref": "ref",
                                    "target_root_absolute": str(
                                        missing_zip_root)})
    assert delivery._resolve_baseline_state(
        None, zip_baseline, "zip") == {"c1": "missing"}
    assert delivery._resolve_baseline_state(
        None, baseline, "weird") == {"c1": "missing"}

    monkeypatch.setattr(delivery.ledger, "load_intent",
                        lambda *a: {"published_physical_ref": "ref",
                                    "target_root_absolute": str(root)})
    monkeypatch.setattr(delivery, "_ensure_regular",
                        lambda *a: (_ for _ in ()).throw(
                            delivery.ExportError("X")))
    assert delivery._resolve_baseline_state(
        None, baseline, "folder") == {"c1": "missing"}
