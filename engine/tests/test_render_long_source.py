"""Real (non-mock) tests for cutting from long sources and for the render rules.

Background: a cut used to decode, copy and hash the whole source track and was
refused when the source was longer than 30 s; fades were silently capped at
2 ms / 5 ms; a source above full scale could not be rendered at all; every
clip carried a warning that had to be ticked before it could be accepted.
"""
from __future__ import annotations

import struct
import time
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from foley_engine import batch, rendering, scheduler
from foley_engine.lib import contracts, render_media, render_recipe
from foley_engine.lib.pcm_track import PcmTrack

RATE = 48000


def recipe(**overrides):
    return render_recipe.recipe(**overrides)


def write_float_wav(path: Path, x: np.ndarray, rate: int, *, extensible: bool = False,
                    extra_chunk: bool = False) -> None:
    """IEEE float32 WAV as FFmpeg writes decoded tracks (plain or EXTENSIBLE)."""
    x = np.asarray(x, dtype="<f4")
    ch = x.shape[1]
    data = x.tobytes()
    if extensible:
        guid = struct.pack("<H", 3) + bytes.fromhex("000000001000800000aa00389b71")
        fmt = struct.pack("<HHIIHHHHI", 0xFFFE, ch, rate, rate * ch * 4, ch * 4, 32, 22, 32, 3) + guid
    else:
        fmt = struct.pack("<HHIIHH", 3, ch, rate, rate * ch * 4, ch * 4, 32)
    chunks = b"fmt " + struct.pack("<I", len(fmt)) + fmt
    if extra_chunk:
        chunks += b"LIST" + struct.pack("<I", 5) + b"INFOx" + b"\x00"   # odd size + pad
    chunks += b"data" + struct.pack("<I", len(data)) + data
    path.write_bytes(b"RIFF" + struct.pack("<I", 4 + len(chunks)) + b"WAVE" + chunks)


# ---------------------------------------------------------------------------
# PcmTrack
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("extensible,extra", [(False, False), (True, False), (False, True)])
def test_pcm_track_reads_exact_slices_of_float_wavs(tmp_path, extensible, extra):
    rng = np.random.default_rng(1)
    x = (rng.standard_normal((5000, 2)) * 0.3).astype("<f4")
    path = tmp_path / "t.wav"
    write_float_wav(path, x, 96000, extensible=extensible, extra_chunk=extra)
    track = PcmTrack(path)
    assert (track.rate, track.channels, track.frames, track.shape) == (96000, 2, 5000, (5000, 2))
    assert len(track) == 5000 and track.ndim == 2 and track.codec() == "pcm_f32le"
    np.testing.assert_array_equal(track.read_native(0, 5000), x)
    np.testing.assert_array_equal(track[1234:1300], x[1234:1300].astype(np.float64))
    assert track.read_native(10, 20).dtype == np.float32        # no float64 copy of the source
    assert track.read(10, 20).dtype == np.float64
    np.testing.assert_array_equal(np.asarray(track), x.astype(np.float64))
    assert track[4990:9999].shape == (10, 2) and track[7:7].shape == (0, 2)
    for bad in ((-1, 5), (5, 4), (0, 5001)):
        with pytest.raises(ValueError, match="BOUNDS"):
            track.read(*bad)
    with pytest.raises(TypeError):
        track[0]
    with pytest.raises(TypeError):
        track[::2]


@pytest.mark.parametrize("width", [2, 3])
def test_pcm_track_reads_integer_pcm(tmp_path, width):
    scale = 2 ** (8 * width - 1)
    values = np.array([0, 1, -1, scale - 1, -scale, 1234, -4321], dtype=np.int64)
    path = tmp_path / "i.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(width)
        w.setframerate(44100)
        if width == 2:
            w.writeframes(values.astype("<i2").tobytes())
        else:
            w.writeframes(values.astype("<i4").view(np.uint8).reshape(-1, 4)[:, :3].tobytes())
    track = PcmTrack(path)
    assert track.codec() == f"pcm_s{8 * width}le" and track.frames == len(values)
    np.testing.assert_array_equal(track.read(0, len(values))[:, 0], values / scale)


def test_pcm_track_rejects_what_is_not_pcm_wav(tmp_path):
    path = tmp_path / "x.wav"
    path.write_bytes(b"nope")
    with pytest.raises(ValueError, match="NOT_PCM_WAV"):
        PcmTrack(path)
    path.write_bytes(b"RIFF" + struct.pack("<I", 4) + b"WAVE")
    with pytest.raises(ValueError, match="WAV_STRUCTURE"):
        PcmTrack(path)
    fmt = struct.pack("<HHIIHH", 85, 2, 48000, 0, 0, 16)          # MP3 in WAV
    path.write_bytes(b"RIFF" + struct.pack("<I", 100) + b"WAVE" + b"fmt " + struct.pack("<I", 16)
                     + fmt + b"data" + struct.pack("<I", 4) + b"\x00" * 4)
    with pytest.raises(ValueError, match="UNSUPPORTED_PCM"):
        PcmTrack(path)


# ---------------------------------------------------------------------------
# Cutting from a long source
# ---------------------------------------------------------------------------

def test_cut_from_a_ten_minute_source_matches_the_array_render(tmp_path):
    """Ten minutes of float32 on disk; the cut reads two seconds of it."""
    rng = np.random.default_rng(2)
    rate = 8000                                   # keeps the fixture at 19 MB
    frames = rate * 600
    x = (rng.standard_normal((frames, 1)) * 0.05).astype("<f4")
    x[rate * 500:rate * 500 + rate] += np.float32(0.4) * np.sin(
        2 * np.pi * 440 * np.arange(rate) / rate)[:, None].astype("<f4")
    path = tmp_path / "long.wav"
    write_float_wav(path, x, rate)
    start, end = rate * 499, rate * 501
    r = recipe(rate="native", fade_in=16, fade_out=80, safe_pre=16, safe_tail=80)
    t0 = time.perf_counter()
    q_lazy, trace_lazy = render_recipe.apply(PcmTrack(path), rate, start, end, r)
    lazy_seconds = time.perf_counter() - t0
    q_ref, trace_ref = render_recipe.apply(x.astype(np.float64), rate, start, end, r)
    np.testing.assert_array_equal(q_lazy, q_ref)
    assert trace_lazy == trace_ref
    assert trace_lazy["frames"] == 2 * rate
    assert trace_lazy["operations"][0] == {"type": "slice", "start_frame": start,
                                           "end_frame_exclusive": end}
    assert lazy_seconds < 30                      # generous: the machine may be busy


def test_only_the_cut_is_limited(tmp_path):
    limit = render_recipe.MAX_CLIP_SECONDS
    assert limit == contracts.MAX_CLIP_SECONDS == rendering.MAX_CLIP_SECONDS >= 300
    track = np.full((8000 * (limit + 5), 2), 0.1)
    render_recipe.apply(track, 8000, 0, 8000 * limit, recipe(rate="native"))
    with pytest.raises(ValueError, match="CLIP_TOO_LONG"):
        render_recipe.apply(track, 8000, 0, 8000 * limit + 1, recipe(rate="native"))
    with pytest.raises(ValueError, match="INVALID_BOUNDS"):
        render_recipe.apply(track, 8000, 10, 10, recipe())
    with pytest.raises(ValueError, match="DIGITAL_SILENCE"):
        render_recipe.apply(np.zeros((100, 1)), 8000, 0, 100, recipe())


# ---------------------------------------------------------------------------
# Fades, gain, range
# ---------------------------------------------------------------------------

def fade_op(trace):
    return next(op for op in trace["operations"] if op["type"] == "fade")


def test_requested_fades_are_applied_as_requested():
    x = np.full((RATE, 1), 0.5)
    # Inside the safe regions: applied in full, nothing to warn about.
    q, trace = render_recipe.apply(x, RATE, 0, RATE, recipe(
        fade_in=96, fade_out=480, safe_pre=240, safe_tail=1440))
    assert fade_op(trace)["applied"] == [96, 480]
    assert "ATTACK_TAIL_RISK" not in trace["warnings"]
    assert q[0, 0] == 0 and q[-1, 0] == 0 and q[RATE // 2, 0] == 2 ** 22
    assert 0 < q[48, 0] < q[94, 0] < 2 ** 22 and 0 < q[-100, 0] < 2 ** 22

    # Longer than the old 2 ms / 5 ms caps and beyond the safe region: still
    # applied in full (the user asked for it), with a note to listen.
    q2, trace2 = render_recipe.apply(x, RATE, 0, RATE, recipe(
        fade_in=4800, fade_out=9600, safe_pre=0, safe_tail=0))
    assert fade_op(trace2)["applied"] == [4800, 9600]
    assert "ATTACK_TAIL_RISK" in trace2["warnings"]
    assert q2[2400, 0] == pytest.approx(2 ** 22 * 2400 / 4799, abs=2)
    assert q2[-4800, 0] == pytest.approx(2 ** 22 * 4799 / 9599, abs=2)

    # Fades that do not fit the clip are dropped and reported.
    _, trace3 = render_recipe.apply(np.full((50, 1), 0.5), RATE, 0, 50, recipe(
        fade_in=30, fade_out=30, safe_pre=30, safe_tail=30))
    assert fade_op(trace3)["applied"] == [0, 0] and "ATTACK_TAIL_RISK" in trace3["warnings"]


def gain_db(trace):
    return float(next(op for op in trace["operations"] if op["type"] == "gain")["applied_db"])


def test_source_above_full_scale_is_attenuated_not_refused():
    rng = np.random.default_rng(3)
    hot = np.clip(rng.standard_normal((4000, 2)) * 0.8, -1.2, 1.2)
    hot[100, 0] = 1.4                                           # float/lossy source over 0 dBFS
    q, trace = render_recipe.apply(hot, RATE, 0, 4000, recipe())
    assert "OVER_RANGE_ATTENUATED" in trace["warnings"]
    assert int(np.max(q)) == 2 ** 23 - 1 and int(np.min(q)) >= -2 ** 23
    assert gain_db(trace) == pytest.approx(-20 * np.log10(1.4 / ((2 ** 23 - 1) / 2 ** 23)), abs=1e-6)
    # Relative levels are untouched: one gain for the whole clip.
    np.testing.assert_allclose(q[:, 1] / 2 ** 23, hot[:, 1] * 10 ** (gain_db(trace) / 20), atol=1e-6)


def test_resampling_overshoot_no_longer_fails_the_render():
    t = np.arange(44100) / 44100
    square = np.sign(np.sin(2 * np.pi * 997 * t))[:, None] * 0.999
    q, trace = render_recipe.apply(square, 44100, 0, 44100, recipe())     # -> 48 kHz
    assert trace["sample_rate"] == 48000 and "OVER_RANGE_ATTENUATED" in trace["warnings"]
    assert int(np.max(np.abs(q))) <= 2 ** 23


def test_source_touching_negative_full_scale_stays_bit_exact():
    x = np.zeros((10, 1))
    x[3] = -1.0
    x[5] = 0.5
    q, trace = render_recipe.apply(x, RATE, 0, 10, recipe(bits=16))
    assert "OVER_RANGE_ATTENUATED" not in trace["warnings"] and gain_db(trace) == 0.0
    assert q[3, 0] == -32768 and q[5, 0] == 16384


def test_peak_target_that_cannot_be_reached_is_reported():
    quiet = np.full((1000, 1), 0.001)                            # -60 dBFS
    _, trace = render_recipe.apply(quiet, RATE, 0, 1000, recipe(peak_target_mdb=-3000))
    assert gain_db(trace) == 12.0 and "GAIN_LIMITED" in trace["warnings"]
    loud = np.full((1000, 1), 0.25)                              # -12 dBFS
    q, trace2 = render_recipe.apply(loud, RATE, 0, 1000, recipe(peak_target_mdb=-3000))
    assert "GAIN_LIMITED" not in trace2["warnings"]
    assert 20 * np.log10(np.max(np.abs(q)) / 2 ** 23) == pytest.approx(-3.0, abs=0.01)


# ---------------------------------------------------------------------------
# Warnings, names, files
# ---------------------------------------------------------------------------

def tone(frames=RATE, amp=0.5):
    return (amp * np.sin(2 * np.pi * 440 * np.arange(frames) / RATE))[:, None]


def test_notice_that_is_on_every_render_is_not_an_acceptance_warning():
    _, trace = render_recipe.apply(tone(), RATE, 0, RATE, recipe())
    assert trace["warnings"] == ["SEMANTIC_QUALITY_NOT_CHECKED"]      # stays in the receipt
    assert rendering.render_warnings(trace) == []                      # nothing to tick
    # ... but the render still has its QC record, so the clip can be accepted.
    assert rendering.render_qc(trace) == [("SEMANTIC_QUALITY_NOT_CHECKED", "not_checked")]
    assert rendering.render_qc({"warnings": []}) == [("RENDER_VERIFIED", "info")]
    assert rendering.render_qc({"warnings": ["DC_REVIEW", "SEMANTIC_QUALITY_NOT_CHECKED", "DC_REVIEW"]}) == [
        ("DC_REVIEW", "review"), ("SEMANTIC_QUALITY_NOT_CHECKED", "not_checked")]
    mixed = {"warnings": ["DC_REVIEW", "SEMANTIC_QUALITY_NOT_CHECKED", "DC_REVIEW", "", 3,
                          "ATTACK_TAIL_RISK"]}
    assert rendering.render_warnings(mixed) == ["DC_REVIEW", "ATTACK_TAIL_RISK"]
    assert rendering.render_warnings(None) == []


def test_automatic_cuts_get_short_fades_inside_their_safe_regions():
    clean = batch._auto_recipe({"safe_pre": 240, "safe_tail": 1440}, 48000, 48000)
    assert clean == {"container": "wav", "fade_in": 96, "fade_out": 240,
                     "safe_pre": 240, "safe_tail": 1440}
    r = rendering.recipe_from_params(clean)
    _, trace = render_recipe.apply(tone(), 48000, 0, 48000, r)
    assert rendering.render_warnings(trace) == []
    # Cut inside sound (file edge, overlapping events): fade still applied, flagged.
    forced = batch._auto_recipe({"safe_pre": 0, "safe_tail": 0}, 48000, 48000)
    _, trace2 = render_recipe.apply(tone(), 48000, 0, 48000,
                                    rendering.recipe_from_params(forced))
    assert rendering.render_warnings(trace2) == ["ATTACK_TAIL_RISK"]
    # Safe regions are native frames; the recipe counts output (48 kHz) frames.
    assert batch._auto_recipe({"safe_pre": 110, "safe_tail": 441}, 44100, 44100)["safe_pre"] == 119
    # Very short clip: fades shrink instead of being refused by the recipe.
    tiny = batch._auto_recipe({"safe_pre": 5, "safe_tail": 5}, 48000, 200)
    assert tiny["fade_in"] + tiny["fade_out"] < 200 and tiny["fade_in"] > 0
    assert batch._auto_recipe({"safe_pre": "x", "safe_tail": None}, 48000, 48000)["safe_pre"] == 0
    rendering.recipe_from_params(tiny)


def test_safe_token_never_fails_on_real_file_names():
    for raw, expected in [("normal_name.mkv", "normal_name"), ("take..2.wav", "take_2"),
                          ("T\u00fcr: zu?", "tuer_zu"), ("Holzt\u00fcr zu.wav", "holztuer_zu"),
                          ("a/b\\c.mov", "a_b_c"), ("CON.wav", "x_con"),
                          ("\u30c9\u30a2.wav", "fallback"), ("...", "fallback"), ("?:*", "fallback"),
                          ("", "fallback"), (None, "fallback"), (12, "fallback")]:
        assert contracts.safe_token(raw, "fallback") == expected, raw
    with pytest.raises(ValueError):
        contracts.normalize_token("take..2.wav")       # the strict one still refuses


def test_stable_sha256_is_cached_by_identity_and_notices_changes(tmp_path, monkeypatch):
    path = tmp_path / "track.wav"
    path.write_bytes(b"a" * 4096)
    calls = []
    real = contracts.sha256_file
    monkeypatch.setattr(contracts, "sha256_file", lambda p: calls.append(1) or real(p))
    first = contracts.stable_sha256(path)
    assert contracts.stable_sha256(path) == first == real(path)
    assert len(calls) == 1                              # second call came from the cache
    time.sleep(0.05)
    path.write_bytes(b"b" * 4096)                       # same size, new content
    assert contracts.stable_sha256(path) == real(path) != first
    assert len(calls) == 2


def test_odd_sized_wav_gets_its_riff_pad_byte(tmp_path):
    raw = bytes(range(9))                               # 3 frames of 24-bit mono: odd size
    path = tmp_path / "odd.wav"
    render_media.encode("unused", path, {"container": "wav", "bits": 24},
                        {"channels": 1, "sample_rate": 48000, "frames": 3}, raw)
    blob = path.read_bytes()
    assert len(blob) % 2 == 0
    assert struct.unpack("<I", blob[4:8])[0] == len(blob) - 8
    data_at = blob.index(b"data")
    assert struct.unpack("<I", blob[data_at + 4:data_at + 8])[0] == 9
    assert blob[data_at + 8:data_at + 17] == raw and blob[-1] == 0
    with wave.open(str(path), "rb") as w:
        assert w.getnframes() == 3 and w.readframes(3) == raw
    even = tmp_path / "even.wav"
    render_media.encode("unused", even, {"container": "wav", "bits": 16},
                        {"channels": 1, "sample_rate": 48000, "frames": 2}, b"\x01\x02\x03\x04")
    assert len(even.read_bytes()) == 44 + 4


# ---------------------------------------------------------------------------
# Admission: no silent starvation
# ---------------------------------------------------------------------------

def test_admission_gives_up_instead_of_waiting_forever(monkeypatch):
    rt = batch._BatchRuntime()
    never = scheduler.Admission(False, "RAM_BUDGET_EXCEEDED", wait="never")
    assert batch._admission_gives_up(rt, "item", never) is True
    assert rt.admission_blocked["item"] == "RAM_BUDGET_EXCEEDED"

    busy = scheduler.Admission(False, "CPU_BUSY", wait="busy")
    assert batch._admission_gives_up(rt, "a", busy) is False
    assert "a" not in rt.starved_since

    clock = [1000.0]
    monkeypatch.setattr(batch.time, "monotonic", lambda: clock[0])
    starved = scheduler.Admission(False, "RAM_LOW", wait="starved")
    assert batch._admission_gives_up(rt, "b", starved) is False
    clock[0] += batch.ADMISSION_STARVATION_SECONDS - 1
    assert batch._admission_gives_up(rt, "b", starved) is False
    assert batch._admission_gives_up(rt, "b", busy) is False          # our own job: timer resets
    assert batch._admission_gives_up(rt, "b", starved) is False
    clock[0] += batch.ADMISSION_STARVATION_SECONDS
    assert batch._admission_gives_up(rt, "b", starved) is True
    assert rt.admission_blocked["b"] == "RAM_LOW" and "b" not in rt.starved_since
    # Older call sites and test doubles without the field keep the old "wait".
    assert batch._admission_gives_up(rt, "c", SimpleNamespace(ok=False)) is False


def test_tool_timeout_is_a_retryable_render_error():
    import subprocess
    assert batch._cut_error_code(subprocess.TimeoutExpired("ffprobe", 30)) == "TOOL_TIMEOUT"
    assert batch._cut_error_code(ValueError("CLIP_TOO_LONG")) == "CLIP_TOO_LONG"
    assert batch._cut_error_code(RuntimeError("something odd happened")) == "RENDER_FAILED"
    assert "TOOL_TIMEOUT" in batch._RENDER_TRANSIENT and "CLIP_TOO_LONG" not in batch._RENDER_TRANSIENT


# ---------------------------------------------------------------------------
# Wellenform: ein Lesezugriff je Block, nicht je Bildspalte
# ---------------------------------------------------------------------------

def _wav16(path: Path, data: np.ndarray, rate: int = 48000) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(data.shape[1])
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(data.astype("<i2").tobytes())


def test_waveform_reads_a_lazy_track_in_blocks_not_per_column(tmp_path, monkeypatch):
    """4096 Spalten einer Ansicht kosteten 4096-mal Datei oeffnen: Sekunden je Bild."""
    from foley_engine.lib import waveform

    rng = np.random.default_rng(11)
    data = rng.integers(-30000, 30000, (60000, 2))
    path = tmp_path / "take.wav"
    _wav16(path, data)
    track = PcmTrack(path)
    monkeypatch.setattr(waveform, "BLOCK_FRAMES", 8192)
    reads = []
    original = PcmTrack.read_native
    monkeypatch.setattr(PcmTrack, "read_native",
                        lambda self, *a, **k: reads.append(a) or original(self, *a, **k))

    start, end, bins = 1234, 58765, 4096
    out = waveform.peaks(track, start, end, bins)

    assert len(reads) <= (end - start) // 8192 + 1
    assert len(out) == bins
    assert out[0]["start_frame"] == start and out[-1]["end_frame_exclusive"] == end
    scaled = data / 32768.0
    for b in (out[0], out[1], out[777], out[2048], out[-1]):
        lo, hi = b["start_frame"], b["end_frame_exclusive"]
        assert hi > lo
        assert b["min"] == pytest.approx(scaled[lo:hi].min(axis=0).tolist(), abs=1e-7)
        assert b["max"] == pytest.approx(scaled[lo:hi].max(axis=0).tolist(), abs=1e-7)
    # Spalten schliessen lueckenlos aneinander.
    assert all(a["end_frame_exclusive"] == b["start_frame"] for a, b in zip(out, out[1:]))


def test_waveform_column_wider_than_a_block_keeps_its_extremes(tmp_path, monkeypatch):
    from foley_engine.lib import waveform

    data = np.zeros((50000, 1), dtype=np.int64)
    data[100] = 20000       # im ersten Block der Spalte
    data[40000] = -25000    # viele Bloecke spaeter, dieselbe Spalte
    path = tmp_path / "spike.wav"
    _wav16(path, data)
    monkeypatch.setattr(waveform, "BLOCK_FRAMES", 4096)
    out = waveform.peaks(PcmTrack(path), 0, 50000, 1)
    assert out == [{"start_frame": 0, "end_frame_exclusive": 50000,
                    "min": [pytest.approx(-25000 / 32768)], "max": [pytest.approx(20000 / 32768)]}]
