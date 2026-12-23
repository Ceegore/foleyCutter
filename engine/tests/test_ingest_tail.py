"""Verified-Track, Regular-Prüfung, Aufräumen, Tracks-Liste und Dispatch."""

from __future__ import annotations

import hashlib
import stat
from types import SimpleNamespace

import pytest

from foley_engine import ingest


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class _DB:
    def __init__(self, row):
        self.row = row

    def execute(self, *a, **k):
        return SimpleNamespace(fetchone=lambda: self.row)


def _p(root, row):
    return SimpleNamespace(root=root, db=_DB(row))


def _row(tmp_path, audio, sidecar, source, **over):
    row = {
        "track_id": "t1", "frame_count": 10, "sample_rate": 48000,
        "channel_count": 1, "track_artifact_id": "a1", "artifact_id": "a1",
        "relative_audio_path": "artifacts/a.wav",
        "relative_sidecar_path": "artifacts/a.wav.provenance.json",
        "audio_hash": _sha(audio), "sidecar_hash": _sha(sidecar),
        "size_bytes": len(audio), "state": "published",
        "axis_mapping_json": None,
    }
    row.update(over)
    return row


def test_verified_existing_track_paths(monkeypatch, tmp_path):
    root = tmp_path / "project"
    (root / "artifacts").mkdir(parents=True)
    (root / "sources").mkdir()
    audio = root / "artifacts" / "a.wav"
    sidecar = root / "artifacts" / "a.wav.provenance.json"
    audio.write_bytes(b"audio")
    sidecar.write_bytes(b"sidecar")
    source = root / "sources" / "s.wav"
    source.write_bytes(b"source")
    row = _row(tmp_path, b"audio", b"sidecar", b"source")
    args = dict(source_path=source, expected_sha=_sha(b"source"),
                expected_size=len(b"source"))
    p = _p(root, row)
    assert ingest._verified_existing_track(p, "s1", 0, **args)["track_id"] == "t1"
    assert ingest._verified_existing_track(
        _p(root, {**row, "track_artifact_id": "other"}), "s1", 0,
        **args) is None
    assert ingest._verified_existing_track(
        _p(root, {**row, "relative_audio_path": "../outside"}), "s1", 0,
        **args) is None
    assert ingest._verified_existing_track(
        _p(root, {**row, "size_bytes": 1}), "s1", 0, **args) is None
    assert ingest._verified_existing_track(
        _p(root, {**row, "audio_hash": "bad"}), "s1", 0, **args) is None
    assert ingest._verified_existing_track(
        _p(root, {**row, "sidecar_hash": "bad"}), "s1", 0, **args) is None
    assert ingest._verified_existing_track(
        p, "s1", 0, source_path=tmp_path / "missing",
        expected_sha=_sha(b"source"), expected_size=len(b"source")) is None
    assert ingest._verified_existing_track(
        p, "s1", 0, source_path=source, expected_sha=_sha(b"source"),
        expected_size=1) is None
    assert ingest._verified_existing_track(
        p, "s1", 0, source_path=source, expected_sha="bad",
        expected_size=len(b"source")) is None

    audio.unlink()
    assert ingest._verified_existing_track(p, "s1", 0, **args) is None
    audio.write_bytes(b"audio")
    sidecar.unlink()
    assert ingest._verified_existing_track(p, "s1", 0, **args) is None

    sidecar.write_bytes(b"sidecar")
    real_hash = ingest._sha256_file

    def fail_audio(path):
        if path == audio:
            raise OSError("x")
        return real_hash(path)

    monkeypatch.setattr(ingest, "_sha256_file", fail_audio)
    assert ingest._verified_existing_track(p, "s1", 0, **args) is None


def test_regular_check(monkeypatch, tmp_path):
    assert ingest._is_regular_no_reparse(tmp_path / "missing") is False
    assert ingest._is_regular_no_reparse(tmp_path) is False
    file = tmp_path / "f"
    file.write_bytes(b"x")
    assert ingest._is_regular_no_reparse(file) is True
    monkeypatch.setattr(ingest, "_is_reparse_stat", lambda st: True)
    assert ingest._is_regular_no_reparse(file) is False
    monkeypatch.undo()


def test_discard_removes_only_own_project_folders(tmp_path):
    root = tmp_path / "project"
    own = root / "sources" / "u1"
    foreign = tmp_path / "elsewhere"
    nested = root / "artifacts" / "u2" / "deep"
    for d in (own, foreign, nested):
        d.mkdir(parents=True)
        (d / "x").write_bytes(b"x")
    ingest._discard_dirs(SimpleNamespace(root=root),
                         [own, foreign, nested, root / "artifacts" / "missing"])
    assert not own.exists()
    assert (foreign / "x").exists() and (nested / "x").exists()


def test_tracks_list_import_one_and_dispatch(monkeypatch):
    with pytest.raises(ValueError, match="BAD_LIMIT"):
        ingest._tracks_list(None, {"limit": 0})
    with pytest.raises(ValueError, match="BAD_OFFSET"):
        ingest._tracks_list(None, {"offset": -1})
    with pytest.raises(ValueError, match="UNKNOWN_METHOD"):
        ingest.handle(None, {}, "unknown", {})
    with pytest.raises(ValueError, match="BAD_PARAMS"):
        ingest.handle(None, {}, "import.preview", 1)

    monkeypatch.setattr(ingest, "_import_commit",
                        lambda *a: {"errors": [{"code": "X"}]})
    with pytest.raises(ValueError, match="X"):
        ingest.import_one(None, {}, "p", "t")
    monkeypatch.setattr(ingest, "_import_commit", lambda *a: {"items": []})
    with pytest.raises(ValueError, match="NO_ITEM"):
        ingest.import_one(None, {}, "p", "t")
    monkeypatch.setattr(ingest, "_import_commit",
                        lambda *a: {"items": [{"ok": True}]})
    assert ingest.import_one(None, {}, "p", "t") == {"ok": True}

    monkeypatch.setattr(ingest, "METHODS", frozenset({"bogus"}))
    with pytest.raises(ValueError, match="UNKNOWN_METHOD"):
        ingest.handle(None, {}, "bogus", {})
