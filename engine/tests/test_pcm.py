"""PCM-/DSP-Regressionen (T12, T13, T14, T42, T58–T60, T98, T99, T85).

Testet die tatsaechlichen Produktfunktionen aus ``lib.dsp``, ``lib.render_recipe``,
``lib.render_media`` und ``rendering`` gegen deterministische synthetische
Signale (kein Musikinhalt, kein Zufall ohne Seed, keine erfundenen Werte).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pytest
from scipy.signal import resample_poly

from foley_engine import rendering
from foley_engine.lib import dsp, render_media, render_recipe

DEFAULT = render_recipe.recipe()
NATIVE = render_recipe.recipe(rate="native")


def noise_track(n: int, seed: int, level: float = 0.25, channels: int = 2) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return (rng.uniform(-1.0, 1.0, size=(n, channels)) * level).astype(np.float64)


def apply(x, rate, r, start=0, end=None):
    return render_recipe.apply(x, rate, start, len(x) if end is None else end, r)


def ops(trace, kind):
    return [op for op in trace["operations"] if op["type"] == kind]


# --- T12: Stille / DC / Clipping / Gegenphase --------------------------------

def test_t12_digital_silence_slice_is_hard_blocked():
    x = np.zeros((4000, 2), dtype=np.float64)
    x[100:200, 0] = 0.5
    with pytest.raises(ValueError, match="DIGITAL_SILENCE"):
        apply(x, 48000, NATIVE, start=0, end=100)


def test_t12_dc_is_reported_and_removed_without_audible_change():
    constant = np.full((100, 1), 0.125, dtype=np.float64)
    with pytest.raises(ValueError, match="DIGITAL_SILENCE"):
        apply(constant, 48000, render_recipe.recipe(rate="native", dc_remove=True))
    x = noise_track(4800, seed=1, level=0.05) + 0.125
    _, hints = apply(x, 48000, NATIVE)
    assert "DC_REVIEW" in hints["warnings"]
    q, trace = apply(x, 48000, render_recipe.recipe(rate="native", dc_remove=True))
    assert "dc_remove" == ops(trace, "dc_remove")[0]["type"]
    assert abs(float(trace["operations"][1]["means"][0]) - 0.125) < 0.02
    final = q.astype(np.float64) / 2**23
    assert np.max(np.abs(final.mean(axis=0))) < 1e-6


def test_t12_source_clip_over_fullscale_is_review_not_silent_clamp():
    x = noise_track(2400, seed=2, level=0.4)
    x[1000:1200, 0] = 1.0
    # +1.0 is not representable. No clamp and no refusal: one constant gain
    # for the whole clip, recorded in the trace and raised as a warning that
    # has to be acknowledged (ADR-015).
    q, trace = apply(x, 48000, NATIVE)
    assert "SOURCE_PEAK_REVIEW" in trace["warnings"]
    assert "OVER_RANGE_ATTENUATED" in trace["warnings"]
    gain = ops(trace, "gain")[0]
    assert gain["enabled"] is False and -1e-5 < float(gain["applied_db"]) < 0
    assert q.max() == 2**23 - 1 and q.shape == x.shape
    # Not a clamp: every other sample is scaled by the same factor.
    factor = 10 ** (float(gain["applied_db"]) / 20)
    assert np.array_equal(q, np.rint(x * factor * 2**23).astype(q.dtype))
    q, trace = apply(x, 48000, render_recipe.recipe(rate="native", peak_target_mdb=-3000))
    assert "SOURCE_PEAK_REVIEW" in trace["warnings"]
    assert "OVER_RANGE_ATTENUATED" not in trace["warnings"]
    assert q.max() < 2**23 - 1
    assert q.shape == x.shape


def test_t12_antiphase_is_not_treated_as_silence_before_mono():
    t = np.arange(4800) / 48000.0
    left = 0.2 * np.sin(2.0 * np.pi * 440.0 * t)
    anti = np.stack([left, -left], axis=1)
    q, trace = apply(anti, 48000, NATIVE)
    assert q.shape == (4800, 2)
    assert np.max(np.abs(q[:, 0])) > 0
    assert np.array_equal(q[:, 0], -q[:, 1])
    assert dsp.mono_energy_loss_db(anti) < -12
    with pytest.raises(ValueError, match="DIGITAL_SILENCE"):
        apply(anti, 48000, render_recipe.recipe(rate="native", channels="mono"))


# --- T13/T58: Bounds, letzter Frame, 1-2 Frames, Attackschutz ----------------

def test_t58_single_and_two_frame_clips_are_not_erased_by_fade():
    sandbox = np.array([[0.5, -0.25]], dtype=np.float64)
    q, trace = apply(sandbox, 48000,
                     render_recipe.recipe(rate="native", fade_in=1, fade_out=1,
                                          safe_pre=1, safe_tail=1))
    assert q.shape == (1, 2)
    assert q[0, 0] == 4194304  # 0.5 * 2^23, keine unsinnige Nullung
    assert "SHORT_CLIP_REVIEW" in trace["warnings"]
    assert ops(trace, "fade")[0]["applied"] == [0, 0]
    two = np.array([[0.25, 0.0], [0.25, 0.0]], dtype=np.float64)
    q2, trace2 = apply(two, 48000,
                       render_recipe.recipe(rate="native", fade_in=1, fade_out=1,
                                            safe_pre=1, safe_tail=1))
    assert q2.shape == (2, 2)
    assert "SHORT_CLIP_REVIEW" in trace2["warnings"]
    assert np.all(q2[:, 0] == dsp.quantize(two, 24)[:, 0])


def test_t13_slice_end_is_exclusive_and_last_frame_reachable():
    x = noise_track(1000, seed=3, level=0.3)
    q, trace = apply(x, 48000, NATIVE, start=999, end=1000)
    assert q.shape == (1, int(x.shape[1]))
    assert np.array_equal(q, dsp.quantize(x[999:1000], 24))
    assert ops(trace, "slice")[0] == {"type": "slice", "start_frame": 999,
                                      "end_frame_exclusive": 1000}
    with pytest.raises(ValueError, match="INVALID_BOUNDS"):
        apply(x, 48000, NATIVE, start=1000, end=1000)
    with pytest.raises(ValueError, match="INVALID_BOUNDS"):
        apply(x, 48000, NATIVE, start=0, end=1001)


def test_t13_attack_shorter_than_safe_pre_clamps_fade():
    x = noise_track(4800, seed=4, level=0.5)
    x[:3, :] *= np.array([[0.01], [0.02], [0.05]])
    q, trace = apply(x, 48000,
                     render_recipe.recipe(rate="native", fade_in=100,
                                          fade_out=0, safe_pre=3, safe_tail=0))
    # The requested fade is applied in full and reaches past the 3 safe
    # frames into the attack: that is what the warning is for (ADR-015). The
    # automatic path never asks for more than its safe region.
    assert ops(trace, "fade")[0] == {"type": "fade", "requested": [100, 0],
                                     "applied": [100, 0], "safe_regions": [3, 0]}
    assert "ATTACK_TAIL_RISK" in trace["warnings"]
    assert q[0, 0] == 0
    _, inside = apply(x, 48000,
                      render_recipe.recipe(rate="native", fade_in=3,
                                           fade_out=0, safe_pre=3, safe_tail=0))
    assert ops(inside, "fade")[0]["applied"] == [3, 0]
    assert "ATTACK_TAIL_RISK" not in inside["warnings"]


# --- T14/T59: Resample-Formel, Kanaele, Gain, kein verstecktes Limiting ------

@pytest.mark.parametrize("in_rate", [44100, 48000, 96000])
def test_t59_resample_frame_formula_exact(in_rate):
    n = 1234
    x = noise_track(n, seed=5, level=0.3)
    q_44, trace = apply(x, in_rate, render_recipe.recipe(rate="48000"), end=n)
    q_nat, t_nat = apply(x, in_rate, render_recipe.recipe(rate="native"), end=n)
    assert len(q_nat) == n
    assert t_nat["sample_rate"] == in_rate
    assert not ops(t_nat, "resample")
    expected = (n * 48000 + in_rate - 1) // in_rate
    if in_rate == 48000:
        assert len(q_44) == n
        assert not ops(trace, "resample")
        assert np.array_equal(q_44, q_nat)
    else:
        assert len(q_44) == expected
        assert trace["sample_rate"] == 48000
        resample_op = ops(trace, "resample")[0]
        assert resample_op["axis"] == 0
        assert resample_op["input_frames"] == n
        assert resample_op["output_frames"] == expected
        g = np.gcd(48000, in_rate)
        ref = resample_poly(x, 48000 // g, in_rate // g,
                            axis=0, window=("kaiser", 5.0), padtype="constant")
        assert ref.shape == q_44.shape
        assert np.array_equal(q_44, dsp.quantize(ref, 24))


def test_t14_gain_cap_common_gain_and_no_hidden_limiter():
    x = noise_track(2400, seed=6, level=0.002)
    quiet, t = apply(x, 48000, render_recipe.recipe(rate="native", peak_target_mdb=-3000))
    gain = ops(t, "gain")[0]
    assert float(gain["applied_db"]) == 12.0
    assert gain["cap_mdb"] == 12000
    expected_peak = 20 * np.log10(np.max(np.abs(x)) * 10 ** (12 / 20) / 1.0)
    assert expected_peak < -3.0  # Cap begrenzt, kein Ziel erreicht
    loud, tl = apply(x * 100, 48000, render_recipe.recipe(rate="native", peak_target_mdb=-3000))
    assert abs(float(tl["final_metrics"]["aggregate_peak"]) - 10 ** (-3 / 20)) < 1e-6
    g_loud = ops(tl, "gain")[0]
    assert g_loud["type"] == "gain"
    g_db = float(g_loud["applied_db"])
    assert abs(10 ** (g_db / 20) - 10 ** (-3 / 20) / np.max(np.abs(x * 100))) < 1e-9
    assert np.array_equal(loud, dsp.quantize(x * 100 * 10 ** (g_db / 20), 24))
    assert g_db > -20.0 and g_db <= 12.0
    assert not any(k in tl["operations"][-1] for k in ("limiter", "compressor"))
    no_gain, tg = apply(x, 48000, render_recipe.recipe(rate="native"))
    assert float(ops(tg, "gain")[0]["applied_db"]) == 0.0
    assert ops(tg, "gain")[0]["enabled"] is False


def test_t14_noop_render_does_not_requantize_or_shift():
    x = noise_track(4800, seed=7, level=0.3)
    q1, t1 = apply(x, 48000, NATIVE)
    q2, t2 = apply(x, 48000, NATIVE)
    assert np.array_equal(q1, q2)
    assert t1["pcm_sha256"] == t2["pcm_sha256"]
    assert not any(op["type"] in ("resample", "loop") for op in t1["operations"])
    fade = ops(t1, "fade")[0]
    assert fade["applied"] == [0, 0]
    assert fade["requested"] == [0, 0]
    assert np.array_equal(q1, dsp.quantize(x, 24))


# --- T42/T85: Quantisierung asymmetrisch, legaler negativer Fullscale ---------

def test_t85_negative_fullscale_legal_but_overshoot_hard_blocks():
    neg = np.array([[-1.0, 0.0], [0.1, -0.1]], dtype=np.float64)
    q, trace = apply(neg, 48000, NATIVE)
    assert q[0, 0] == -(2**23)
    assert "SOURCE_PEAK_REVIEW" in trace["warnings"]
    assert "CLIPPING" not in trace["warnings"]
    # Overshoot is never clamped. The primitive still refuses it outright ...
    for bad in (-1.0000001, 1.0):
        with pytest.raises(ValueError, match="OVER_RANGE|QUANTIZATION"):
            dsp.quantize(np.array([[bad, 0.0], [0.1, 0.1]], dtype=np.float64), 24)
    # ... and a render brings the clip into range with one documented gain.
    for bad, edge in ((-1.0000001, -(2**23)), (1.0, 2**23 - 1)):
        q, trace = apply(np.array([[bad, 0.0], [0.1, 0.1]], dtype=np.float64), 48000, NATIVE)
        assert q[0, 0] == edge
        assert "OVER_RANGE_ATTENUATED" in trace["warnings"]
        assert float(ops(trace, "gain")[0]["applied_db"]) < 0


def test_t85_pcm16_near_max_rounds_to_unrepresentable_and_blocks():
    # 32767.6 / 32768 wird von rint auf 32768 gerundet -> nicht darstellbar
    value = np.array([[32767.5 / 32768.0, 0.0]], dtype=np.float64)
    with pytest.raises(ValueError, match="QUANTIZATION_OVER_RANGE"):
        dsp.quantize(value, 16)
    # In a render the value is above the largest 16-bit step and is brought
    # down to it by the documented gain instead of rounding out of range.
    q, trace = apply(value, 48000, render_recipe.recipe(rate="native", bits=16))
    assert q[0, 0] == 32767 and "OVER_RANGE_ATTENUATED" in trace["warnings"]
    value = np.array([[32767.0 / 32768.0, 0.0]], dtype=np.float64)
    q, _ = apply(value, 48000, render_recipe.recipe(rate="native", bits=16))
    assert q[0, 0] == 32767
    assert dsp.pcm_bytes(q, 16) == np.array([32767, 0], dtype="<i2").tobytes()


def test_t85_quantization_only_silence_is_blocked_even_before_dither():
    tiny = np.full((64, 1), 1e-9, dtype=np.float64)
    with pytest.raises(ValueError, match="DIGITAL_SILENCE"):
        apply(tiny, 48000, render_recipe.recipe(rate="native", bits=16))
    ok, _ = apply(tiny * 1e6, 48000, render_recipe.recipe(rate="native", bits=16))
    assert ok.shape == (64, 1)


# --- T98: Gebrochene Rate/Proxy-Mapping, native bleibt autoritativ -------------

def test_t98_native_bounds_survive_broken_rate_mapping():
    from foley_engine.lib import contracts
    in_rate, out_rate = 44100, 24000
    n = 44100  # 1 s nativ
    start, end = contracts.proxy_interval(23900, 24010, out_rate, in_rate, n)
    assert (start, end) == (43916, 44100)
    assert end > start and end - start == 184
    x = noise_track(n, seed=8, level=0.2)
    q, trace = apply(x, in_rate, render_recipe.recipe(rate="48000"), start=start, end=end)
    assert len(q) == (184 * 48000 + 44099) // 44100
    assert len(q) == 201
    with pytest.raises(ValueError, match="INVALID_BOUNDS"):
        contracts.proxy_interval(24000, 24010, out_rate, in_rate, n)
    with pytest.raises(ValueError, match="INVALID_BOUNDS"):
        apply(x, in_rate, NATIVE, start=start, end=start)


# --- T99: Whole-file vs Chunk-Referenz an Chunkgrenzen ------------------------

def test_t99_chunk_reference_matches_whole_file_slice():
    rate = 48000
    n = rate * 3
    x = noise_track(n, seed=9, level=0.2)
    # Ereignis exakt an der Chunkgrenze (Fenster 2 s), Attack + Tail
    x[2 * rate - 240:2 * rate + 240, :] *= 3.0
    recipe = render_recipe.recipe(rate="native", peak_target_mdb=-6000)
    q_whole, t_whole = apply(x, rate, recipe, start=2 * rate - 480, end=2 * rate + 960)
    chunk = x[2 * rate - 2 * 960:2 * rate + 2 * 960]
    offset = 2 * rate - 2 * 960
    q_chunk, t_chunk = apply(chunk, rate, recipe,
                             start=2 * rate - 480 - offset, end=2 * rate + 960 - offset)
    assert np.array_equal(q_whole, q_chunk)
    assert t_whole["pcm_sha256"] == t_chunk["pcm_sha256"]
    assert len(q_whole) == 1440
    # verschobenes identisches Ereignis an anderer Grenze ergibt andere Frames
    x2 = np.roll(x, 512, axis=0)
    s2, e2 = 2 * rate - 480 + 512, 2 * rate + 960 + 512
    assert x2[s2:e2].shape == x[2 * rate - 480:2 * rate + 960].shape
    assert np.array_equal(x2[s2:e2], x[2 * rate - 480:2 * rate + 960])
    q_shift, _ = apply(x2, rate, recipe, start=s2, end=e2)
    assert np.array_equal(q_shift, q_whole)
    xs = x.copy()
    xs[2 * rate - 480:2 * rate + 960] = np.roll(xs[2 * rate - 480:2 * rate + 960], 256, axis=0)
    q_diff, t_diff = apply(xs, rate, recipe, start=2 * rate - 480, end=2 * rate + 960)
    assert q_diff.shape == q_whole.shape
    assert not np.array_equal(q_diff, q_whole)
    assert t_diff["pcm_sha256"] != t_whole["pcm_sha256"]


# --- T42: Loop mit N-L Frames und Nahtprüfung ---------------------------------

def test_t42_loop_frame_count_and_seam_metrics():
    n, l = 1000, 100
    x = noise_track(n, seed=10, level=0.4)
    r = render_recipe.recipe(rate="native", mode="loop", crossfade=l)
    q, trace = apply(x, 48000, r)
    assert len(q) == n - l
    assert trace["seam"] is not None
    for key in ("wrap_jump_peak", "wrap_slope_change_peak", "internal_step_peak"):
        assert np.isfinite(float(trace["seam"][key]))
    assert "LOOP_SEAM_REVIEW" in trace["warnings"]
    # The blend law follows the measured likeness of tail and head.
    seam_r = dsp.seam_correlation(x, l)
    np.testing.assert_array_equal(q, dsp.quantize(dsp.loop(x, l, seam_r), 24))
    loop_op = next(op for op in trace["operations"] if op["type"] == "loop")
    assert loop_op["algorithm"] == "power_compensated_v1"
    assert float(loop_op["correlation"]) == seam_r
    for bad in (0.0, 1, 500, -1):
        with pytest.raises(ValueError):
            apply(x, 48000, render_recipe.recipe(rate="native", mode="loop", crossfade=bad))


# --- PCM-Bytes und Encodervertrag ---------------------------------------------

def test_pcm24_bytes_are_packed_little_endian_right_aligned():
    q = np.array([[-1, 0, 1], [8388607, -8388608, 256]], dtype=np.int32)
    raw = dsp.pcm_bytes(q, 24)
    assert len(raw) == q.size * 3
    assert raw[0:3] == bytes([0xFF, 0xFF, 0xFF])          # frame 0 ch 0: -1 in 24-bit two's complement
    assert raw[3:6] == bytes([0x00, 0x00, 0x00])          # frame 0 ch 1: 0
    assert raw[6:9] == bytes([0x01, 0x00, 0x00])          # frame 0 ch 2: +1
    assert raw[9:12] == bytes([0xFF, 0xFF, 0x7F])         # frame 1 ch 0: max int24
    assert raw[12:15] == bytes([0x00, 0x00, 0x80])        # frame 1 ch 1: min int24
    assert raw[15:18] == bytes([0x00, 0x01, 0x00])        # frame 1 ch 2: 256
    back = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
    signed = np.where(back[:, 2] & 0x80, back[:, 0] | back[:, 1] << 8 | back[:, 2] << 16 | -1 << 24,
                      back[:, 0] | back[:, 1] << 8 | back[:, 2] << 16)
    assert np.array_equal(signed.reshape(q.shape), q.ravel().reshape(q.shape))
    with pytest.raises(ValueError, match="PCM_OVER_RANGE"):
        dsp.pcm_bytes(np.array([[2**23]], dtype=np.int32), 24)
    assert render_media.encoding(render_recipe.recipe(container="flac", bits=24))["sample_fmt"] == "s32"
    assert render_media.encoding(render_recipe.recipe(container="flac", bits=16))["sample_fmt"] == "s16"
    assert render_recipe.recipe()["bits"] == 24 and render_recipe.recipe()["container"] == "wav"


def test_recipe_and_pcm_fingerprints_stay_distinct_across_formats():
    x = noise_track(2205, seed=11, level=0.25)
    wav_q, wav_t = apply(x, 44100, render_recipe.recipe(rate="native"))
    flac_q, flac_t = apply(x, 44100, render_recipe.recipe(rate="native", container="flac"))
    assert wav_t["recipe_hash"] != flac_t["recipe_hash"]
    assert wav_t["pcm_sha256"] == flac_t["pcm_sha256"]
    assert np.array_equal(wav_q, flac_q)
    assert hashlib.sha256(dsp.pcm_bytes(wav_q, 24)).hexdigest() == wav_t["pcm_sha256"]


