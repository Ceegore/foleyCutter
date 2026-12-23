"""Ground-truth tests for the event detector (``lib.segment``, segment_v2).

Each test builds a recording whose events are known exactly and checks what a
foley editor needs from the result: one clip per sound, nothing cut off,
nothing invented. The scenes are deliberately the cases the previous detector
got wrong (measured, not assumed): heel-and-toe footsteps split in two,
sustained sounds chopped after one second, ringing tails cut while audible, a
clip of room noise at the start of every file.

No mocks: the real ``analyze`` runs on real arrays.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from foley_engine.lib import segment

RATE = 48000
ENGINE = Path(__file__).resolve().parents[1]


def db_to_lin(db: float) -> float:
    return 10 ** (db / 20)


def hit(rng, tau_ms: float, peak_db: float, rate: int = RATE) -> np.ndarray:
    """Noise burst with a 1 ms attack and an exponential decay to -60 dB."""
    n = int(rate * tau_ms / 1000 * np.log(1000))
    t = np.arange(n) / rate
    env = np.exp(-t / (tau_ms / 1000))
    a = max(1, rate // 1000)
    env[:a] *= np.linspace(0, 1, a)
    y = rng.standard_normal(n) * env
    return y / np.max(np.abs(y)) * db_to_lin(peak_db)


def sustained(rng, seconds: float, peak_db: float, rate: int = RATE) -> np.ndarray:
    """Rustle-like sound: noise with slow level movement, soft start and end."""
    n = int(rate * seconds)
    t = np.arange(n) / rate
    env = 0.55 + 0.45 * np.sin(2 * np.pi * 1.3 * t) ** 2
    a, r = int(rate * 0.03), int(rate * 0.15)
    env[:a] *= np.linspace(0, 1, a)
    env[-r:] *= np.linspace(1, 0, r)
    y = rng.standard_normal(n) * env
    return y / np.max(np.abs(y)) * db_to_lin(peak_db)


class Take:
    """A synthetic take: room noise plus events at known positions."""

    def __init__(self, seconds: float, noise_db: float = -65.0, seed: int = 1,
                 rate: int = RATE, channels: int = 1):
        self.rate = rate
        self.rng = np.random.default_rng(seed)
        self.n = int(rate * seconds)
        self.x = np.zeros(self.n)
        self.noise_db = noise_db
        self.channels = channels
        self.events: list[tuple[int, int]] = []     # (onset, audible end) in frames

    def add(self, at_s: float, sig: np.ndarray) -> None:
        at = int(at_s * self.rate)
        sig = sig[: self.n - at]
        self.x[at:at + len(sig)] += sig
        floor = max(db_to_lin(self.noise_db) * 2, np.max(np.abs(sig)) * db_to_lin(-40))
        w = max(1, self.rate // 200)
        level = np.sqrt(np.convolve(sig ** 2, np.ones(w) / w, mode="same"))
        above = np.flatnonzero(level > floor)
        self.events.append((at, at + int(above[-1]) + 1))

    def audio(self) -> np.ndarray:
        out = []
        for _ in range(self.channels):
            noise = self.rng.standard_normal(self.n) * db_to_lin(self.noise_db) \
                if self.noise_db > -200 else 0.0
            out.append(self.x + noise)
        return np.stack(out, axis=1).astype(np.float32)


def clips(events: list[dict]) -> list[dict]:
    markers = {"SILENCE", "NO_VALID_EVENTS", "NO_EVENTS", "EMPTY_SIGNAL"}
    return [e for e in events if not markers & set(e["flags"])]


def assert_one_clip_per_event(take: Take, found: list[dict], *, lead_ms: float = 12.0) -> None:
    assert len(found) == len(take.events), \
        f"{len(found)} clips for {len(take.events)} events: " \
        f"{[(c['start_frame'], c['end_frame']) for c in found]}"
    for (onset, end), clip in zip(take.events, found):
        lead = (onset - clip["start_frame"]) / take.rate * 1000
        assert -1.0 <= lead <= lead_ms, f"start {lead:.1f} ms before the onset"
        assert clip["end_frame"] >= end, \
            f"tail cut {(end - clip['end_frame']) / take.rate * 1000:.0f} ms before it is inaudible"
    for a, b in zip(found[:-1], found[1:]):
        assert a["end_frame"] <= b["start_frame"], "clips overlap"


# ---------------------------------------------------------------------------
# One clip per sound
# ---------------------------------------------------------------------------

def test_isolated_hits_one_clip_each_with_tight_start():
    take = Take(8.0, noise_db=-70, seed=11, channels=2)
    for i in range(6):
        take.add(0.6 + i * 1.2, hit(take.rng, 50, -6 - i))
    found = clips(segment.analyze(take.audio(), RATE))
    assert_one_clip_per_event(take, found)
    for clip in found:
        assert clip["flags"] == ["REFERENCE_UNCALIBRATED"]
        assert clip["safe_pre"] > 0 and clip["safe_tail"] > 0
        assert clip["segment_version"] == "segment_v2"


def test_no_clip_of_room_noise_at_the_start_of_the_file():
    """v1 turned the first frames of every file into an 'event'."""
    take = Take(4.0, noise_db=-55, seed=12)
    take.add(2.0, hit(take.rng, 60, -8))
    found = clips(segment.analyze(take.audio(), RATE))
    assert len(found) == 1
    assert found[0]["start_frame"] > RATE          # nowhere near frame 0


def test_heel_and_toe_stay_one_footstep():
    take = Take(8.0, noise_db=-58, seed=13)
    for i in range(10):
        heel, toe = hit(take.rng, 25, -8), hit(take.rng, 30, -12)
        gap = int(RATE * 0.13)
        step = np.zeros(gap + len(toe))
        step[:len(heel)] += heel
        step[gap:] += toe
        take.add(0.5 + i * 0.7, step)
    found = clips(segment.analyze(take.audio(), RATE))
    assert_one_clip_per_event(take, found)


def test_sustained_sound_is_not_chopped():
    """v1 cut every sound one second after its onset, mid-signal."""
    take = Take(14.0, noise_db=-65, seed=14)
    for i in range(3):
        take.add(1.0 + i * 4.2, sustained(take.rng, 2.6, -12))
    found = clips(segment.analyze(take.audio(), RATE))
    assert_one_clip_per_event(take, found, lead_ms=40.0)
    for clip in found:
        assert (clip["end_frame"] - clip["start_frame"]) / RATE > 2.5


def test_ringing_tail_is_kept_until_it_is_gone():
    take = Take(14.0, noise_db=-70, seed=15)
    for i in range(4):
        take.add(0.8 + i * 3.2, hit(take.rng, 320, -6))
    found = clips(segment.analyze(take.audio(), RATE))
    assert_one_clip_per_event(take, found)


def test_steady_long_sound_stays_one_clip():
    take = Take(10.0, noise_db=-64, seed=16)
    n = 6 * RATE
    env = np.ones(n)
    env[:4800] = np.linspace(0, 1, 4800)
    env[-9600:] = np.linspace(1, 0, 9600)
    take.add(2.0, take.rng.standard_normal(n) * env * db_to_lin(-26))
    found = clips(segment.analyze(take.audio(), RATE))
    assert len(found) == 1
    assert (found[0]["end_frame"] - found[0]["start_frame"]) / RATE > 5.8


def test_phrase_of_short_bursts_is_one_clip():
    take = Take(12.0, noise_db=-62, seed=17)
    for i in range(4):
        phrase = np.zeros(int(RATE * 1.5))
        for k in range(6):
            burst = sustained(take.rng, 0.15, -10)
            a = int(k * 0.23 * RATE)
            phrase[a:a + len(burst)] += burst[: len(phrase) - a]
        take.add(0.8 + i * 2.6, phrase)
    found = clips(segment.analyze(take.audio(), RATE))
    assert len(found) == 4


# ---------------------------------------------------------------------------
# Difficult rooms and sources
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("noise_db,peak_db", [(-38, -8), (-80, -42), (-70, -3)])
def test_noisy_quiet_and_loud_recordings(noise_db, peak_db):
    take = Take(9.0, noise_db=noise_db, seed=18)
    for i in range(6):
        take.add(0.8 + i * 1.3, hit(take.rng, 60, peak_db))
    found = clips(segment.analyze(take.audio(), RATE))
    assert len(found) == 6
    for (onset, _), clip in zip(take.events, found):
        assert clip["start_frame"] <= onset < clip["end_frame"]


def test_loud_and_soft_events_in_one_take():
    take = Take(10.0, noise_db=-68, seed=19)
    for i, level in enumerate([-3, -30, -6, -34, -10, -28]):
        take.add(0.8 + i * 1.5, hit(take.rng, 70, level))
    assert_one_clip_per_event(take, clips(segment.analyze(take.audio(), RATE)))


def test_dc_offset_does_not_hide_events():
    take = Take(8.0, noise_db=-68, seed=20)
    for i in range(6):
        take.add(0.7 + i * 1.2, hit(take.rng, 50, -12 - 3 * i))
    audio = take.audio() + np.float32(0.02)
    found = clips(segment.analyze(audio, RATE))
    assert_one_clip_per_event(take, found)
    assert "SOURCE_START_BOUNDARY" not in found[0]["flags"]


def test_events_after_the_room_gets_louder_are_still_separate():
    """A fridge starts half-way: the raised bed must not swallow what follows."""
    rng = np.random.default_rng(21)
    n = 16 * RATE
    x = np.concatenate([rng.standard_normal(n // 2) * db_to_lin(-62),
                        rng.standard_normal(n // 2) * db_to_lin(-47)])
    onsets = [1.0 + i * 1.5 for i in range(10)]
    for at in onsets:
        s = hit(rng, 60, -6)
        a = int(at * RATE)
        x[a:a + len(s)] += s
    found = clips(segment.analyze(x[:, None].astype(np.float32), RATE))
    for at in onsets:
        holders = [c for c in found if c["start_frame"] <= at * RATE < c["end_frame"]]
        assert len(holders) == 1, f"event at {at}s is in {len(holders)} clips"
        assert (holders[0]["end_frame"] - holders[0]["start_frame"]) / RATE < 1.2
    assert len(found) <= len(onsets) + 1           # at most the step itself extra


def test_digital_silence_between_sections_does_not_create_events():
    rng = np.random.default_rng(22)
    n = 14 * RATE
    x = np.zeros(n)
    for a, b in ((1.0, 5.0), (8.0, 13.0)):
        x[int(a * RATE):int(b * RATE)] = rng.standard_normal(int((b - a) * RATE)) * db_to_lin(-52)
    onsets = (2.0, 3.5, 9.0, 10.5, 12.0)
    for at in onsets:
        s = hit(rng, 60, -8)
        x[int(at * RATE):int(at * RATE) + len(s)] += s
    found = clips(segment.analyze(x[:, None].astype(np.float32), RATE))
    assert len(found) == len(onsets)


@pytest.mark.parametrize("rate", [22050, 44100, 96000])
def test_other_sample_rates(rate):
    take = Take(6.0, noise_db=-70, seed=23, rate=rate)
    for i in range(4):
        take.add(0.7 + i * 1.3, hit(take.rng, 50, -6, rate))
    found = clips(segment.analyze(take.audio(), rate))
    assert_one_clip_per_event(take, found)


# ---------------------------------------------------------------------------
# Boundaries, overlap, profiles
# ---------------------------------------------------------------------------

def test_sound_running_at_file_start_and_end_is_flagged():
    take = Take(4.0, noise_db=-70, seed=24)
    take.add(0.0, hit(take.rng, 60, -6))
    take.add(1.5, hit(take.rng, 60, -6))
    take.add(3.9, sustained(take.rng, 0.5, -10))      # still sounding at the end
    found = clips(segment.analyze(take.audio(), RATE))
    assert len(found) == 3
    assert "SOURCE_START_BOUNDARY" in found[0]["flags"]
    assert found[0]["start_frame"] == 0 and found[0]["safe_pre"] == 0
    assert found[1]["flags"] == ["REFERENCE_UNCALIBRATED"]
    assert "SOURCE_END_BOUNDARY" in found[2]["flags"]
    assert found[2]["end_frame"] == take.n and found[2]["safe_tail"] == 0


def test_overlapping_hits_split_just_before_each_attack_and_say_so():
    take = Take(6.0, noise_db=-65, seed=25)
    onsets = [0.6 + i * 0.35 for i in range(8)]
    for at in onsets:
        take.add(at, hit(take.rng, 150, -6))
    found = clips(segment.analyze(take.audio(), RATE))
    assert len(found) == 8
    for at, clip in zip(onsets, found):
        lead = (at * RATE - clip["start_frame"]) / RATE * 1000
        assert -1.0 <= lead <= 12.0
    for clip in found[1:]:
        assert "POSSIBLE_OVERLAP" in clip["flags"] and "BOUNDARY_UNCERTAIN" in clip["flags"]
        assert clip["safe_pre"] == 0                 # the cut is inside sound
    for a, b in zip(found[:-1], found[1:]):
        assert a["end_frame"] == b["start_frame"]


def test_a_ring_followed_closely_by_another_event_is_two_clips():
    take = Take(6.0, noise_db=-75, seed=26)
    take.add(0.8, hit(take.rng, 300, -4))
    take.add(2.2, hit(take.rng, 40, -18))
    found = clips(segment.analyze(take.audio(), RATE))
    assert len(found) == 2
    assert found[0]["end_frame"] <= found[1]["start_frame"]


def test_profiles_decide_what_counts_as_one_gesture():
    take = Take(5.0, noise_db=-68, seed=27)
    for i in range(12):
        take.add(0.5 + i * 0.3, hit(take.rng, 12, -8))   # taps 300 ms apart
    audio = take.audio()
    assert len(clips(segment.analyze(audio, RATE, "impulse"))) == 12
    assert len(clips(segment.analyze(audio, RATE, "event"))) == 1


def test_event_weaker_than_the_gate_is_not_invented():
    """An event 6 dB above the room is below the opening level by design."""
    rng = np.random.default_rng(28)
    n = 6 * RATE
    x = rng.standard_normal(n) * db_to_lin(-45)
    e = rng.standard_normal(RATE // 2)
    x[2 * RATE:2 * RATE + len(e)] += e / np.sqrt(np.mean(e ** 2)) * db_to_lin(-45 + 6)
    result = segment.analyze(x[:, None].astype(np.float32), RATE)
    assert clips(result) == []
    assert result[0]["diagnostics"]["reason"] == "STEADY_SOURCE"     # a -45 dBFS room is loud


# ---------------------------------------------------------------------------
# Markers, validation, determinism
# ---------------------------------------------------------------------------

def test_markers_for_silence_noise_and_empty_input():
    silence = segment.analyze(np.zeros((RATE, 2), dtype=np.float32), RATE)
    assert [e["flags"] for e in silence] == [["SILENCE"]]
    rng = np.random.default_rng(29)
    noise = segment.analyze((rng.standard_normal((3 * RATE, 1)) * db_to_lin(-60)).astype(np.float32), RATE)
    assert "NO_VALID_EVENTS" in noise[0]["flags"] and len(noise) == 1
    empty = segment.analyze(np.zeros((0, 1)), RATE)
    assert "EMPTY_SIGNAL" in empty[0]["flags"]


def test_steady_source_is_reported_not_guessed():
    """Nothing stands out: no clip is invented, but the reason says whether the
    source is loud and steady (a texture) or just a quiet room."""
    rng = np.random.default_rng(30)
    loud = (rng.standard_normal((4 * RATE, 1)) * db_to_lin(-30)).astype(np.float32)
    result = segment.analyze(loud, RATE)
    assert clips(result) == [] and result[0]["diagnostics"]["reason"] == "STEADY_SOURCE"
    quiet = (rng.standard_normal((4 * RATE, 1)) * db_to_lin(-62)).astype(np.float32)
    assert segment.analyze(quiet, RATE)[0]["diagnostics"]["reason"] == "ONLY_BACKGROUND"
    # The texture profile is the tool for the loud steady one.
    regions = segment.analyze(loud, RATE, "texture")
    assert "TEXTURE_REGION" in regions[0]["flags"]


def test_invalid_input_is_rejected_with_codes():
    x = np.zeros((100, 1))
    with pytest.raises(ValueError, match="UNSUPPORTED_PROFILE"):
        segment.analyze(x, RATE, "speech")
    for rate in (7999, 192001, 48000.0, True):
        with pytest.raises(ValueError, match="UNSUPPORTED_RATE"):
            segment.analyze(x, rate)
    with pytest.raises(ValueError, match="INVALID_SIGNAL"):
        segment.analyze(np.zeros(100), RATE)
    bad = np.ones((100, 1))
    bad[50] = np.nan
    with pytest.raises(ValueError, match="INVALID_SIGNAL"):
        segment.analyze(bad, RATE)


def test_same_input_gives_identical_output():
    take = Take(6.0, noise_db=-66, seed=31, channels=2)
    for i in range(4):
        take.add(0.6 + i * 1.3, hit(take.rng, 80, -9))
    audio = take.audio()
    assert segment.analyze(audio, RATE) == segment.analyze(audio.copy(), RATE)


def test_long_float32_source_is_streamed_and_complete():
    """Six minutes with an event every 4 s; the source stays float32."""
    rng = np.random.default_rng(32)
    n = 360 * RATE
    x = (rng.standard_normal(n) * db_to_lin(-66)).astype(np.float32)
    onsets = list(range(2, 358, 4))
    burst = hit(rng, 60, -8).astype(np.float32)
    for at in onsets:
        x[at * RATE:at * RATE + len(burst)] += burst
    found = clips(segment.analyze(x[:, None], RATE))
    assert len(found) == len(onsets)
    assert all(c["start_frame"] <= at * RATE < c["end_frame"] for at, c in zip(onsets, found))


def test_event_longer_than_the_render_limit_is_truncated_and_flagged(monkeypatch):
    monkeypatch.setattr(segment, "MAX_CLIP_SECONDS", 2)
    take = Take(8.0, noise_db=-66, seed=33)
    take.add(1.0, sustained(take.rng, 5.0, -12))
    found = clips(segment.analyze(take.audio(), RATE))
    assert len(found) == 1
    assert found[0]["end_frame"] - found[0]["start_frame"] == 2 * RATE
    assert {"EVENT_TRUNCATED", "ATTACK_TAIL_RISK"} <= set(found[0]["flags"])
    assert found[0]["safe_tail"] == 0


# ---------------------------------------------------------------------------
# Texture profile and compatibility wrapper
# ---------------------------------------------------------------------------

def test_texture_profile_finds_the_stationary_stretch():
    rng = np.random.default_rng(34)
    x = np.zeros(6 * RATE)
    x[RATE:5 * RATE] = rng.standard_normal(4 * RATE) * db_to_lin(-30)
    found = segment.analyze(x[:, None], RATE, "texture")
    regions = [e for e in found if "TEXTURE_REGION" in e["flags"]]
    assert regions, found
    assert regions[0]["start_frame"] >= RATE - RATE // 2
    assert regions[-1]["end_frame"] <= 5 * RATE + RATE // 2
    quiet = segment.analyze((rng.standard_normal((RATE // 4, 1)) * 0.1), RATE, "texture")
    assert "NO_VALID_EVENTS" in quiet[0]["flags"]


def test_propose_wrapper_keeps_the_kit_contract():
    take = Take(4.0, noise_db=-70, seed=35)
    take.add(1.0, hit(take.rng, 60, -6))
    take.add(2.5, hit(take.rng, 60, -6))
    out = segment.propose(take.audio(), RATE)
    assert out["reason"] is None and len(out["proposals"]) == 2
    first = out["proposals"][0]
    assert set(first) == {"start_frame", "end_frame_exclusive", "anchor_proxy_frame", "review_codes"}
    assert segment.propose(np.zeros((RATE, 1)), RATE) == \
        {"proposals": [], "boundary_review": [], "reason": "SILENCE"}
    with pytest.raises(ValueError, match="REFERENCE_SIGNAL_LIMIT"):
        segment.propose(np.zeros((RATE * 61, 1)), RATE)
    with pytest.raises(ValueError, match="REFERENCE_CONFIG_LIMIT"):
        segment.propose(take.audio(), RATE, z_threshold=1.0)
    with pytest.raises(ValueError, match="UNSUPPORTED_REFERENCE_PROFILE_OR_RATE"):
        segment.propose(take.audio(), RATE, "texture")


# ---------------------------------------------------------------------------
# Building blocks
# ---------------------------------------------------------------------------

def test_prominent_peaks_matches_the_definition():
    seg = np.array([0, 5, 1, 8, 2, 3, 2, 9, 0], dtype=float)
    # 5: stands 4 above the valley (1) towards the higher 8 -> prominence 4
    # 8: valley towards 9 is 2 -> prominence 6;  3: prominence 1;  9: prominence 9
    assert segment._prominent_peaks(seg, 0.5) == [1, 3, 5, 7]
    assert segment._prominent_peaks(seg, 4.0) == [1, 3, 7]
    assert segment._prominent_peaks(seg, 6.0) == [3, 7]
    assert segment._prominent_peaks(np.array([1.0, 1.0, 1.0]), 0.1) == []
    assert segment._prominent_peaks(np.array([1.0, 2.0]), 0.1) == []
    plateau = np.array([0, 4, 4, 4, 0], dtype=float)
    assert segment._prominent_peaks(plateau, 1.0) == [1]


def test_highpass_blocks_join_without_a_seam():
    rng = np.random.default_rng(36)
    x = rng.standard_normal((5000, 2)) + 0.3
    width = 160
    whole, _ = segment._filter_block(width, x, None)
    first, carry = segment._filter_block(width, x[:1234], None)
    second, _ = segment._filter_block(width, x[1234:], carry)
    np.testing.assert_allclose(np.concatenate([first, second]), whole, atol=1e-9)
    assert abs(float(whole[0, 0])) < 1e-12          # no click from the offset
    assert abs(float(np.mean(whole[width:]))) < 0.02


def test_detector_module_needs_numpy_only():
    """The analysis worker is a fresh process; what it must load is paid per batch."""
    code = ("import sys; sys.path.insert(0, r'%s'); import foley_engine.workers, "
            "foley_engine.lib.segment, foley_engine.lib.pcm_track; "
            "bad=[m for m in sys.modules if m.split('.')[0]=='scipy']; "
            "print(bad); sys.exit(1 if bad else 0)") % ENGINE
    done = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, timeout=600)
    assert done.returncode == 0, done.stdout + done.stderr


def test_lazy_track_from_disk_gives_the_same_result_as_the_array(tmp_path):
    """The worker hands the detector a ``PcmTrack``; nothing is loaded whole."""
    import struct
    from foley_engine.lib.pcm_track import PcmTrack

    take = Take(40.0, noise_db=-66, seed=37, channels=2)
    for i in range(12):
        take.add(1.0 + i * 3.1, hit(take.rng, 70, -9))
    audio = take.audio()                                  # float32
    data = audio.astype("<f4").tobytes()
    fmt = struct.pack("<HHIIHH", 3, 2, RATE, RATE * 8, 8, 32)
    path = tmp_path / "take.wav"
    path.write_bytes(b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVE" + b"fmt "
                     + struct.pack("<I", 16) + fmt + b"data" + struct.pack("<I", len(data)) + data)
    track = PcmTrack(path)
    loaded = []
    original = PcmTrack.read

    def spy(self, start, end):
        loaded.append(end - start)
        return original(self, start, end)

    PcmTrack.read = spy
    try:
        lazy = segment.analyze(track, RATE)
    finally:
        PcmTrack.read = original
    assert lazy == segment.analyze(audio, RATE)
    assert len(clips(lazy)) == 12
    assert max(loaded) <= RATE * segment.BLOCK_SECONDS     # never the whole 40 s at once
    silent = tmp_path / "silent.wav"
    zeros = np.zeros((RATE, 2), dtype="<f4").tobytes()
    silent.write_bytes(b"RIFF" + struct.pack("<I", 36 + len(zeros)) + b"WAVE" + b"fmt "
                       + struct.pack("<I", 16) + fmt + b"data" + struct.pack("<I", len(zeros)) + zeros)
    assert segment.analyze(PcmTrack(silent), RATE)[0]["flags"] == ["SILENCE"]
