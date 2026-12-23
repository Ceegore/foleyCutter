"""Rand- und Fehlerpfadtests fuer render_recipe und render_media."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from foley_engine.lib import render_media, render_recipe


def _recipe(**overrides):
    value = dict(render_recipe.DEFAULT)
    value.update(overrides)
    return value


def test_recipe_validation_errors():
    with pytest.raises(ValueError, match="RECIPE_KEYS"):
        render_recipe.validate([])
    with pytest.raises(ValueError, match="RECIPE_KEYS"):
        render_recipe.validate({**_recipe(), "extra": 1})
    for key, value in (("container", "ogg"), ("bits", 8), ("rate", "44100"),
                       ("channels", "stereo"), ("dc_remove", 1),
                       ("mode", "stitch")):
        with pytest.raises(ValueError, match="RECIPE_ENUM"):
            render_recipe.validate(_recipe(**{key: value}))
    for value in (-70000, 0, "x", True):
        with pytest.raises(ValueError, match="RECIPE_GAIN"):
            render_recipe.validate(_recipe(peak_target_mdb=value))
    with pytest.raises(ValueError, match="LOOP_WITH_FADE"):
        render_recipe.validate(_recipe(mode="loop", fade_in=1))
    with pytest.raises(ValueError, match="ONESHOT_WITH_CROSSFADE"):
        render_recipe.validate(_recipe(mode="one_shot", crossfade=1))
    for value in (float("inf"), float("nan")):
        with pytest.raises(ValueError, match="NONFINITE_METRIC"):
            render_recipe.dec(value)
    with pytest.raises(ValueError, match="LOOP_TOO_SHORT"):
        render_recipe.seam(np.ones((1, 1)))


def test_recipe_apply_errors_and_review_flags():
    audio = np.ones((10, 1))
    for rate in (7999, 96001, True):
        with pytest.raises(ValueError, match="REFERENCE_RATE"):
            render_recipe.apply(audio, rate, 0, 10, _recipe())
    with pytest.raises(ValueError, match="REFERENCE_TRACK_LIMIT"):
        render_recipe.apply(np.ones((10, 3)), 48000, 0, 10, _recipe())
    # A long source is fine; only the cut has a limit.
    limit = render_recipe.MAX_CLIP_SECONDS
    long_audio = np.full((8000 * (limit + 2), 1), 0.25)
    q_long, _ = render_recipe.apply(long_audio, 8000, 8000 * limit, 8000 * limit + 10,
                                    _recipe(rate="native"))
    assert q_long.shape == (10, 1)
    with pytest.raises(ValueError, match="CLIP_TOO_LONG"):
        render_recipe.apply(long_audio, 8000, 0, 8000 * limit + 1, _recipe(rate="native"))
    with pytest.raises(ValueError, match="INVALID_SIGNAL"):
        render_recipe.apply(np.ones(10), 48000, 0, 10, _recipe())
    with pytest.raises(ValueError, match="LOOP_TOO_SHORT"):
        render_recipe.apply(np.ones((1, 1)), 48000, 0, 1,
                            _recipe(mode="loop"))
    with pytest.raises(ValueError, match="FADE_SAFE_REGION_BOUNDS"):
        render_recipe.apply(np.ones((5, 1)), 48000, 0, 5,
                            _recipe(safe_pre=10))
    q, trace = render_recipe.apply(np.full((10, 1), 0.0005), 48000, 0, 10,
                                   _recipe())
    assert "QUIET_REVIEW" in trace["warnings"] and q.shape == (10, 1)
    stereo = np.tile(np.array([[0.5, -0.4]]), (100, 1))
    _, trace2 = render_recipe.apply(stereo, 48000, 0, 100,
                                    _recipe(channels="mono"))
    assert "CHANNEL_CANCEL" in trace2["warnings"]
    _, trace3 = render_recipe.apply(np.full((100, 2), 0.5), 48000, 0, 100,
                                    _recipe(channels="mono"))
    assert "CHANNEL_CANCEL" not in trace3["warnings"]


def test_parent_errors(tmp_path, monkeypatch):
    track = tmp_path / "track.wav"
    track.write_bytes(b"x")
    wrong = tmp_path / "wrong.json"
    wrong.write_bytes(b"{}")
    with pytest.raises(ValueError, match="REFERENCE_FILE_LIMIT"):
        monkeypatch.setattr(render_media, "regular",
                            lambda _p: SimpleNamespace(
                                st_size=render_media.LIMIT + 1))
        render_media.parent(track, wrong, "ff", "fp")
    monkeypatch.undo()
    with pytest.raises(ValueError, match="PARENT_SIDECAR_PATH"):
        render_media.parent(track, wrong, "ff", "fp")
    right = tmp_path / "track.wav.provenance.json"
    right.write_text(json.dumps({"artifact_type": "not"}), encoding="utf-8")
    with pytest.raises(ValueError, match="AUTHORITATIVE_TRACK_REQUIRED"):
        render_media.parent(track, right, "ff", "fp")


def test_check_basename_and_inspect_errors(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="FORMAT_FILENAME"):
        render_media.check_basename(Path("a.ogg"), "wav")
    path = tmp_path / "a.wav"
    path.write_bytes(b"\x00")
    r = {"container": "wav", "bits": 16}
    trace = {"sample_rate": 48000, "channels": 1, "frames": 1}
    with pytest.raises(ValueError, match="REFERENCE_FILE_LIMIT"):
        monkeypatch.setattr(render_media, "regular",
                            lambda _p: SimpleNamespace(
                                st_size=render_media.LIMIT + 1))
        render_media.inspect_encoded("ff", "fp", path, r, trace, b"\x00\x00")
    monkeypatch.undo()
    monkeypatch.setattr(render_media, "streams", lambda *a, **k: [])
    with pytest.raises(ValueError, match="ENCODE_STREAM_COUNT"):
        render_media.inspect_encoded("ff", "fp", path, r, trace, b"\x00\x00")
    monkeypatch.setattr(render_media, "streams", lambda *a, **k: [
        {"codec_type": "audio", "codec_name": "wrong", "sample_rate": "48000",
         "channels": 1, "bits_per_raw_sample": 16}])
    with pytest.raises(ValueError, match="ENCODE_FORMAT_MISMATCH"):
        render_media.inspect_encoded("ff", "fp", path, r, trace, b"\x00\x00")
    monkeypatch.setattr(render_media, "streams", lambda *a, **k: [
        {"codec_type": "audio", "codec_name": "pcm_s16le",
         "sample_rate": "48000", "channels": 1,
         "bits_per_raw_sample": 16}])
    monkeypatch.setattr(render_media, "run", lambda *a, **k: b"bad")
    with pytest.raises(ValueError, match="PCM_ROUNDTRIP_MISMATCH"):
        render_media.inspect_encoded("ff", "fp", path, r, trace, b"\x00\x00")


def test_encode_and_materialize_errors(tmp_path):
    existing = tmp_path / "existing.wav"
    existing.write_bytes(b"x")
    with pytest.raises(FileExistsError):
        render_media.encode("ff", existing, {"container": "wav", "bits": 16},
                            {"channels": 1, "frames": 1, "sample_rate": 48000},
                            b"\x00\x00")
    kit = Path(render_media.__file__).resolve().parents[1] / "not-created"
    with pytest.raises(ValueError, match="OUTPUT_MUST_BE_OUTSIDE_KIT"):
        render_media.materialize("t", "s", kit, "a.wav", 0, 1, _recipe(),
                                 "ff", "fp")
    with pytest.raises(ValueError, match="FORMAT_FILENAME"):
        render_media.materialize("t", "s", tmp_path, "../a.wav", 0, 1,
                                 _recipe(), "ff", "fp")


def _verify_meta():
    return {
        "schema_version": "format-reference-v1", "artifact_id": "a",
        "created_at": "2026-01-01T00:00:00+00:00",
        "parent": {"id": "p", "sample_rate": 48000},
        "interval": {"start_frame": 0, "end_frame_exclusive": 1},
        "recipe": _recipe(), "trace": {"t": 1}, "encoding": {"e": 1},
        "tools": {"tool": 1}, "output": {"o": 1},
        "technical_fingerprint": "bad",
    }


def _verify_env(tmp_path, monkeypatch, meta):
    audio = tmp_path / "a.wav"
    audio.write_bytes(b"x")
    receipt = tmp_path / "a.wav.provenance.json"
    receipt.write_text(json.dumps(meta), encoding="utf-8")
    monkeypatch.setattr(render_media, "load_schema",
                        lambda _s: SimpleNamespace(validate=lambda _m: None))
    monkeypatch.setattr(render_media, "parent",
                        lambda *a, **k: ({"id": "p", "sample_rate": 48000},
                                         np.ones((10, 1)), "s"))
    monkeypatch.setattr(render_media, "tool_info",
                        lambda *_a: {"tool": 1})
    monkeypatch.setattr(render_media, "encoding",
                        lambda _r: {"e": 1})
    monkeypatch.setattr(render_media.render_recipe, "apply",
                        lambda *a, **k: (np.ones((1, 1), dtype=np.int32),
                                         {"t": 1}))
    monkeypatch.setattr(render_media, "inspect_encoded",
                        lambda *a, **k: {"o": 1})
    return audio, receipt


def test_verify_render_errors(tmp_path, monkeypatch):
    audio = tmp_path / "a.wav"
    audio.write_bytes(b"x")
    wrong = tmp_path / "wrong.json"
    wrong.write_bytes(b"{}")
    with pytest.raises(ValueError, match="RECEIPT_PATH_OR_SIZE"):
        render_media.verify_render("t", "s", audio, wrong, "ff", "fp")

    meta = _verify_meta()
    meta["parent"] = {"id": "q", "sample_rate": 48000}
    audio, receipt = _verify_env(tmp_path, monkeypatch, meta)
    with pytest.raises(ValueError, match="PARENT_OR_BUILD_MISMATCH"):
        render_media.verify_render("t", "s", audio, receipt, "ff", "fp")

    meta = _verify_meta()
    meta["trace"] = {"t": 2}
    audio, receipt = _verify_env(tmp_path, monkeypatch, meta)
    with pytest.raises(ValueError, match="TRACE_MISMATCH"):
        render_media.verify_render("t", "s", audio, receipt, "ff", "fp")

    meta = _verify_meta()
    meta["output"] = {"o": 2}
    audio, receipt = _verify_env(tmp_path, monkeypatch, meta)
    with pytest.raises(ValueError, match="OUTPUT_MISMATCH"):
        render_media.verify_render("t", "s", audio, receipt, "ff", "fp")

    meta = _verify_meta()
    meta["parent"] = {"id": "p", "sample_rate": 48000}
    audio, receipt = _verify_env(tmp_path, monkeypatch, meta)
    with pytest.raises(ValueError, match="FINGERPRINT_MISMATCH"):
        render_media.verify_render("t", "s", audio, receipt, "ff", "fp")
