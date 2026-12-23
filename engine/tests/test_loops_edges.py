"""Loops-Validatoren, Artefakt-/Signalpfade, Proposal und Render."""

from __future__ import annotations

import json
import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from foley_engine import loops


class _Cur:
    def __init__(self, row):
        self.row = row

    def fetchone(self):
        return self.row


class _DB:
    def __init__(self, row):
        self.row = row

    def execute(self, *a, **k):
        return _Cur(self.row)


def _artifact_row(**over):
    row = {"id": "a", "owner_type": "revision", "owner_id": "r",
           "artifact_role": "pcm_master", "relative_audio_path": "audio.wav",
           "relative_sidecar_path": "audio.wav.provenance.json",
           "audio_hash": "x", "sidecar_hash": "y", "state": "published"}
    row.update(over)
    return row


def test_int_float_and_recipe_validation():
    with pytest.raises(ValueError, match="BAD"):
        loops._int(True, "BAD")
    with pytest.raises(ValueError, match="BAD"):
        loops._int(1, "BAD", hi=0)
    with pytest.raises(ValueError, match="BAD"):
        loops._float(True, "BAD")
    for bad in (float("nan"), float("inf")):
        with pytest.raises(ValueError, match="BAD"):
            loops._float(bad, "BAD")
    assert loops._int(1, "BAD") == 1
    assert loops._float(1.5, "BAD") == 1.5

    with pytest.raises(ValueError, match="RECIPE_MODE_NOT_LOOP"):
        loops._validate_loop_recipe({"mode": "render"})
    with pytest.raises(ValueError, match="LOOP_WITH_FADE"):
        loops._validate_loop_recipe({"mode": "loop", "fade_in": 1,
                                     "fade_out": 0, "safe_pre": 0,
                                     "safe_tail": 0})


def test_safe_artifact_paths(tmp_path):
    p = SimpleNamespace(root=tmp_path, db=_DB(None))
    with pytest.raises(ValueError, match="BAD_ARTIFACT_ID"):
        loops._safe_artifact(p, "short")
    with pytest.raises(ValueError, match="UNKNOWN_ARTIFACT"):
        loops._safe_artifact(p, "x" * 36)
    p.db = _DB(_artifact_row(state="failed"))
    with pytest.raises(ValueError, match="ARTIFACT_NOT_AVAILABLE"):
        loops._safe_artifact(p, "x" * 36)

    outside = _artifact_row(relative_audio_path="../outside.wav")
    p.db = _DB(outside)
    with pytest.raises(ValueError, match="BAD_PATH"):
        loops._safe_artifact(p, "x" * 36)

    p.db = _DB(_artifact_row())
    with pytest.raises(ValueError, match="ARTIFACT_MISSING"):
        loops._safe_artifact(p, "x" * 36)
    audio = tmp_path / "audio.wav"
    sidecar = tmp_path / "audio.wav.provenance.json"
    audio.write_bytes(b"x")
    sidecar.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError, match="SIDECAR_INVALID"):
        loops._safe_artifact(p, "x" * 36)
    sidecar.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="SIDECAR_INVALID"):
        loops._safe_artifact(p, "x" * 36)
    sidecar.write_text(json.dumps({"track": {"sample_rate": 48000,
                                             "channels": 1, "frames": 10}}),
                       encoding="utf-8")
    assert loops._safe_artifact(p, "x" * 36)["frames"] == 10


def test_signal_helpers(monkeypatch):
    with pytest.raises(ValueError, match="SIDECAR_INVALID"):
        loops._read_pcm(Path("x"), 48000, 1, 0)
    with pytest.raises(ValueError, match="BAD_SIGNAL"):
        loops._stationary_windows(np.zeros((10, 0)), 48000, 256)
    assert loops._stationary_windows(np.zeros((10, 1)), 48000, 256) == []
    assert loops._stationary_windows(np.zeros((2048, 1)), 48000, 256) == []

    with pytest.raises(ValueError, match="LOOP_TOO_SHORT"):
        loops._pick_candidate(np.zeros((10, 1)), 48000, 0)
    with pytest.raises(ValueError, match="NO_STATIONARY_REGION"):
        loops._pick_candidate(np.zeros((4096, 1)), 48000, 0)

    y, meta = loops._crossfade(np.arange(10, dtype=float), 2)
    assert len(y) == 8 and meta["output_frames"] == 8
    assert meta["algorithm"] == "power_compensated_v1" and 0.0 <= meta["correlation"] <= 1.0
    same, none = loops._crossfade(np.arange(10, dtype=float), 0)
    assert len(same) == 10 and none["algorithm"] == "none"
    for bad in (1, 5, 6):
        with pytest.raises(ValueError, match="BAD_CROSSFADE"):
            loops._crossfade(np.arange(10, dtype=float), bad)
    with pytest.raises(ValueError, match="LOOP_TOO_SHORT"):
        loops._seam_metrics(np.zeros((1, 1)))


def test_proposal_is_the_steady_stretch_with_a_usable_crossfade():
    """A clip with an attack, four steady seconds and a fade-out: the loop
    region is the steady part, and the crossfade is long enough to hide the
    seam (the earlier proposal was a 50 ms loop)."""
    rate = 48000
    rng = np.random.default_rng(5)
    env = np.concatenate([np.linspace(0.0, 1.0, rate // 2),          # 0.5 s swell
                          np.ones(4 * rate),                          # 4 s steady
                          np.linspace(1.0, 0.0, rate)])               # 1 s fade
    x = (rng.standard_normal(len(env)) * 0.1 * env)[:, None]
    got = loops._pick_candidate(x, rate, 0)
    start, end = got["start_frame"], got["end_frame_exclusive"]
    assert 0.2 * rate <= start <= 0.6 * rate
    assert 4.4 * rate <= end <= 5.0 * rate
    assert (end - start) / rate >= 3.9
    assert got["crossfade_frames"] == rate // 2                       # 1/8 of ~4.3 s, capped at 0.5 s
    assert got["window_rms"] > got["total_rms"]                       # the loud, steady part
    # A requested crossfade is kept; a region too short for it is widened.
    asked = loops._pick_candidate(x, rate, 1200)
    assert asked["crossfade_frames"] == 1200
    short = np.concatenate([np.zeros((rate, 1)), x[rate:rate + 2000], np.zeros((rate, 1))])
    wide = loops._pick_candidate(short, rate, 4000)
    assert wide["end_frame_exclusive"] - wide["start_frame"] >= 2 * 4000 + 1
    # Short steady clip: proposal scales down, never violates 2*L < N.
    tiny = loops._pick_candidate(x[rate:rate + 4800], rate, 0)
    n_tiny = tiny["end_frame_exclusive"] - tiny["start_frame"]
    assert 2 <= tiny["crossfade_frames"] and 2 * tiny["crossfade_frames"] < n_tiny


def test_loop_of_unrelated_material_keeps_its_level_through_the_seam():
    """Noise looped with a linear crossfade dips ~3 dB at the seam once per
    repeat. The power-compensated blend must not."""
    from foley_engine.lib import dsp
    rng = np.random.default_rng(6)
    n, L = 96000, 9600
    x = rng.standard_normal((n, 1)) * 0.1

    def seam_centre_db(y):
        centre = y[len(y) - L // 2 - 1200:len(y) - L // 2 + 1200]
        body = y[:n - 2 * L]
        return 10 * np.log10(np.mean(centre ** 2) / np.mean(body ** 2))

    linear = dsp.loop(x, L)
    assert seam_centre_db(linear) < -2.3                               # the old dip
    r = dsp.seam_correlation(x, L)
    assert r < 0.05
    compensated = dsp.loop(x, L, r)
    assert abs(seam_centre_db(compensated)) < 0.5
    # The wrap is still continuous: last blended sample is the frame before
    # the first output frame of the source.
    assert compensated[-1, 0] == pytest.approx(x[L - 1, 0])
    assert compensated[0, 0] == x[L, 0]
    assert len(compensated) == n - L
    # The same waveform on both sides stays a plain linear blend.
    tone = np.sin(2 * np.pi * 100 * np.arange(n) / 48000)[:, None]    # 480-sample period
    assert dsp.seam_correlation(tone, L) > 0.999
    np.testing.assert_allclose(dsp.loop(tone, L, dsp.seam_correlation(tone, L)),
                               dsp.loop(tone, L), atol=1e-3)
    for bad in (-0.1, 1.5, True, "x"):
        with pytest.raises(ValueError, match="LOOP_CORRELATION"):
            dsp.loop(x, L, bad)
    with pytest.raises(ValueError, match="LOOP_BOUNDS"):
        dsp.seam_correlation(x, 1)
    assert dsp.seam_correlation(np.zeros((100, 1)), 10) == 1.0


def test_propose_paths(monkeypatch):
    with pytest.raises(ValueError, match="BAD_ARTIFACT_ID"):
        loops._propose(None, {}, {"artifact_id": 1})
    monkeypatch.setattr(loops, "_safe_artifact", lambda *a: {
        "path": Path("x"), "rate": 100, "channels": 1, "frames": 10})
    with pytest.raises(ValueError, match="UNSUPPORTED_RATE"):
        loops._propose(None, {}, {"artifact_id": "x"})
    monkeypatch.setattr(loops, "_safe_artifact", lambda *a: {
        "path": Path("x"), "rate": 48000, "channels": 3, "frames": 10})
    with pytest.raises(ValueError, match="UNSUPPORTED_CHANNELS"):
        loops._propose(None, {}, {"artifact_id": "x"})
    monkeypatch.setattr(loops, "_safe_artifact", lambda *a: {
        "path": Path("x"), "rate": 48000, "channels": 1, "frames": 10})
    monkeypatch.setattr(loops, "_read_pcm",
                        lambda *a: np.zeros((10, 1)))
    with pytest.raises(ValueError, match="LOOP_TOO_SHORT"):
        loops._propose(None, {}, {"artifact_id": "x"})

    monkeypatch.setattr(loops, "_read_pcm",
                        lambda *a: np.zeros((4096, 1)))
    monkeypatch.setattr(loops, "_pick_candidate", lambda x, rate, crossfade: {
        "start_frame": 0, "end_frame_exclusive": 10, "rms": 1.0,
        "spectral_variance": 0.0, "crossfade_frames": crossfade})
    with pytest.raises(ValueError, match="BAD_CROSSFADE"):
        loops._propose(None, {}, {"artifact_id": "x",
                                  "crossfade_frames": 1})
    monkeypatch.setattr(loops, "_crossfade", lambda *a: (
        np.zeros((10, 1)), {"output_frames": 11}))
    with pytest.raises(ValueError, match="LOOP_FRAME_MISMATCH"):
        loops._propose(None, {}, {"artifact_id": "x",
                                  "crossfade_frames": 0})


def _render_q(**over):
    q = {"mutation_token": "t", "assignment_id": "a", "track_id": "t",
         "start_frame": 0, "end_frame_exclusive": 10,
         "crossfade_frames": 0, "base_name": "x"}
    q.update(over)
    return q


def test_render_validation_and_fields(monkeypatch, tmp_path):
    with pytest.raises(ValueError, match="BAD_MUTATION_TOKEN"):
        loops._render(None, {}, {})
    with pytest.raises(ValueError, match="BAD_TRACK_CONTEXT"):
        loops._render(None, {}, _render_q(assignment_id=1))
    with pytest.raises(ValueError, match="BAD_BOUNDS"):
        loops._render(None, {}, _render_q(start_frame=10,
                                          end_frame_exclusive=10))
    with pytest.raises(ValueError, match="BAD_BASE_NAME"):
        loops._render(None, {}, _render_q(base_name=""))
    with pytest.raises(ValueError, match="BAD_PREFIX"):
        loops._render(None, {}, _render_q(prefix=1))
    with pytest.raises(ValueError, match="BAD_CANDIDATE_ID"):
        loops._render(None, {}, _render_q(candidate_id=1))
    with pytest.raises(ValueError, match="BAD_BASE_REVISION_ID"):
        loops._render(None, {}, _render_q(base_revision_id=1))
    with pytest.raises(ValueError, match="BAD_EXPECTED_STATE_VERSION"):
        loops._render(None, {}, _render_q(expected_state_version=-1))

    p = SimpleNamespace(root=tmp_path, db=_DB(None))
    with pytest.raises(ValueError, match="UNKNOWN_TRACK"):
        loops._render(p, {}, _render_q())
    p.db = _DB({"sample_rate": 44100, "channel_count": 1,
                "frame_count": 100})
    with pytest.raises(ValueError, match="BAD_BOUNDS"):
        loops._render(p, {}, _render_q(end_frame_exclusive=200))

    captured = []
    monkeypatch.setattr(loops.rendering, "recipe_from_params", lambda r: {
        "mode": "loop", "fade_in": 0, "fade_out": 0, "safe_pre": 0,
        "safe_tail": 0})
    monkeypatch.setattr(loops.cuts, "cut", lambda p, tools, q: captured.append(q)
                        or {"ok": True})
    result = loops._render(
        p, {}, _render_q(prefix="pre", candidate_id="c",
                         base_revision_id="br", expected_state_version=1))
    assert result == {"ok": True}
    assert captured[0]["prefix"] == "pre"
    assert captured[0]["candidate_id"] == "c"
    assert captured[0]["base_revision_id"] == "br"
    assert captured[0]["expected_state_version"] == 1

    p.db = _DB({"sample_rate": 48000, "channel_count": 1,
                "frame_count": 10})
    with pytest.raises(ValueError, match="BAD_CROSSFADE"):
        loops._render(p, {}, _render_q(crossfade_frames=1))


def test_handle_dispatch(monkeypatch):
    with pytest.raises(ValueError, match="UNKNOWN_METHOD"):
        loops.handle(None, {}, "unknown", {})
    with pytest.raises(ValueError, match="BAD_PARAMS"):
        loops.handle(None, {}, "loop.propose", 1)
    monkeypatch.setattr(loops, "METHODS", frozenset({"bogus"}))
    with pytest.raises(ValueError, match="UNKNOWN_METHOD"):
        loops.handle(None, {}, "bogus", {})
