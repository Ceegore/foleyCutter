"""Media: ffmpeg-Prozessfehler und Decode-Sidecar-/Frame-Prüfungen."""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from foley_engine.lib import media

U1 = "00000000-0000-4000-8000-000000000001"
U2 = "00000000-0000-4000-8000-000000000002"


class _Stderr:
    def __init__(self, chunks):
        self.chunks = list(chunks)
        self.closed = False

    def read(self, _size):
        return self.chunks.pop(0) if self.chunks else b""

    def close(self):
        self.closed = True


class _Proc:
    def __init__(self, *, chunks=(b"",), code=0, poll_value=0,
                 wait_timeout=False, second_wait_timeout=False):
        self.stderr = _Stderr(chunks)
        self.code = code
        self.poll_value = poll_value
        self.wait_timeout = wait_timeout
        self.second_wait_timeout = second_wait_timeout
        self.killed = False
        self.wait_calls = 0

    def wait(self, timeout=None):
        self.wait_calls += 1
        if self.wait_timeout and self.wait_calls == 1:
            raise subprocess.TimeoutExpired("ff", 1)
        if self.second_wait_timeout and self.wait_calls == 2:
            raise subprocess.TimeoutExpired("ff", 1)
        return self.code

    def poll(self):
        return self.poll_value

    def kill(self):
        self.killed = True


def _install(monkeypatch, *, create=False, **proc_kw):
    def popen(args, **kwargs):
        if create:
            Path(args[-1]).write_bytes(b"x")
        return _Proc(**proc_kw)

    monkeypatch.setattr(media.subprocess, "Popen", popen)


def _call(tmp_path, target, **kwargs):
    return media._ffmpeg_to_wav(
        "ff", "fp", tmp_path / "source.wav", target,
        formats="wav", stream_index=0, rate=48000, channels=1, **kwargs)


def test_ffmpeg_to_wav_process_errors(monkeypatch, tmp_path):
    target = tmp_path / "exists.wav"
    target.write_bytes(b"x")
    with pytest.raises(FileExistsError):
        _call(tmp_path, target)

    _install(monkeypatch, chunks=[b"x" * (media.STDERR_LIMIT + 1)])
    target = tmp_path / "stderr.wav"
    with pytest.raises(ValueError, match="TOOL_STDERR_LIMIT"):
        _call(tmp_path, target)

    _install(monkeypatch, chunks=[b"small", b""])
    with pytest.raises(ValueError, match="DECODE_EMPTY"):
        _call(tmp_path, tmp_path / "stderr-small.wav")

    _install(monkeypatch, wait_timeout=True)
    with pytest.raises(ValueError, match="DECODE_TIMEOUT"):
        _call(tmp_path, tmp_path / "timeout.wav")

    _install(monkeypatch, code=1)
    with pytest.raises(ValueError, match="DECODE_FAILED"):
        _call(tmp_path, tmp_path / "failed.wav")

    _install(monkeypatch)
    with pytest.raises(ValueError, match="DECODE_EMPTY"):
        _call(tmp_path, tmp_path / "empty.wav")

    _install(monkeypatch, poll_value=None, second_wait_timeout=True)
    with pytest.raises(ValueError, match="DECODE_EMPTY"):
        _call(tmp_path, tmp_path / "poll.wav")

    _install(monkeypatch, create=True)
    target = tmp_path / "limit.wav"
    monkeypatch.setattr(media, "LIMIT_BYTES", 0)
    with pytest.raises(ValueError, match="DECODE_FILE_LIMIT"):
        _call(tmp_path, target)
    monkeypatch.undo()
    _install(monkeypatch, create=True)

    for observed, code in (
        ({"codec": "other", "sample_rate": 48000, "channels": 1,
          "frames": 1}, "DECODE_CODEC_MISMATCH"),
        ({"codec": "pcm_f32le", "sample_rate": 44100, "channels": 1,
          "frames": 1}, "DECODE_FORMAT_MISMATCH"),
        ({"codec": "pcm_f32le", "sample_rate": 48000, "channels": 1,
          "frames": 48000 * (media.LIMIT_SECONDS + 1)}, "DECODE_LIMIT"),
    ):
        target = tmp_path / (code + ".wav")
        monkeypatch.setattr(media, "inspect_pcm",
                            lambda *a, **k: (observed, None))
        with pytest.raises(ValueError, match=code):
            _call(tmp_path, target)


def _decode_env(monkeypatch, tmp_path, name, observed, observed2=None,
                strict=None):
    root = tmp_path / name
    root.mkdir()
    ff = root / "ff"
    fp = root / "fp"
    ff.write_bytes(b"")
    fp.write_bytes(b"")
    source = root / "a.wav"
    source.write_bytes(b"x")
    out = root / "out"
    monkeypatch.setattr(media, "_verify_source", lambda *a: {
        "original_basename": "a.wav", "sha256": "x", "size_bytes": 1})
    monkeypatch.setattr(media, "_load_validator", lambda: object())
    monkeypatch.setattr(media, "_engine_build", lambda *a: "")
    monkeypatch.setattr(media, "_ffver", lambda *a: "")
    monkeypatch.setattr(media, "streams", lambda *a: [])
    monkeypatch.setattr(media, "_select_audio_stream", lambda *a: {
        "index": 0, "sample_rate": 48000, "channels": 1,
        "codec_name": "pcm_f32le"})
    monkeypatch.setattr(media, "provenance_p1", SimpleNamespace(
        fingerprint=lambda *a: "h", verify=lambda *a, **k: None))
    monkeypatch.setattr(media, "inspect_pcm",
                        lambda *a, **k: (observed2 or observed, None))
    if strict is not None:
        monkeypatch.setattr(media, "strict_json", lambda *a: strict)

    def to_wav(ff, fp, source, target, **kwargs):
        target.write_bytes(b"audio")
        return observed

    monkeypatch.setattr(media, "_ffmpeg_to_wav", to_wav)
    return source, out, str(ff), str(fp)


def test_decode_frame_and_sidecar_paths(monkeypatch, tmp_path):
    observed = {"codec": "pcm_f32le", "sample_rate": 48000,
                "channels": 1, "frames": 0}
    source, out, ff, fp = _decode_env(monkeypatch, tmp_path, "frames0",
                                      observed)
    with pytest.raises(ValueError, match="DECODE_EMPTY"):
        media.decode(source, out, ff, fp, source_id=U1, artifact_id=U2)

    observed = {"codec": "pcm_f32le", "sample_rate": 48000,
                "channels": 1, "frames": 10}
    source, out, ff, fp = _decode_env(monkeypatch, tmp_path, "sidecar",
                                      observed, strict=[])
    with pytest.raises(ValueError, match="SIDECAR_JSON"):
        media.decode(source, out, ff, fp, source_id=U1, artifact_id=U2)

    observed2 = {**observed, "frames": 11}
    source, out, ff, fp = _decode_env(monkeypatch, tmp_path, "interval",
                                      observed, observed2=observed2,
                                      strict={"ok": True})
    with pytest.raises(ValueError, match="SIDECAR_INVALID"):
        media.decode(source, out, ff, fp, source_id=U1, artifact_id=U2)
