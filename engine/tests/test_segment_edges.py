"""Fehler-, Rand- und Kontrollpfadtests fuer foley_engine.lib.segment."""

from __future__ import annotations

import math

import numpy as np
import pytest

from foley_engine.lib import segment

RATE = 24000


def _pulse(n, start, length, freq=1000.0, amp=0.5, channels=1):
    t = np.arange(length) / RATE
    env = np.hanning(length)
    s = amp * env * np.sin(2 * math.pi * freq * t)
    x = np.zeros((n, channels))
    x[start:start + length, :] = s[:, None]
    return x


def _two_pulses(n=RATE, starts=(2000, 6000), length=720):
    x = np.zeros((n, 1))
    for start in starts:
        x += _pulse(n, start, length)
    return x


def test_local_stats_empty():
    assert len(segment._local_stats([], 1, 0.0)) == 0


def test_build_event_edges(monkeypatch):
    proxy = np.ones((10, 1))
    x = proxy
    assert segment._build_event(proxy, x, RATE, "general", 5, -10, -5, None,
                                [], {}, []) is None

    monkeypatch.setattr(segment, "proxy_interval",
                        lambda *a, **k: (_ for _ in ()).throw(ValueError("x")))
    assert segment._build_event(proxy, x, RATE, "general", 5, 0, 10, None,
                                [], {}, []) is None
    monkeypatch.setattr(segment, "proxy_interval", lambda *a, **k: (5, 5))
    assert segment._build_event(proxy, x, RATE, "general", 5, 0, 10, None,
                                [], {}, []) is None


def test_spectral_magnitude_paths(monkeypatch):
    hann = np.ones(8)
    assert np.all(segment._spectral_magnitude(np.zeros((8, 1)), hann) == 0)
    small = segment._spectral_magnitude(np.ones((4, 1)), np.ones(4))
    assert len(small) == 3 and np.isclose(small.sum(), 1.0)
    large = segment._spectral_magnitude(
        np.ones((64, 1)), np.ones(64))
    assert len(large) > 0 and np.isclose(large.sum(), 1.0)
    monkeypatch.setattr(segment.np, "geomspace",
                        lambda *a, **k: np.ones(33))
    fallback = segment._spectral_magnitude(np.ones((64, 1)), np.ones(64))
    assert len(fallback) == 33 and np.isclose(fallback.sum(), 1.0)


def test_texture_regions_short_silent_and_noise_paths():
    assert segment._texture_regions(np.zeros((100, 1)), RATE)[1][
        "reason"] == "TEXTURE_TOO_SHORT"
    regions, diag = segment._texture_regions(np.zeros((RATE, 1)), RATE)
    assert regions == [] and diag["reason"] is None
    rng = np.random.default_rng(1)
    noise = (rng.standard_normal((RATE, 1)) * 0.01).astype(np.float64)
    regions, diag = segment._texture_regions(noise, RATE)
    assert diag["reason"] is None


def test_texture_regions_variation_and_spec_mismatch(monkeypatch):
    rng = np.random.default_rng(2)
    x = (rng.standard_normal((RATE * 2, 1)) * 0.001).astype(np.float64)
    x[RATE:] *= 500.0
    segment._texture_regions(x, RATE)

    calls = {"n": 0}

    def varying(frame, hann):
        calls["n"] += 1
        return np.ones(1) if calls["n"] == 1 else np.ones(2)

    monkeypatch.setattr(segment, "_spectral_magnitude", varying)
    segment._texture_regions(
        np.ones((RATE * 2, 1)) * 0.01, RATE)


def test_analyze_validation_and_repair_paths(monkeypatch):
    with pytest.raises(ValueError, match="INVALID_SIGNAL"):
        segment.analyze(np.ones(10), RATE, "general")
    monkeypatch.setattr(segment, "_texture_regions",
                        lambda x, rate: ([], {"reason": "X"}))
    out = segment.analyze(np.ones((10, 1)), RATE, "texture")
    assert out[0]["flags"] == ["NO_VALID_EVENTS", "REFERENCE_UNCALIBRATED"]

    monkeypatch.setattr(
        segment, "_texture_regions",
        lambda x, rate: ([{"start_frame": 0, "end_frame": 2,
                           "rms_std_db": 3.0},
                          {"start_frame": 2, "end_frame": 4,
                           "rms_std_db": 1.0}], {"reason": None}))
    scored = segment.analyze(np.ones((10, 1)), RATE, "texture")
    assert [e["score"] for e in scored] == [0.5, 0.8]

    monkeypatch.setattr(segment, "_analyze_one_shot",
                        lambda *a, **k: {"events": [], "reason": "NO_VALID_EVENTS",
                                         "boundary_review": []})
    monkeypatch.setattr(segment, "_repair_run",
                        lambda *a, **k: [{"flags": []}])
    repaired = segment.analyze(np.ones((10, 1)), RATE, "general")
    assert "REPAIR_ATTEMPT" in repaired[0]["flags"]

    monkeypatch.setattr(segment, "_analyze_one_shot",
                        lambda *a, **k: {"events": [], "reason": "SILENCE",
                                         "boundary_review": []})
    fallback = segment.analyze(np.ones((10, 1)), RATE, "general")
    assert fallback[0]["flags"] == ["NO_VALID_EVENTS", "REFERENCE_UNCALIBRATED"]

    monkeypatch.setattr(segment, "_analyze_one_shot",
                        lambda *a, **k: {"events": [], "reason": "SILENCE",
                                         "boundary_review": [{"flags": []}]})
    boundary = segment.analyze(np.ones((10, 1)), RATE, "general")
    assert "POSSIBLE_STATIONARY_BACKGROUND" in boundary[0]["flags"]


def test_analyze_direct_paths(monkeypatch):
    assert segment._analyze_direct(np.zeros((0, 1)), RATE, "general")[0][
        "flags"] == ["NO_EVENTS", "EMPTY_SIGNAL"]
    assert segment._analyze_direct(np.zeros((10, 1)), RATE, "general")[0][
        "flags"] == ["SILENCE"]
    with pytest.raises(ValueError, match="UNSUPPORTED_PROFILE"):
        segment._analyze_direct(np.ones((10, 1)), RATE, "bad")

    monkeypatch.setattr(segment, "_texture_regions",
                        lambda x, rate: ([], {"reason": "X"}))
    assert segment._analyze_direct(np.ones((10, 1)), RATE, "texture")[0][
        "flags"] == ["NO_VALID_EVENTS", "REFERENCE_UNCALIBRATED"]
    monkeypatch.setattr(
        segment, "_texture_regions",
        lambda x, rate: ([{"start_frame": 0, "end_frame": 2,
                           "rms_std_db": 3.0},
                          {"start_frame": 2, "end_frame": 4,
                           "rms_std_db": 1.0}], {"reason": None}))
    assert [e["score"] for e in segment._analyze_direct(
        np.ones((10, 1)), RATE, "texture")] == [0.5, 0.8]

    monkeypatch.setattr(segment, "_analyze_one_shot",
                        lambda *a, **k: {"events": [], "reason": "NO_VALID_EVENTS",
                                         "boundary_review": []})
    monkeypatch.setattr(segment, "_repair_run",
                        lambda *a, **k: [{"flags": []}])
    assert "REPAIR_ATTEMPT" in segment._analyze_direct(
        np.ones((10, 1)), RATE, "general")[0]["flags"]
    monkeypatch.setattr(segment, "_analyze_one_shot",
                        lambda *a, **k: {"events": [], "reason": "SILENCE",
                                         "boundary_review": [{"flags": []}]})
    assert "POSSIBLE_STATIONARY_BACKGROUND" in segment._analyze_direct(
        np.ones((10, 1)), RATE, "general")[0]["flags"]
    monkeypatch.setattr(segment, "_analyze_one_shot",
                        lambda *a, **k: {"events": [], "reason": "SILENCE",
                                         "boundary_review": []})
    assert segment._analyze_direct(np.ones((10, 1)), RATE, "general")[0][
        "flags"] == ["NO_VALID_EVENTS", "REFERENCE_UNCALIBRATED"]


def test_propose_validation_and_paths(monkeypatch):
    x = np.ones((100, 1))
    with pytest.raises(ValueError, match="UNSUPPORTED_REFERENCE_PROFILE_OR_RATE"):
        segment.propose(x, RATE, "auto")
    with pytest.raises(ValueError, match="UNSUPPORTED_REFERENCE_PROFILE_OR_RATE"):
        segment.propose(x, 7999, "general")
    for value in (0, 601, True):
        with pytest.raises(ValueError, match="REFERENCE_CONFIG_LIMIT"):
            segment.propose(x, RATE, "general", max_seconds=value)
    for value in ("4", math.inf, 1.9, 10.1):
        with pytest.raises(ValueError, match="REFERENCE_CONFIG_LIMIT"):
            segment.propose(x, RATE, "general", z_threshold=value)
    for bad in (np.ones(10), np.ones((10, 3)), np.ones((RATE * 2, 1))):
        with pytest.raises(ValueError, match="REFERENCE_SIGNAL_LIMIT"):
            segment.propose(bad, RATE, "general", max_seconds=1)
    assert segment.propose(np.zeros((10, 1)), RATE, "general")["reason"] == "SILENCE"

    monkeypatch.setattr(segment, "analyze", lambda *a, **k: [])
    assert segment.propose(x, RATE, "general")["reason"] == "NO_VALID_EVENTS"
    monkeypatch.setattr(segment, "analyze",
                        lambda *a, **k: [{"flags": ["SILENCE"]}])
    assert segment.propose(x, RATE, "general")["reason"] == "SILENCE"
    monkeypatch.setattr(segment, "analyze", lambda *a, **k: [
        {"flags": ["NO_VALID_EVENTS"], "diagnostics": {"reason": "R"}}])
    assert segment.propose(x, RATE, "general")["reason"] == "R"
    monkeypatch.setattr(segment, "analyze", lambda *a, **k: [
        {"start_frame": 0, "end_frame": 10, "flags": ["X"],
         "diagnostics": {"anchor_proxy_frame": 1}},
        {"start_frame": 10, "end_frame": 20,
         "flags": ["POSSIBLE_STATIONARY_BACKGROUND"],
         "diagnostics": {}}])
    out = segment.propose(x, RATE, "general")
    assert len(out["proposals"]) == 1 and len(out["boundary_review"]) == 1


def test_analyze_one_shot_guard_paths(monkeypatch):
    original_signal = segment.signal
    monkeypatch.setattr(segment, "signal", lambda x: np.asarray(x))
    assert segment._analyze_one_shot(np.zeros((0, 1)), RATE, "general")[
        "reason"] == "NO_EVENTS"
    monkeypatch.setattr(segment, "signal", original_signal)
    assert segment._analyze_one_shot(np.zeros((10, 1)), RATE, "general")[
        "reason"] == "SILENCE"
    monkeypatch.setattr(segment, "resample", lambda *a, **k: np.zeros((0, 1)))
    assert segment._analyze_one_shot(np.ones((10, 1)), RATE, "general")[
        "reason"] == "NO_EVENTS"
    monkeypatch.setattr(segment, "resample", lambda *a, **k: np.ones((10, 1)))
    monkeypatch.setattr(segment, "features",
                        lambda *a, **k: (np.zeros(0), np.zeros(0),
                                         np.zeros(0), np.zeros(0)))
    assert segment._analyze_one_shot(np.ones((10, 1)), RATE, "general")[
        "reason"] == "NO_EVENTS"


def test_analyze_chunked_events_and_errors(monkeypatch):
    monkeypatch.setattr(segment, "ANALYSIS_MAX_SECONDS", 5)
    calls = {"n": 0}
    events = [
        {"flags": ["SILENCE"]},
        {"start_frame": 0, "end_frame": 1, "flags": [],
         "diagnostics": {"anchor_proxy_frame": 0,
                         "default_bounds": {"start_frame": 0, "end_frame": 1,
                                            "proxy_start": 0, "proxy_end": 1}},
         "alternatives": [{"start_frame": 0, "end_frame": 1}]},
        {"start_frame": 0, "end_frame": 1, "flags": [],
         "diagnostics": {"anchor_proxy_frame": 0}},
        {"start_frame": 0, "end_frame": 1, "flags": [],
         "diagnostics": {"anchor_proxy_frame": None}},
        {"start_frame": 0, "end_frame": 1, "flags": [],
         "diagnostics": {"anchor_proxy_frame": 10**9}},
        {"start_frame": 0, "end_frame": 0, "flags": [],
         "diagnostics": {"anchor_proxy_frame": 0}},
    ]

    def fake_direct(sub, rate, profile):
        calls["n"] += 1
        if calls["n"] == 1:
            return events
        raise ValueError("broken")

    monkeypatch.setattr(segment, "_analyze_direct", fake_direct)
    out = segment._analyze_chunked(np.ones((10, 1)), 1, "general")
    assert len(out) == 2
    assert all("CHUNKED_ANALYSIS" in ev["flags"] for ev in out)

    monkeypatch.setattr(segment, "ANALYSIS_MAX_SECONDS", 0)
    monkeypatch.setattr(segment, "_analyze_direct", lambda *a, **k: [])
    empty = segment._analyze_chunked(np.ones((5, 1)), 1, "general")
    assert empty[0]["flags"] == ["NO_VALID_EVENTS", "REFERENCE_UNCALIBRATED",
                                 "CHUNKED_ANALYSIS"]


def test_repair_run_paths(monkeypatch):
    assert segment._repair_run(_two_pulses(), RATE, "impulse", 3.0, 0.75)
    monkeypatch.setattr(segment, "resample", lambda *a, **k: np.zeros((0, 1)))
    assert segment._repair_run(np.ones((10, 1)), RATE, "impulse", 3.0, 0.75) == []
    monkeypatch.setattr(segment, "resample", lambda *a, **k: np.ones((10, 1)))
    monkeypatch.setattr(segment, "features",
                        lambda *a, **k: (np.zeros(0), np.zeros(0),
                                         np.zeros(0), np.zeros(0)))
    assert segment._repair_run(np.ones((10, 1)), RATE, "impulse", 3.0, 0.75) == []
    monkeypatch.setattr(segment, "features",
                        lambda *a, **k: (np.zeros(1), np.zeros(1),
                                         np.zeros(1), np.zeros(1)))
    monkeypatch.setattr(segment, "_onset_indices",
                        lambda *a, **k: ([], [], np.zeros(1), np.zeros(1)))
    assert segment._repair_run(np.ones((10, 1)), RATE, "impulse", 3.0, 0.75) == []
    monkeypatch.setattr(segment, "_onset_indices",
                        lambda *a, **k: ([], [0], np.zeros(1),
                                         np.array([-100.0])))

    def negative_rms(*a, **k):
        return (np.zeros(1), np.array([-100.0]), np.zeros(1), np.zeros(1))

    monkeypatch.setattr(segment, "features", negative_rms)
    assert segment._repair_run(np.ones((10, 1)), RATE, "impulse", 3.0, 0.75) == []
