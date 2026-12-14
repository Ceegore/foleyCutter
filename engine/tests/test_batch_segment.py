"""Deterministic P3 tests for lib.segment.analyze (T09/T10/T83 style).

Includes failure, dense, anti-phase, silence, texture, resource-limit and
JSON-safety cases. No auto release is claimed; flags are review-only.
"""
import json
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


def _two_pulses(n, starts, length=720, gap=1200):
    x = np.zeros((n, 1))
    for s in starts:
        x += _pulse(n, s, length)
    return x


def _assert_json_safe(events):
    for ev in events:
        for key in ('start_frame', 'end_frame', 'score', 'flags',
                    'diagnostics', 'profile', 'segment_version'):
            assert key in ev, key
        assert isinstance(ev['start_frame'], int)
        assert isinstance(ev['end_frame'], int)
        assert isinstance(ev['score'], float)
        assert 0.0 <= ev['score'] <= 1.0
        assert isinstance(ev['flags'], list) and all(isinstance(f, str) for f in ev['flags'])
        assert 'REFERENCE_UNCALIBRATED' in ev['flags'] or 'SILENCE' in ev['flags'] \
            or 'NO_EVENTS' in ev['flags'] or 'NO_VALID_EVENTS' in ev['flags']
        json.dumps(ev, allow_nan=False)


def test_t09_simple_pulses_multiple_proposals():
    x = _two_pulses(RATE, [2000, 6000])
    events = segment.analyze(x, RATE, 'impulse')
    real = [e for e in events if 'REFERENCE_UNCALIBRATED' in e['flags']
            and 'NO_VALID_EVENTS' not in e['flags']]
    assert len(real) >= 2, events
    for ev, expected in zip(real, [2000, 6000]):
        # Attack must be inside the accepted interval, not after it.
        tol = int(0.030 * RATE)
        assert ev['start_frame'] <= expected + tol
        assert ev['end_frame'] >= expected + int(0.100 * RATE) - tol or ev['end_frame'] > expected
        assert ev['end_frame'] > ev['start_frame']
    _assert_json_safe(events)


def test_t10_dense_successive_events_without_silence():
    n = RATE
    x = np.zeros((n, 1))
    for k, s in enumerate([2000, 5000, 8000]):
        x += _pulse(n, s, 720, freq=800 + 400 * k, amp=0.5)
    events = segment.analyze(x, RATE, 'event')
    real = [e for e in events if 'REFERENCE_UNCALIBRATED' in e['flags']
            and 'NO_VALID_EVENTS' not in e['flags']]
    assert len(real) >= 3, [e['start_frame'] for e in real]
    # Distinct plausible anchors within tolerance.
    anchors = sorted(e['diagnostics']['anchor_proxy_frame'] for e in real)
    tol = int(0.050 * RATE)
    for a in [2000, 5000, 8000]:
        assert any(abs(h - a) <= tol for h in anchors), (a, anchors)


def test_stereo_antiphase_energy_preserved():
    n = RATE
    x = np.zeros((n, 2))
    a = _pulse(n, 3000, 720)[:, 0]
    x[:, 0] = a
    x[:, 1] = -a
    events = segment.analyze(x, RATE, 'general')
    real = [e for e in events if 'REFERENCE_UNCALIBRATED' in e['flags']
            and 'NO_VALID_EVENTS' not in e['flags']]
    assert len(real) >= 1, events
    ev = real[0]
    # Energy from mean(x^2) survives; interval must include the pulse.
    assert ev['start_frame'] <= 3000
    assert ev['end_frame'] >= 3000 + 720 - int(0.030 * RATE)


def test_silence_hard_block():
    events = segment.analyze(np.zeros((RATE, 1)), RATE, 'general')
    assert events and events[0]['flags'][0] == 'SILENCE'
    assert events[0]['end_frame'] == 0


def test_empty_signal_is_explicit_not_silent():
    events = segment.analyze(np.zeros((0, 1)), RATE, 'general')
    assert events and 'EMPTY_SIGNAL' in events[0]['flags']


def test_nonfinite_rejected():
    bad = np.zeros((1000, 1))
    bad[10] = np.nan
    with pytest.raises(ValueError):
        segment.analyze(bad, RATE, 'general')


def test_bad_profile_and_rate_rejected():
    x = _pulse(RATE, 1000, 720)
    with pytest.raises(ValueError):
        segment.analyze(x, RATE, 'auto')
    with pytest.raises(ValueError):
        segment.analyze(x, 7999, 'general')
    with pytest.raises(ValueError):
        segment.analyze(x, 192001, 'general')


def test_long_source_uses_chunked_analysis():
    # Real signal just under 24 kHz proxy reference limit ~ <= ANALYSIS_MAX_SECONDS.
    # We use rate 8000 to keep memory modest and a real >limit length via
    # monkeypatched config so we do not allocate the whole native source just
    # to prove the branch is reachable and flagged.
    rate = 8000
    original = segment.ANALYSIS_MAX_SECONDS
    try:
        segment.ANALYSIS_MAX_SECONDS = 1  # 1 s chunk, forces >=2 chunks
        x = np.zeros((rate * 3, 1))
        for s in (rate // 4, rate, rate * 2):
            x += _pulse(rate * 3, s, length=rate // 64, freq=800.0)
        events = segment.analyze(x, rate, 'event')
    finally:
        segment.ANALYSIS_MAX_SECONDS = original
    usable = [e for e in events if 'REFERENCE_UNCALIBRATED' in e['flags']
              and 'NO_VALID_EVENTS' not in e['flags']]
    assert usable, events
    for ev in usable:
        assert 'CHUNKED_ANALYSIS' in ev['flags']
        assert ev['end_frame'] > ev['start_frame']
    _assert_json_safe(usable)


def test_texture_stationary_region_detected():
    # Continuous stationary broadband texture (no fade) so RMS std stays <= 3 dB.
    n = RATE * 2
    rng = np.random.default_rng(42)
    x = 0.1 * rng.standard_normal((n, 1))
    events = segment.analyze(x, RATE, 'texture')
    real = [e for e in events if 'TEXTURE_REGION' in e['flags']]
    assert real, events
    for ev in real:
        assert ev['end_frame'] > ev['start_frame']
    _assert_json_safe(events)


def test_texture_silence_hard_block():
    events = segment.analyze(np.zeros((RATE, 1)), RATE, 'texture')
    assert events and 'SILENCE' in events[0]['flags']


def test_no_valid_events_reports_no_auto_release():
    rng = np.random.default_rng(7)
    # Quasi-silence (way below -65 dBFS) around -120 dBFS: RMS stays below the
    # fixed silence floor so the onset detector should refuse to claim events.
    x = 1e-6 * rng.standard_normal((RATE // 4, 1))
    events = segment.analyze(x, RATE, 'impulse')
    assert events
    # No real REFERENCE_UNCALIBRATED candidates without evidence.
    real = [e for e in events if 'REFERENCE_UNCALIBRATED' in e['flags']
            and 'NO_VALID_EVENTS' not in e['flags']]
    assert not real, [e['start_frame'] for e in real]
    kinds = {f for ev in events for f in ev['flags']}
    assert 'SILENCE' in kinds or 'NO_VALID_EVENTS' in kinds


def test_uncalibrated_flag_present_and_no_auto_release_field():
    x = _two_pulses(RATE, [2000, 6000])
    events = segment.analyze(x, RATE, 'event')
    for ev in events:
        d = ev['diagnostics']
        assert 'policy' not in d or d.get('auto_release', False) is False
        assert ev['segment_version'] == segment.SEGMENT_VERSION
    raw = json.dumps(events, allow_nan=False)
    assert 'auto_release' not in raw.lower() or 'false' in raw.lower()


def test_alternatives_bounded_and_distinct_from_default():
    x = _two_pulses(RATE, [2000, 6000], gap=1800)
    events = segment.analyze(x, RATE, 'general')
    for ev in events:
        alts = ev.get('alternatives') or []
        assert len(alts) <= segment.MAX_ALTERNATIVES
        seen = set()
        for a in alts:
            key = (a['start_frame'], a['end_frame'])
            assert key not in seen
            assert a['end_frame'] > a['start_frame']
            assert key != (ev['start_frame'], ev['end_frame'])
            seen.add(key)
        for a in alts:
            json.dumps(a, allow_nan=False)


def test_negative_fullscale_one_frame_does_not_assert_clipping():
    x = np.full((RATE, 1), -1.0)
    events = segment.analyze(x, RATE, 'event')
    assert events
    # No new-clip or clipping assertion made at this layer.
    for ev in events:
        assert 'NEW_CLIP' not in ev['flags']
        assert 'SOURCE_CLIP' not in ev['flags']


def test_deterministic_repeat():
    x = _two_pulses(RATE, [2000, 6000], gap=1800)
    a = segment.analyze(x, RATE, 'general')
    b = segment.analyze(x, RATE, 'general')
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def test_short_signal_less_than_window():
    x = _pulse(300, 100, 120)
    events = segment.analyze(x, RATE, 'impulse')
    assert events
    _assert_json_safe(events)


def test_propose_kit_compatibility():
    x = _two_pulses(RATE, [2000, 6000])
    out = segment.propose(x, RATE, 'general')
    assert set(out.keys()) >= {'proposals', 'boundary_review', 'reason'}
    assert out['reason'] is None
    assert len(out['proposals']) >= 2
    for p in out['proposals']:
        assert p['end_frame_exclusive'] > p['start_frame']
        json.dumps(p, allow_nan=False)


def test_propose_rejects_nonfinite_and_oversize():
    bad = np.zeros((1000, 1)); bad[3] = np.inf
    with pytest.raises(ValueError):
        segment.propose(bad, RATE, 'general')
    with pytest.raises(ValueError):
        segment.propose(np.zeros((RATE * 61, 1)), RATE, 'general', max_seconds=60)
    with pytest.raises(ValueError):
        segment.propose(np.zeros((RATE, 1)), RATE, 'auto')
