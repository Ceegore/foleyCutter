"""Decode, Probe, Preview und Import-Commit-Validierung."""

from __future__ import annotations

import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from foley_engine import ingest
from foley_engine.lib import media


def test_decode_and_probe_paths(monkeypatch, tmp_path):
    with pytest.raises(ValueError, match="TOOL_MISSING"):
        ingest.decode_one({}, tmp_path / "a.wav", tmp_path, source_id="s",
                          artifact_id="a", stream_index=None)
    monkeypatch.setattr(ingest._media, "decode", lambda *a, **k: {"ok": True})
    assert ingest.decode_one({"ffmpeg": "ff", "ffprobe": "fp"},
                             tmp_path / "a.wav", tmp_path, source_id="s",
                             artifact_id="a", stream_index=None) == {
        "ok": True}

    monkeypatch.setattr(media, "FORMATS", {"wav": ("fmt",)})
    with pytest.raises(ValueError, match="UNSUPPORTED_SOURCE_FORMAT"):
        ingest._probe_audio_streams("fp", tmp_path / "a.xyz", ".xyz", None)
    monkeypatch.setattr(media, "streams", lambda *a: [])
    with pytest.raises(ValueError, match="NO_AUDIO"):
        ingest._probe_audio_streams("fp", tmp_path / "a.wav", ".wav", None)
    monkeypatch.setattr(media, "streams",
                        lambda *a: [{"codec_type": "audio", "index": 0}])
    assert ingest._probe_audio_streams(
        "fp", tmp_path / "a.wav", ".wav", None)["chosen"]["index"] == 0
    monkeypatch.setattr(media, "streams", lambda *a: [
        {"codec_type": "audio", "index": 0},
        {"codec_type": "audio", "index": 1},
        {"codec_type": "video", "index": 2},
    ])
    assert ingest._probe_audio_streams(
        "fp", tmp_path / "a.wav", ".wav", None)["chosen"] is None
    assert ingest._probe_audio_streams(
        "fp", tmp_path / "a.wav", ".wav", 1)["chosen"]["index"] == 1
    with pytest.raises(ValueError, match="STREAM_UNSUPPORTED"):
        ingest._probe_audio_streams("fp", tmp_path / "a.wav", ".wav", 9)


def test_preview_validation_and_size_paths(monkeypatch, tmp_path):
    for q, code in (
        ({}, "BAD_PATHS"),
        ({"paths": "x"}, "BAD_PATHS"),
        ({"paths": [1]}, "BAD_PATHS"),
        ({"paths": [""]}, "BAD_PATHS"),
        ({"paths": ["a\x00b"]}, "BAD_PATHS"),
        ({"paths": [str(tmp_path)], "recurse": 1}, "BAD_RECURSE"),
    ):
        with pytest.raises(ValueError, match=code):
            ingest._preview(None, {}, q)
    too_many = [str(tmp_path)] * (ingest.MAX_FILES_PER_COMMIT * 4 + 1)
    with pytest.raises(ValueError, match="TOO_MANY_PATHS"):
        ingest._preview(None, {}, {"paths": too_many})
    monkeypatch.setattr(ingest, "_enumerate_paths",
                        lambda *a, **k: [Path("x")] * (
                            ingest.MAX_FILES_PER_COMMIT + 1))
    with pytest.raises(ValueError, match="TOO_MANY_FILES"):
        ingest._preview(None, {}, {"paths": [str(tmp_path)]})

    empty = tmp_path / "empty.wav"
    empty.write_bytes(b"")
    monkeypatch.setattr(ingest, "_enumerate_paths", lambda *a, **k: [empty])
    result = ingest._preview(None, {"ffprobe": "fp"},
                             {"paths": [str(empty)]})
    assert result["errors"][0]["code"] == "SOURCE_EMPTY"

    big = tmp_path / "big.wav"
    big.write_bytes(b"x")
    monkeypatch.setattr(ingest, "_enumerate_paths", lambda *a, **k: [big])
    real_stat = Path.stat

    def fake_stat(self, follow_symlinks=True):
        if self == big:
            return SimpleNamespace(st_mode=stat.S_IFREG, st_file_attributes=0,
                                   st_size=ingest.SIZE_LIMIT_BYTES + 1)
        return real_stat(self, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(Path, "stat", fake_stat)
    result = ingest._preview(None, {"ffprobe": "fp"}, {"paths": [str(big)]})
    assert result["errors"] and result["errors"][0]["basename"] == "big.wav"

    monkeypatch.undo()
    monkeypatch.setattr(ingest, "_enumerate_paths", lambda *a, **k: [big])
    monkeypatch.setattr(ingest, "_probe_audio_streams",
                        lambda *a: {"chosen": None})
    result = ingest._preview(None, {"ffprobe": "fp"}, {"paths": [str(big)]})
    assert result["errors"][0]["code"] == "AMBIGUOUS_AUDIO_STREAM"


def test_preview_tool_missing_and_oserror(monkeypatch, tmp_path):
    file = tmp_path / "a.wav"
    file.write_bytes(b"x")
    monkeypatch.setattr(ingest, "_enumerate_paths", lambda *a, **k: [file])
    result = ingest._preview(None, {}, {"paths": [str(file)]})
    assert result["errors"][-1]["code"] == "TOOL_MISSING"
    monkeypatch.setattr(ingest, "_probe_audio_streams",
                        lambda *a: {"chosen": {"index": 0}})
    assert ingest._preview(None, {"ffprobe": "fp"},
                           {"paths": [str(file)]})["items"][0]["basename"] == (
        "a.wav")
    monkeypatch.setattr(Path, "stat",
                        lambda self, *a, **k: (_ for _ in ()).throw(
                            OSError("x")))
    result = ingest._preview(None, {"ffprobe": "fp"},
                             {"paths": [str(file)]})
    assert result["errors"][0]["code"] == "SOURCE_MISSING"
    assert ingest._size_of(file) == 0


def test_import_commit_validation(tmp_path):
    path = str(tmp_path)
    with pytest.raises(ValueError, match="BAD_PATHS"):
        ingest._import_commit(None, {}, {}, "t")
    with pytest.raises(ValueError, match="TOO_MANY_PATHS"):
        ingest._import_commit(None, {}, {"paths": [path] * (
            ingest.MAX_FILES_PER_COMMIT * 4 + 1)}, "t")
    with pytest.raises(ValueError, match="BAD_PATHS"):
        ingest._import_commit(None, {}, {"paths": [1]}, "t")
    with pytest.raises(ValueError, match="BAD_PATHS"):
        ingest._import_commit(None, {}, {"paths": [""]}, "t")
    with pytest.raises(ValueError, match="BAD_PATHS"):
        ingest._import_commit(None, {}, {"paths": ["relative"]}, "t")
    with pytest.raises(ValueError, match="BAD_RECURSE"):
        ingest._import_commit(None, {}, {"paths": [path], "recurse": 1}, "t")
    with pytest.raises(ValueError, match="BAD_COPY_MODE"):
        ingest._import_commit(None, {}, {"paths": [path],
                                         "copy_mode": "bad"}, "t")
    for bad in (True, -1, "x"):
        with pytest.raises(ValueError, match="BAD_STREAM_INDEX"):
            ingest._import_commit(None, {}, {"paths": [path],
                                             "stream_index": bad}, "t")
    with pytest.raises(ValueError, match="LISTING_ID_REQUIRED"):
        ingest._import_commit(None, {}, {"paths": [path],
                                         "listing_id": "a" * 64}, "t")
    with pytest.raises(ValueError, match="TOOL_MISSING"):
        ingest._import_commit(None, {}, {"paths": [path]}, "t")
