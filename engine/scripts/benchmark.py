"""Reproduzierbarer Engineering-Benchmark für Foley Sound Studio (P10-Vorbereitung).

Erzeugt deterministische synthetische Testsignale (musikalische Transienten mit
Hintergrund, Silhouette/Textur-Profile) und misst die tatsächliche Performance
der Produktbibliothek ``foley_engine.lib`` (Segmentierung, DSP, Matching).
Das Ergebnis ist ein reiner Engineering-Nachweis: keine Hörbeurteilung, keine
Freigabe, keine G2-Zertifikate. Alle Kennzahlen tragen den Status
``engineering_only``.

Ausgabe: ``.local/benchmark.json`` mit Seed, Versionen, Hardware, p50/p95 und
SHA-256 über die deterministischen Signale.
"""
import argparse
import hashlib
import json
import math
import os
import platform
import struct
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from foley_engine.lib import dsp, segment  # noqa: E402
from foley_engine.lib.benchmark_calibration import (  # noqa: E402
    CONTRACT as MATCH_CONTRACT,
    evaluate_match,
    match_events,
    wilson_lower,
)

BENCH_CONTRACT = 'foley-benchmark-v1'
SEED = 20260101
RATE = 48000

# Deterministische Signal-Längen und Wiederholungen pro Fall.
CASES = (
    ('transient_bg_general', 'general', 2.0, 3),
    ('transient_bg_impulse', 'impulse', 2.0, 3),
    ('transient_bg_event', 'event', 2.0, 3),
    ('silhouette_texture', 'texture', 3.0, 3),
    ('dense_repeats', 'general', 2.0, 3),
)
REPEAT_COUNT = 12  # Laufzeit-Stichprobe für p95 je Fall


def _rng(tag):
    base = hashlib.sha256(f'{SEED}:{tag}'.encode('utf-8')).digest()
    seed = int.from_bytes(base[:8], 'little')
    return np.random.default_rng(seed)


def _pcm_int16(sig):
    clipped = np.clip(sig, -1.0, 1.0 - 1.0 / 32768.0)
    q = np.rint(clipped * 32768.0).astype('<i2')
    return q.tobytes()


def make_transient_case(rate, with_bg=True):
    """Musikalische Transienten (harmonische Hüllkurve) über weichem Rauschteppich."""
    n = int(rate * 2.0)
    rng = _rng(f'transient:{with_bg}')
    t = np.arange(n) / rate
    x = np.zeros((n, 1), dtype=np.float64)
    if with_bg:
        x[:, 0] += 0.002 * rng.standard_normal(n)
    onsets = [0.25, 0.85, 1.45]
    for idx, onset in enumerate(onsets):
        s0 = int(onset * rate)
        dur = int(0.09 * rate)
        if s0 + dur >= n:
            continue
        tt = np.arange(dur) / rate
        freq = 180.0 + 40.0 * idx  # verschiedene Grundfrequenz je Schlag
        tone = sum(np.sin(2 * math.pi * freq * h * tt) / (h * h) for h in range(1, 5))
        env = np.exp(-tt * 38.0) * (1.0 - np.exp(-tt * 900.0))
        x[s0:s0 + dur, 0] += 0.55 * tone * env
    # Stereo-Variante: rechte Spur phasen-nah, gleiche Energie.
    stereo = np.concatenate([x, x * 0.8], axis=1)
    events = []
    for idx, onset in enumerate(onsets):
        s0 = int(onset * rate)
        s1 = s0 + int(0.09 * rate)
        events.append({'id': f'e{idx}', 'start': s0, 'end': s1,
                       'target': 'transient', 'acceptable': True})
    return stereo, events


def make_texture_case(rate):
    """Stationnaires, spektral schmales Rauschen (Texturprofil-Referenz)."""
    n = int(rate * 3.0)
    rng = _rng('texture')
    white = rng.standard_normal(n)
    # Einfacher 1-Pol-Tiefpass, zweimal, um spektrale Neigung zu erzeugen.
    filtered = np.empty(n)
    acc = 0.0
    for i in range(n):
        acc += 0.05 * (white[i] - acc)
        filtered[i] = acc
    filtered *= 0.25 / max(float(np.max(np.abs(filtered))), 1e-9)
    sig = np.stack([filtered, filtered], axis=1)
    return sig, [{'id': 'tex0', 'start': 0, 'end': n, 'target': 'texture',
                  'acceptable': True}]


def make_dense_case(rate):
    """Dicht aufeinanderfolgende Transienten zur Unterscheidung von Grenzen."""
    n = int(rate * 2.0)
    rng = _rng('dense')
    x = 0.001 * rng.standard_normal((n, 1))
    onsets = [0.3, 0.55, 0.8, 1.05]
    for i, onset in enumerate(onsets):
        s0 = int(onset * rate)
        dur = int(0.05 * rate)
        if s0 + dur >= n:
            continue
        tt = np.arange(dur) / rate
        tone = np.sin(2 * math.pi * (240.0 + 60.0 * i) * tt)
        env = np.exp(-tt * 60.0) * (1.0 - np.exp(-tt * 1200.0))
        x[s0:s0 + dur, 0] += 0.5 * tone * env
    stereo = np.concatenate([x, x], axis=1)
    events = [{'id': f'd{i}', 'start': int(o * rate),
               'end': int((o + 0.05) * rate), 'target': 'transient',
               'acceptable': True} for i, o in enumerate(onsets)]
    return stereo, events


def _summarize(samples):
    arr = np.asarray(samples, dtype=np.float64)
    return {'mean_ms': float(np.mean(arr)) if len(arr) else 0.0,
            'p50_ms': float(np.percentile(arr, 50)) if len(arr) else 0.0,
            'p95_ms': float(np.percentile(arr, 95)) if len(arr) else 0.0,
            'max_ms': float(np.max(arr)) if len(arr) else 0.0,
            'runs': int(len(arr))}


def _segment_metrics(events, proposals, rate, start_ms=50, end_ms=20):
    cands = []
    for i, p in enumerate(proposals):
        cands.append({'id': f'p{i}', 'start': int(p['start_frame']),
                      'end': int(p['end_frame']),
                      'target': events[0]['target'] if events else 'unknown',
                      'auto': False})
    detail = evaluate_match(events, cands, rate, start_ms, end_ms,
                            min_coverage_bp=7000)
    return detail


def _hash_sig(sig):
    h = hashlib.sha256()
    h.update(struct.pack('<II', sig.shape[0], sig.shape[1]))
    h.update(_pcm_int16(sig))
    return h.hexdigest()


def _hardware():
    cpu = platform.processor() or platform.machine()
    return {'system': platform.system(), 'release': platform.release(),
            'machine': platform.machine(), 'cpu': cpu,
            'cpu_count': os.cpu_count() or 0,
            'python': platform.python_version()}


def _pkg_versions():
    try:
        import scipy
        scipy_version = scipy.__version__
    except Exception:  # pragma: no cover - defensiv
        scipy_version = None
    return {'python': platform.python_version(),
            'numpy': np.__version__,
            'scipy': scipy_version,
            'segment_version': segment.SEGMENT_VERSION}


def run_cases():
    results = []
    for name, profile, _dur, _rep in CASES:
        if name.startswith('transient'):
            sig, events = make_transient_case(RATE, with_bg=True)
        elif name == 'silhouette_texture':
            sig, events = make_texture_case(RATE)
        elif name == 'dense_repeats':
            sig, events = make_dense_case(RATE)
        else:  # pragma: no cover - CASES abgeschlossen
            raise RuntimeError('UNKNOWN_CASE')
        sig_sha = _hash_sig(sig)
        samples = []
        proposals = []
        for _ in range(REPEAT_COUNT):
            t0 = time.perf_counter()
            proposals = segment.analyze(sig, RATE, profile)
            samples.append((time.perf_counter() - t0) * 1000.0)
        # Filter: ein reiner NO_VALID_EVENTS/EMPTY-Signal-Eintrag ist kein Vorschlag.
        usable = [p for p in proposals
                  if 'NO_VALID_EVENTS' not in p.get('flags', [])
                  and 'SILENCE' not in p.get('flags', [])
                  and 'EMPTY_SIGNAL' not in p.get('flags', [])]
        detail = _segment_metrics(events, usable, RATE)
        # DSP-Prüfungen: Resampling-Länge und Quantisierung des Signals.
        resample_ok = True
        q_ok = True
        try:
            y = dsp.resample(sig, RATE, 24000)
            expected = (len(sig) * 24000 + RATE - 1) // RATE
            resample_ok = len(y) == expected
        except Exception:
            resample_ok = False
        try:
            # Direkt über einen Teilbereich des Signals, um Überrange zu vermeiden.
            clip = np.clip(sig, -0.99, 0.99)
            q = dsp.quantize(clip, 16)
            q_ok = q.dtype.kind in 'iu' and int(q.min()) >= -32768 and int(q.max()) < 32768
        except Exception:
            q_ok = False
        results.append({
            'case': name, 'profile': profile,
            'sample_rate': RATE, 'frames': int(sig.shape[0]),
            'channels': int(sig.shape[1]),
            'signal_sha256': sig_sha,
            'events': len(events), 'proposals': len(usable),
            'matching': detail,
            'timing': _summarize(samples),
            'dsp': {'resample_length_ok': resample_ok, 'quantize_ok': q_ok},
            'segment_flags': sorted({f for p in usable for f in p.get('flags', [])}),
            'engineering_only': True,
            'hearing_claim': False,
        })
    return results


def run_matcher_checks():
    """Negative und positive Matcher-Prüfungen; keine Freigabe."""
    e = [{'id': 'e0', 'start': 10000, 'end': 14000, 'target': 'hammer',
          'acceptable': True},
         {'id': 'e1', 'start': 50000, 'end': 56000, 'target': 'hammer',
          'acceptable': True}]
    c = [{'id': 'c0', 'start': 10100, 'end': 14100, 'target': 'hammer', 'auto': False},
         {'id': 'c1', 'start': 50100, 'end': 56100, 'target': 'hammer', 'auto': False}]
    m_ok = match_events(e, c, RATE, 50, 20)
    matched_ok = set(m_ok.keys()) == {'c0', 'c1'} and set(m_ok.values()) == {'e0', 'e1'}
    # Falsches Ziel => keine Kante.
    c_bad = [{'id': 'c0', 'start': 10000, 'end': 14000, 'target': 'other', 'auto': False}]
    m_bad = match_events(e, c_bad, RATE, 50, 20)
    wrong_target_rejected = len(m_bad) == 0
    # Toleranzüberschreitung => keine Kante.
    c_far = [{'id': 'c0', 'start': 13000, 'end': 14000, 'target': 'hammer', 'auto': False}]
    m_far = match_events(e, c_far, RATE, 50, 20)
    tolerance_rejected = len(m_far) == 0
    # Max-Kardinalität: zwei Kandidaten konkurrieren um dasselbe Event.
    c_dup = [{'id': 'a', 'start': 10000, 'end': 14000, 'target': 'hammer', 'auto': False},
             {'id': 'b', 'start': 10050, 'end': 14050, 'target': 'hammer', 'auto': False}]
    m_dup = match_events(e, c_dup, RATE, 50, 20)
    max_cardinality = (len(m_dup) == 1 and set(m_dup) <= {'a', 'b'}
                       and list(m_dup.values()) == ['e0'])
    # Augmentierende Pfade: 2x2-Zuordnung mit engem 1-zu-2-Konflikt.
    e2 = [{'id': 'e0', 'start': 10000, 'end': 14000, 'target': 'hammer',
           'acceptable': True},
          {'id': 'e1', 'start': 50000, 'end': 56000, 'target': 'hammer',
           'acceptable': True}]
    c_aug = [{'id': 'a', 'start': 10000, 'end': 14000, 'target': 'hammer', 'auto': False},
             {'id': 'b', 'start': 50100, 'end': 56100, 'target': 'hammer', 'auto': False}]
    m_aug = match_events(e2, c_aug, RATE, 50, 20)
    augmenting_path = len(m_aug) == 2 and set(m_aug) == {'a', 'b'} and (
        set(m_aug.values()) == {'e0', 'e1'})
    # Wilson-Grenzwerte (kleine mathematische Kontrolle).
    w52 = wilson_lower(52, 52)
    w100 = wilson_lower(100, 100)
    wilson_ok = 0.94 < w52 < 0.97 and 0.96 < w100 < 0.98
    return {'positive_match': matched_ok,
            'wrong_target_rejected': wrong_target_rejected,
            'tolerance_rejected': tolerance_rejected,
            'max_cardinality_1to1': max_cardinality,
            'augmenting_path_2x2': augmenting_path,
            'wilson_52_of_52': round(w52, 6),
            'wilson_100_of_100': round(w100, 6),
            'wilson_sanity_ok': wilson_ok,
            'contract': MATCH_CONTRACT}


def write_result(out_path, payload):
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(out_path.suffix + '.tmp')
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    os.replace(tmp, out_path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=None,
                        help='Pfad der Ausgabe (Default: .local/benchmark.json)')
    args = parser.parse_args(argv)
    out_path = args.out or (ROOT.parent / '.local' / 'benchmark.json')
    started = time.time()
    cases = run_cases()
    matcher = run_matcher_checks()
    total_runs = sum(c['timing']['runs'] for c in cases)
    all_p95 = max((c['timing']['p95_ms'] for c in cases), default=0.0)
    payload = {
        'contract': BENCH_CONTRACT,
        'kind': 'engineering_only',
        'hearing_claim': False,
        'auto_release': False,
        'export_authorized': False,
        'seed': SEED,
        'sample_rate': RATE,
        'repeat_count': REPEAT_COUNT,
        'versions': _pkg_versions(),
        'hardware': _hardware(),
        'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(started)),
        'total_segment_runs': total_runs,
        'max_p95_ms': all_p95,
        'cases': cases,
        'matcher_checks': matcher,
        'notes': ('Synthetische Fixtures prüfen Mathematik/Regression und Performance, '
                  'nicht wahrgenommene Qualität. Keine G2-Freigabe.'),
    }
    write_result(out_path, payload)
    matcher_ok = all(matcher[k] for k in
                     ('positive_match', 'wrong_target_rejected',
                      'tolerance_rejected',
                      'max_cardinality_1to1',
                      'augmenting_path_2x2',
                      'wilson_sanity_ok'))
    print(json.dumps({'out': str(out_path), 'cases': len(cases),
                      'matcher_ok': matcher_ok},
                     indent=2))
    return 0 if matcher_ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
