"""Media-Tool-/Probe-/Source-/PCM-/Pfadhelfer und Decode-Frühprüfungen."""

from __future__ import annotations

import json
import stat
import subprocess
from types import SimpleNamespace

import numpy as np
import pytest

from foley_engine.lib import media

FF = "00000000-0000-4000-8000-000000000001"
FP = "00000000-0000-4000-8000-000000000002"


def test_run_streams_write_and_inspect(monkeypatch, tmp_path):
    monkeypatch.setattr(media.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stderr=b"x" * (media.STDERR_LIMIT + 1), returncode=0, stdout=b""))
    with pytest.raises(ValueError, match="TOOL_STDERR_LIMIT"):
        media.run("ff", "x")
    monkeypatch.setattr(media.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stderr=b"", returncode=0, stdout=b"x" * (media.LIMIT_PROBE_BYTES + 1)))
    with pytest.raises(ValueError, match="PROBE_BYTES_LIMIT"):
        media.streams("fp", tmp_path / "a.wav", "wav")
    monkeypatch.setattr(media.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stderr=b"", returncode=0, stdout=b"{"))
    with pytest.raises(ValueError, match="PROBE_JSON"):
        media.streams("fp", tmp_path / "a.wav", "wav")

    path = tmp_path / "a.wav"
    path.write_bytes(b"x")
    monkeypatch.setattr(media, "LIMIT_BYTES", 0)
    with pytest.raises(ValueError, match="REFERENCE_FILE_LIMIT"):
        media.inspect_pcm("ff", "fp", path)
    monkeypatch.undo()
    monkeypatch.setattr(media, "streams", lambda *a: [])
    with pytest.raises(ValueError, match="EXPECTED_PCM_TRACK"):
        media.inspect_pcm("ff", "fp", path)
    monkeypatch.setattr(media, "streams", lambda *a: [
        {"codec_type": "audio", "sample_rate": 1, "channels": 1}])
    with pytest.raises(ValueError, match="REFERENCE_PCM_LIMIT"):
        media.inspect_pcm("ff", "fp", path)
    monkeypatch.setattr(media, "streams", lambda *a: [
        {"codec_type": "audio", "sample_rate": 48000, "channels": 1}])
    monkeypatch.setattr(media, "run", lambda *a, **k: b"")
    with pytest.raises(ValueError, match="REFERENCE_DURATION_OR_SIGNAL_LIMIT"):
        media.inspect_pcm("ff", "fp", path)
    monkeypatch.setattr(media, "run",
                        lambda *a, **k: np.float32(np.nan).tobytes())
    with pytest.raises(ValueError, match="REFERENCE_DURATION_OR_SIGNAL_LIMIT"):
        media.inspect_pcm("ff", "fp", path)


def test_identity_stamp_and_source_errors(monkeypatch, tmp_path):
    regular = SimpleNamespace(st_mode=stat.S_IFREG, st_file_attributes=0,
                              st_birthtime=1.5, st_dev=1, st_ino=2,
                              st_size=3, st_mtime_ns=4, st_ctime_ns=5)
    assert media._identity(regular)[4] == int(1.5 * 1_000_000_000)
    with pytest.raises(ValueError, match="UNSAFE_SOURCE"):
        media._identity(SimpleNamespace(st_mode=stat.S_IFDIR,
                                        st_file_attributes=0))
    with pytest.raises(ValueError, match="UNSAFE_SOURCE"):
        media._identity(SimpleNamespace(st_mode=stat.S_IFREG,
                                        st_file_attributes=0x400))
    for source in (True, False):
        with pytest.raises(ValueError, match="UNSAFE_SOURCE"):
            media._stamp(SimpleNamespace(st_mode=stat.S_IFDIR), source=source)

    source = tmp_path / "a.wav"
    source.write_bytes(b"")
    with pytest.raises(ValueError, match="SOURCE_EMPTY"):
        media._verify_source(source)

    source.write_bytes(b"abc")
    stamps = [(1, 2, 3, 4, 5), (9, 9, 9, 9, 9)]
    monkeypatch.setattr(media, "_stamp", lambda st: stamps.pop(0))
    with pytest.raises(ValueError, match="SOURCE_CHANGED"):
        media._verify_source(source)
    monkeypatch.undo()

    monkeypatch.setattr(media, "_stamp",
                        lambda st: (1, 2, 1, 4, 5))
    with pytest.raises(ValueError, match="SOURCE_CHANGED"):
        media._verify_source(source)
    monkeypatch.undo()

    stamps = [(1, 2, 3, 4, 5), (1, 2, 3, 4, 5), (9, 9, 9, 9, 9)]
    monkeypatch.setattr(media, "_stamp", lambda st: stamps.pop(0))
    with pytest.raises(ValueError, match="SOURCE_CHANGED"):
        media._verify_source(source)
    monkeypatch.undo()

    monkeypatch.setattr(media.os, "open",
                        lambda *a: (_ for _ in ()).throw(FileNotFoundError()))
    with pytest.raises(ValueError, match="SOURCE_MISSING"):
        media._verify_source(source)
    monkeypatch.undo()

    source.write_bytes(b"ab")
    stamps = [(1, 2, 3, 4, 5)] * 3
    monkeypatch.setattr(media, "_stamp", lambda st: stamps.pop(0))
    with pytest.raises(ValueError, match="SOURCE_CHANGED"):
        media._verify_source(source)
    monkeypatch.undo()

    source.write_bytes(b"abc")
    stamps = [(1, 2, 3, 4, 5)] * 3 + [(9, 9, 9, 9, 9)]
    monkeypatch.setattr(media, "_stamp", lambda st: stamps.pop(0))
    with pytest.raises(ValueError, match="SOURCE_CHANGED"):
        media._verify_source(source)


def test_expected_frames_basename_version_validator_and_streams(monkeypatch, tmp_path):
    assert media._expected_frames({"duration_ts": 10, "time_base": "1/2"},
                                  10) == 60
    assert media._expected_frames({"duration_ts": 10, "time_base": "1/0"},
                                  10) is None
    assert media._expected_frames({"duration": "x"}, 10) is None
    assert media._expected_frames({"duration": -1}, 10) is None
    assert media._expected_frames({"duration": 1}, 10) == 20

    for bad in (None, "", ".", "..", "a/b", "a\\b", "a:b", "a.", "a ",
                "a\x01", "x" * 256):
        with pytest.raises(ValueError, match="BAD_BASENAME"):
            media._safe_basename(bad)
    assert media._safe_basename("safe.wav") == "safe.wav"

    monkeypatch.setattr(media.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=1, stdout=b"x"))
    with pytest.raises(ValueError, match="FFMPEG_VERSION"):
        media._ffver("ff")
    monkeypatch.setattr(media.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=0, stdout=b""))
    with pytest.raises(ValueError, match="FFMPEG_VERSION"):
        media._ffver("ff")
    monkeypatch.setattr(media.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=0, stdout=b"\n"))
    with pytest.raises(ValueError, match="FFMPEG_VERSION"):
        media._ffver("ff")

    monkeypatch.setattr(media, "SCHEMA", tmp_path / "missing.json")
    with pytest.raises(ValueError, match="SCHEMA_MISSING"):
        media._load_validator()

    with pytest.raises(ValueError, match="NO_AUDIO"):
        media._select_audio_stream([], None)
    audio = [{"codec_type": "audio", "index": 0}]
    with pytest.raises(ValueError, match="AMBIGUOUS_AUDIO_STREAM"):
        media._select_audio_stream(audio + [{"codec_type": "audio", "index": 1}],
                                   None)
    for bad in (True, -1, "x"):
        with pytest.raises(ValueError, match="BAD_STREAM_INDEX"):
            media._select_audio_stream(audio, bad)
    with pytest.raises(ValueError, match="STREAM_UNSUPPORTED"):
        media._select_audio_stream(audio, 9)


def _decode_env(monkeypatch, tmp_path, chosen):
    ff = tmp_path / "ff"
    fp = tmp_path / "fp"
    ff.write_bytes(b"")
    fp.write_bytes(b"")
    source = tmp_path / "a.wav"
    source.write_bytes(b"x")
    out = tmp_path / "out"
    monkeypatch.setattr(media, "_verify_source", lambda *a: {
        "original_basename": "a.wav", "sha256": "x", "size_bytes": 1})
    monkeypatch.setattr(media, "_load_validator", lambda: object())
    monkeypatch.setattr(media, "_engine_build", lambda *a: "")
    monkeypatch.setattr(media, "_ffver", lambda *a: "")
    monkeypatch.setattr(media, "probe", lambda *a: {"streams": [], "format": {}})
    monkeypatch.setattr(media, "_select_audio_stream", lambda *a: chosen)
    return source, out, str(ff), str(fp)


def test_decode_early_validation(monkeypatch, tmp_path):
    with pytest.raises(ValueError, match="TOOL_MISSING"):
        media.decode(tmp_path / "a.wav", tmp_path / "out",
                     str(tmp_path / "missing_ff"), str(tmp_path / "missing_fp"),
                     source_id=FF, artifact_id=FP)
    with pytest.raises(ValueError, match="REFERENCE_PCM_LIMIT"):
        source, out, ff, fp = _decode_env(monkeypatch, tmp_path,
                                          {"index": 0, "sample_rate": 1,
                                           "channels": 1, "codec_name": "x"})
        media.decode(source, out, ff, fp, source_id=FF, artifact_id=FP)
    with pytest.raises(ValueError, match="REFERENCE_PCM_LIMIT"):
        source, out, ff, fp = _decode_env(
            monkeypatch, tmp_path, {"index": 0, "sample_rate": 48000,
                                    "channels": 99, "codec_name": "x"})
        media.decode(source, out, ff, fp, source_id=FF, artifact_id=FP)
    with pytest.raises(ValueError, match="STREAM_UNSUPPORTED"):
        source, out, ff, fp = _decode_env(
            monkeypatch, tmp_path, {"index": 0, "sample_rate": 48000,
                                    "channels": 1})
        media.decode(source, out, ff, fp, source_id=FF, artifact_id=FP)
    with pytest.raises(ValueError, match="DECODE_LIMIT"):
        source, out, ff, fp = _decode_env(
            monkeypatch, tmp_path, {"index": 0, "sample_rate": 48000,
                                    "channels": 1, "codec_name": "x",
                                    "duration": 1e9})
        media.decode(source, out, ff, fp, source_id=FF, artifact_id=FP)
    with pytest.raises(ValueError, match="BAD_BASENAME"):
        source, out, ff, fp = _decode_env(
            monkeypatch, tmp_path, {"index": 0, "sample_rate": 48000,
                                    "channels": 1, "codec_name": "x"})
        monkeypatch.setattr(media, "_verify_source", lambda *a: {
            "original_basename": "x" * 256, "sha256": "x", "size_bytes": 1})
        media.decode(source, out, ff, fp, source_id=FF, artifact_id=FP)

    with pytest.raises(ValueError, match="DECODE_LIMIT"):
        source, out, ff, fp = _decode_env(
            monkeypatch, tmp_path, {"index": 0, "sample_rate": 48000,
                                    "channels": 1, "codec_name": "x",
                                    "duration": 1})
        monkeypatch.setattr(media, "LIMIT_BYTES", 0)
        media.decode(source, out, ff, fp, source_id=FF, artifact_id=FP)
