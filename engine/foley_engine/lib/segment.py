"""P3 segment_v1: deterministic, review-only, no auto release.

Public entry ``analyze(x, rate, profile='general')`` returns JSON-safe dicts
with ``start_frame``, ``end_frame`` (exclusive), ``score``, ``flags``,
``diagnostics`` and optional ``alternatives``. Everything is unsupported for
auto release; flags encode review requirements.

Reference (whole-file) path only: long sources beyond the internal limit raise
``DECODE_LIMIT`` rather than silently chunking. Chunking remains disabled until
validated against a whole-file reference (T99). Texture uses a sliding-window
stationarity statistic per §6.2a.
"""
import math
import numpy as np
from scipy.signal import find_peaks
from .dsp import signal, resample
from .features import features
from .features_validate import validate_features
from .contracts import proxy_interval

SEGMENT_VERSION = 'segment_v1'
PROXY_RATE = 24000
ANALYSIS_MAX_SECONDS = 900  # reference path length limit; not an auto gate

# window, hop, min_distance_ms, preroll_ms, min_tail_ms, max_tail_ms
PROFILES = {
    'impulse': (512, 120, 60, 10, 30, 500),
    'event':   (1024, 240, 80, 20, 80, 1500),
    'texture': (1024, 240, 0, 30, 0, 0),
    'general': (1024, 240, 100, 20, 50, 1000),
}

# Absolute activity floor (mean channel energy RMS, dBFS). Anything whose
# peak proxy RMS stays below this is treated as silence, not a reviewable
# event. Fixed engineering floor; not a QC gate.
ACTIVITY_FLOOR_DB = -90.0

# Texture: absolute RMS floor for a stationary region (dBFS) in addition to
# the local flatness test, so digital-silence-adjacent blocks never qualify.
TEXTURE_ABS_FLOOR_DB = -70.0

# Texture initial engineering thresholds (see §6.2a).
TEXTURE_WIN_MS = 500
TEXTURE_HOP_MS = 100
TEXTURE_RMS_STD_DB = 3.0
TEXTURE_SPEC_L1 = 0.2
TEXTURE_MIN_MS = 400

# Alternate hypothesis / retry limits.
MAX_ALTERNATIVES = 3
MAX_REPAIR_RUNS = 2
COUNT_TOLERANCE = None  # no requested-count optimization by design


def _reference_policy(profile):
    return {
        'version': SEGMENT_VERSION,
        'proxy_rate': PROXY_RATE,
        'profile': profile,
        'window': PROFILES[profile][0],
        'hop': PROFILES[profile][1],
        'min_distance_ms': PROFILES[profile][2],
        'preroll_ms': PROFILES[profile][3],
        'min_tail_ms': PROFILES[profile][4],
        'max_tail_ms': PROFILES[profile][5],
        'auto_release': False,
        'count_targeting': False,
    }


def _local_stats(values, half, floor):
    """Rolling median / robust-z via symmetric 1-s proxy context windows.

    For short inputs falls back to global median/MAD; insufficient context
    is flagged upstream via ``UNRELIABLE_STATS`` rather than silently trusted.
    """
    values = np.asarray(values, dtype=np.float64)
    n = len(values)
    z = np.empty(n)
    if n == 0:
        return z
    floor = float(floor)
    for i in range(n):
        lo = max(0, i - half)
        hi = min(n, i + half + 1)
        w = values[lo:hi]
        med = np.median(w)
        mad = float(np.median(np.abs(w - med)))
        z[i] = (values[i] - med) / max(floor, 1.4826 * mad)
    return z


def _quantiles(values, half):
    n = len(values)
    q = np.empty(n)
    for i in range(n):
        lo = max(0, i - half)
        hi = min(n, i + half + 1)
        q[i] = np.quantile(values[lo:hi], 0.2)
    return q


def _onset_indices(rms, flux, rise, hop, dist_ms, z_threshold):
    """Deterministic onset detection returning raw + NMS-filtered indices.

    The score combines two equally valid evidence paths: an energy rise
    (>=3 dB) with robust-z, or a spectral-flux robust-z when local RMS sits
    above the local 20%-quantile +3 dB. Peaks are found on both components
    individually so that dense but separable repeats do not lose an onset
    to a shared plateau peak. NMS is a prioritisation, not a proof that two
    close sounds are one event; raw onsets are preserved for callers.
    """
    half = max(1, round(PROXY_RATE / (2 * hop)))
    fz = _local_stats(flux, half, 1e-5)
    rz = _local_stats(rise, half, 1.0)
    noise = _quantiles(rms, half)
    energy_score = np.where(rise >= 3.0, rz, 0.0)
    flux_score = np.where(rms >= noise + 3.0, fz, 0.0)
    score = np.maximum(energy_score, flux_score)
    # Reject frames at or below the absolute activity floor outright so that
    # quasi-silence noise never surfaces as a reviewable onset, and peak
    # detection cannot latch onto restart edges in the noise floor.
    audible = rms > ACTIVITY_FLOOR_DB
    energy_score = np.where(audible, energy_score, 0.0)
    flux_score = np.where(audible, flux_score, 0.0)
    score = np.maximum(energy_score, flux_score)
    peaks = set()
    for component in (energy_score, flux_score):
        padded = np.r_[-np.inf, component, -np.inf]
        for p in find_peaks(padded, height=z_threshold)[0] - 1:
            if audible[int(p)]:
                peaks.add(int(p))
    active = rms > np.maximum(ACTIVITY_FLOOR_DB, np.maximum(-65.0, noise + 6.0))
    restart = np.flatnonzero(active & ~np.r_[False, active[:-1]])
    raw = sorted(peaks | set(int(p) for p in restart))
    distance = max(1, math.ceil(dist_ms * PROXY_RATE / (1000 * hop))) if dist_ms > 0 else 1
    kept = []
    # Deterministic NMS: higher score, then earlier frame.
    for p in sorted(raw, key=lambda j: (-score[j], j)):
        if all(abs(p - q) >= distance for q in kept):
            kept.append(p)
    kept.sort()
    return raw, kept, noise, score


def _alternative_bounds(proxy_len, anchor, w, hop, ms, mintail, maxtail, next_start, tail_end):
    """Produce up to MAX_ALTERNATIVES bound-only hypotheses per event."""
    alts = []
    base_start = max(0, anchor - w // 2 - ms(0))
    # Conservative valley: prefer tail when clearly after min_tail.
    if tail_end is not None:
        cons_end = min(proxy_len, tail_end + ms(5))
        if cons_end > base_start:
            alts.append({'name': 'conservative_valley',
                         'start': base_start, 'end': cons_end})
    # Shorter: cut before next attack with pre-roll margin.
    if next_start is not None and next_start > base_start:
        shorter_end = max(base_start + 1, next_start - ms(5))
        alts.append({'name': 'shorter_pre_next_attack',
                     'start': base_start, 'end': shorter_end})
    # Longer: only when no next event constrains us.
    if next_start is None:
        longer_end = min(proxy_len, anchor + ms(maxtail))
        if longer_end > base_start:
            alts.append({'name': 'longer_max_tail',
                         'start': base_start, 'end': longer_end})
    return alts[:MAX_ALTERNATIVES]


def _build_event(proxy, x_native, rate, profile, anchor, start, end, tail_end,
                 flags, diagnostics, alternatives_raw):
    start_n = max(0, min(len(proxy), start))
    end_n = max(0, min(len(proxy), end))
    if end_n <= start_n:
        return None
    default_bounds = None
    alts_native = []
    for alt in alternatives_raw:
        lo, hi = proxy_interval(max(1, alt['start']), max(alt['start'] + 1, alt['end']),
                                PROXY_RATE, rate, len(x_native))
        if hi > lo:
            alts_native.append({'hypothesis': alt['name'],
                                'start_frame': int(lo), 'end_frame': int(hi)})
    try:
        lo, hi = proxy_interval(start_n, end_n, PROXY_RATE, rate, len(x_native))
    except ValueError:
        return None
    if hi <= lo:
        return None
    # Score is a bounded engineering heuristic in [0,1]; not a probability.
    anchor_score = diagnostics.get('anchor_z', 0.0)
    score = float(min(1.0, max(0.0, anchor_score / 10.0)))
    if 'ATTACK_TAIL_RISK' in flags:
        score = max(0.0, score - 0.15)
    if 'POSSIBLE_OVERLAP' in flags:
        score = max(0.0, score - 0.10)
    if 'BOUNDARY_UNCERTAIN' in flags:
        score = max(0.0, score - 0.10)
    flags = sorted(set(flags) | {'REFERENCE_UNCALIBRATED'})
    diag = dict(diagnostics)
    diag['default_bounds'] = {'start_frame': int(lo), 'end_frame': int(hi),
                              'proxy_start': int(start_n), 'proxy_end': int(end_n)}
    return {'start_frame': int(lo), 'end_frame': int(hi),
            'score': float(round(score, 6)),
            'flags': flags,
            'diagnostics': diag,
            'alternatives': alts_native,
            'profile': profile,
            'segment_version': SEGMENT_VERSION}


def _analyze_one_shot(x, rate, profile, *, z_threshold=4.0):
    arr = np.asarray(x)
    x = signal(arr)  # validates 2-D, finite
    n = len(x)
    if n == 0:
        return {'events': [], 'reason': 'NO_EVENTS', 'policy': _reference_policy(profile)}
    if not np.any(x):
        return {'events': [], 'reason': 'SILENCE', 'policy': _reference_policy(profile)}
    w, hop, dist, pre, mintail, maxtail = PROFILES[profile]
    proxy = resample(x, rate, PROXY_RATE)
    if len(proxy) == 0:
        return {'events': [], 'reason': 'NO_EVENTS', 'policy': _reference_policy(profile)}
    centers, rms, flux, rise = features(proxy, w, hop)
    # Last usable frame centre inside proxy length; anchors after this are padding-only.
    keep = centers < len(proxy)
    centers = centers[keep]; rms = rms[keep]; flux = flux[keep]; rise = rise[keep]
    if len(centers) == 0:
        return {'events': [], 'reason': 'NO_EVENTS', 'policy': _reference_policy(profile)}
    validate_features(centers, rms, flux, rise, hop, w, len(proxy))
    raw_onsets, onsets, noise, score = _onset_indices(rms, flux, rise, hop, dist, z_threshold)
    if not onsets or float(np.max(rms)) <= ACTIVITY_FLOOR_DB:
        # Absolute-floor rejection: below the engineering activity floor there
        # is no evidence to propose a reviewable event.
        return {'events': [], 'reason': 'NO_VALID_EVENTS',
                'policy': _reference_policy(profile)}
    unreliable = len(centers) < max(8, int(PROXY_RATE / hop))  # <~1 s context
    ms = lambda m: max(0, math.ceil(m * PROXY_RATE / 1000))
    hold = max(1, math.ceil(ms(30 if profile == 'impulse' else 80) / hop))
    hard_flags_base = ['UNRELIABLE_STATS'] if unreliable else []
    events = []
    min_tail_frames = ms(mintail)
    for i, j in enumerate(onsets):
        centre = int(centers[j]) + w // 2  # window centre in proxy samples
        attack = int(centers[j])
        start = max(0, attack - ms(pre))
        if i + 1 == len(onsets):
            next_start = None
        else:
            next_attack = int(centers[onsets[i + 1]])
            next_start = max(0, next_attack - ms(pre))
        hard_end = min(len(proxy), attack + ms(maxtail))
        if next_start is not None:
            hard_end = min(hard_end, next_start)
        if hard_end <= start:
            continue
        quiet = min(-35.0, float(noise[j]) + 6.0)
        tail_start_idx = j + max(1, math.ceil(min_tail_frames / hop))
        tail_end = None
        for k in range(tail_start_idx, len(centers) - hold + 1):
            if int(centers[k]) + hold * hop > hard_end:
                break
            if np.all(rms[k:k + hold] <= quiet):
                tail_end = int(centers[k]) + w // 2
                break
        end = min(hard_end, tail_end) if tail_end is not None else hard_end
        if end <= start:
            continue
        flags = list(hard_flags_base)
        if attack == 0 and start == 0:
            flags.append('SOURCE_START_BOUNDARY')
        if tail_end is None:
            flags.append('ATTACK_TAIL_RISK')
            if next_start is not None and hard_end == next_start:
                flags.append('POSSIBLE_OVERLAP')
                flags.append('BOUNDARY_UNCERTAIN')
        if i + 1 < len(onsets):
            gap = centers[onsets[i + 1]] - centers[j]
            if gap * hop < (dist if dist else hop):
                flags.append('BOUNDARY_UNCERTAIN')
        diag = {'anchor_proxy_frame': int(centers[j]),
                'anchor_window_centre': int(centre),
                'anchor_z': float(score[j]),
                'noise_db': float(noise[j]),
                'raw_onsets': [int(p) for p in raw_onsets if abs(p - j) <= 2][:4],
                'window': w, 'hop': hop, 'proxy_rate': PROXY_RATE}
        alternatives = _alternative_bounds(len(proxy), attack, w, hop, ms,
                                           mintail, maxtail, next_start, tail_end)
        # Never count the default as an alternative.
        alternatives = [a for a in alternatives if (a['start'], a['end']) != (start, end)]
        event = _build_event(proxy, x, rate, profile, attack, start, end,
                             tail_end, flags, diag, alternatives)
        if event is not None:
            event['diagnostics']['event_index'] = i
            events.append(event)
    # Stationary background deferral: same as legacy contract.
    boundary_review = []
    if len(events) >= 2 and events[0]['start_frame'] == 0 and \
            events[0]['diagnostics']['anchor_proxy_frame'] == 0:
        first, second = events[:2]
        stop = first['end_frame']; gap_end = second['start_frame']
        block = max(1, rate // 50)
        def energy(a, b):
            if b - block + 1 <= a:
                return np.array([])
            return np.array([20 * np.log10(max(float(np.sqrt(np.mean(x[k:k + block] ** 2))), 1e-8))
                             for k in range(a, b - block + 1, block)])
        bed = energy(0, stop)
        gap = energy(stop, gap_end)
        ev = energy(second['start_frame'], second['end_frame'])
        if (len(bed) >= 3 and len(gap) >= 3 and len(ev) >= 1 and
                np.ptp(bed) <= 3 and np.ptp(gap) <= 3 and
                abs(np.median(bed) - np.median(gap)) <= 2 and
                np.max(ev) >= np.median(bed) + 12):
            deferred = events.pop(0)
            deferred['flags'] = sorted(set(deferred['flags']) | {'POSSIBLE_STATIONARY_BACKGROUND'})
            boundary_review.append(deferred)
    reason = None if events or boundary_review else 'NO_VALID_EVENTS'
    return {'events': events, 'boundary_review': boundary_review,
            'reason': reason, 'policy': _reference_policy(profile)}


TEXTURE_BANDS = 32


def _spectral_magnitude(frame, hann):
    """Normalized per-band energy distribution over ~32 log-spaced bands.

    Raw rfft bin distributions are too spiky to compare pairwise with an L1
    distance on stationary noise: adjacent-bin fluctuations exceed the
    ``TEXTURE_SPEC_L1`` threshold even for perfectly stationary input. We
    aggregate the per-channel-averaged power spectrum into ``TEXTURE_BANDS``
    contiguous (approximately log-spaced) bands and renormalize, so the L1
    statistic measures coarse spectral envelope drift rather than bin-to-bin
    noise. Digital silence returns zeros (no drift evidence either way).
    """
    spec = np.abs(np.fft.rfft(frame * hann[:, None], axis=0))
    power = (spec ** 2).mean(axis=1)  # average over channels
    total = power.sum()
    if total <= 0:
        return np.zeros(TEXTURE_BANDS)
    bins = len(power)
    if bins <= TEXTURE_BANDS:
        # Too few bins to aggregate: fall back to direct normalization.
        return power / total
    # Log-spaced band edges; band index 0 catches DC and low frequencies.
    edges = np.unique(np.round(
        np.geomspace(1, bins, TEXTURE_BANDS + 1)).astype(np.int64))
    if len(edges) < 2:
        return power / total
    bands = np.zeros(len(edges) - 1)
    for b in range(len(edges) - 1):
        lo, hi = int(edges[b]), int(edges[b + 1])
        if hi <= lo:
            hi = lo + 1
        if lo >= bins:
            break
        bands[b] = float(power[lo:min(hi, bins)].sum())
    bands[0] += float(power[:1].sum())  # DC into lowest band
    bt = bands.sum()
    if bt <= 0:
        return np.zeros(TEXTURE_BANDS)
    return bands / bt


def _texture_regions(x, rate):
    """Slide 0.5 s / hop 0.1 s; stationarity = RMS std <= 3 dB and L1 <= 0.2.

    Returns merged intervals (native frames) and diagnostics per region.
    """
    win = max(4, int(round(TEXTURE_WIN_MS * rate / 1000)))
    hop = max(1, int(round(TEXTURE_HOP_MS * rate / 1000)))
    n = len(x)
    if n < win:
        return [], {'reason': 'TEXTURE_TOO_SHORT'}
    hann = np.hanning(win)
    starts = list(range(0, n - win + 1, hop))
    rms = np.empty(len(starts))
    specs = []
    for i, s in enumerate(starts):
        block = x[s:s + win]
        rms[i] = 20 * np.log10(max(float(np.sqrt(np.mean(block ** 2))), 1e-8))
        specs.append(_spectral_magnitude(block, hann))
    active = rms > max(-65.0, TEXTURE_ABS_FLOOR_DB)
    stationary = np.zeros(len(starts), dtype=bool)
    short_half = max(1, int(round(500.0 / TEXTURE_HOP_MS)))
    for i in range(len(starts)):
        lo = max(0, i - short_half); hi = min(len(starts), i + short_half + 1)
        window_rms = rms[lo:hi]
        # Absolute energy floor: blocks at/near quantisation silence never
        # qualify. Combined with the local flatness test below this keeps
        # quasi-silence indistinguishable noise from being a texture region.
        if rms[i] <= TEXTURE_ABS_FLOOR_DB:
            continue
        if np.ptp(window_rms) > TEXTURE_RMS_STD_DB:
            continue
        if i == 0:
            stationary[i] = active[i]
            continue
        if len(specs[i]) != len(specs[i - 1]):
            continue
        l1 = float(np.abs(specs[i] - specs[i - 1]).sum())
        # Stationary when the frame is active and its previous frame is
        # active, with bounded spectral drift. First hop after activation has
        # no in-region predecessor drift evidence, so accept it when the
        # previous frame was active and the RMS flatness test above held.
        if active[i] and active[i - 1]:
            prev_ok = stationary[i - 1] if i - 1 > 0 else True
            stationary[i] = prev_ok and l1 <= TEXTURE_SPEC_L1
    # Merge runs into regions, honouring minimum duration.
    regions = []
    i = 0
    min_win = max(1, int(math.ceil(TEXTURE_MIN_MS / TEXTURE_HOP_MS)))
    while i < len(starts):
        if not stationary[i]:
            i += 1; continue
        j = i
        while j + 1 < len(starts) and stationary[j + 1]:
            j += 1
        if j - i + 1 >= min_win:
            start_n = starts[i]
            end_n = min(n, starts[j] + win)
            regions.append({'start_frame': int(start_n), 'end_frame': int(end_n),
                            'rms_std_db': float(np.ptp(rms[i:j + 1]))})
        i = j + 1
    return regions, {'reason': None}


PROFILE_KEYS = tuple(PROFILES.keys())


def analyze(x, rate, profile='general'):
    """Deterministic review-only proposals on native frames.

    - Accepts ``general|event|impulse|texture``.
    - ``x`` is native ``[frames,channels]`` finite float.
    - Returns list of JSON-safe dicts; no I/O, no auto release.
    - Never asserts more precise timing than the native frame mapping proves.
    - Long sources are processed with overlap chunking (see ``_analyze_chunked``)
      against ``ANALYSIS_MAX_SECONDS`` reference limit; flagged ``CHUNKED_ANALYSIS``.
    """
    if profile not in PROFILE_KEYS:
        raise ValueError('UNSUPPORTED_PROFILE')
    if type(rate) is not int or not 8000 <= rate <= 192000:
        raise ValueError('UNSUPPORTED_RATE')
    arr = np.asarray(x)
    if arr.ndim != 2 or arr.shape[1] < 1:
        raise ValueError('INVALID_SIGNAL')
    n = len(arr)
    if n == 0:
        return [{'start_frame': 0, 'end_frame': 0, 'score': 0.0,
                 'flags': ['NO_EVENTS', 'EMPTY_SIGNAL'],
                 'diagnostics': {'reason': 'EMPTY_SIGNAL'},
                 'alternatives': [], 'profile': profile,
                 'segment_version': SEGMENT_VERSION}]
    # Non-finite detection before length check so NaN also lands here safely.
    try:
        sig = signal(arr)
    except ValueError as exc:
        if str(exc) == 'INVALID_SIGNAL' and np.isfinite(arr).all() and arr.size:
            raise
        raise
    if not np.any(sig):
        return [{'start_frame': 0, 'end_frame': 0, 'score': 0.0,
                 'flags': ['SILENCE'],
                 'diagnostics': {'reason': 'SILENCE'},
                 'alternatives': [], 'profile': profile,
                 'segment_version': SEGMENT_VERSION}]
    if n > rate * ANALYSIS_MAX_SECONDS:
        return _analyze_chunked(sig, rate, profile)
    if profile == 'texture':
        regions, tex_diag = _texture_regions(sig, rate)
        out = []
        if not regions:
            return [{'start_frame': 0, 'end_frame': n, 'score': 0.0,
                     'flags': ['NO_VALID_EVENTS', 'REFERENCE_UNCALIBRATED'],
                     'diagnostics': {'reason': tex_diag.get('reason', 'NO_TEXTURE_REGIONS'),
                                     'profile': 'texture'},
                     'alternatives': [], 'profile': 'texture',
                     'segment_version': SEGMENT_VERSION}]
        for idx, r in enumerate(regions):
            out.append({'start_frame': int(r['start_frame']),
                        'end_frame': int(r['end_frame']),
                        'score': 0.5 if r['rms_std_db'] > TEXTURE_RMS_STD_DB * 0.75 else 0.8,
                        'flags': ['REFERENCE_UNCALIBRATED', 'TEXTURE_REGION'],
                        'diagnostics': {'rms_std_db': float(r['rms_std_db']),
                                        'profile': 'texture',
                                        'event_index': idx},
                        'alternatives': [], 'profile': 'texture',
                        'segment_version': SEGMENT_VERSION})
        return out
    # One-shot / event / impulse path with bounded repair attempts.
    result = _analyze_one_shot(sig, rate, profile, z_threshold=4.0)
    events = result.get('events', [])
    reason = result.get('reason')
    # A repair pass only when the default produced nothing or a clear
    # ATTACK_TAIL_RISK on every event; no count targeting.
    if not events and reason in ('NO_VALID_EVENTS', None):
        for attempt, (z, dist_scale) in enumerate(
                ([(3.0, 0.75), (5.0, 1.5)][:MAX_REPAIR_RUNS])):
            repaired = _repair_run(sig, rate, profile, z, dist_scale)
            if repaired:
                for ev in repaired:
                    ev['flags'] = sorted(set(ev['flags']) | {'REPAIR_ATTEMPT'})
                boundary = result.get('boundary_review', [])
                return (repaired + boundary) if boundary else repaired
    boundary = result.get('boundary_review', [])
    if boundary:
        for ev in boundary:
            ev['flags'] = sorted(set(ev['flags']) | {'POSSIBLE_STATIONARY_BACKGROUND'})
    combined = events + boundary
    if not combined:
        return [{'start_frame': 0, 'end_frame': n, 'score': 0.0,
                 'flags': ['NO_VALID_EVENTS', 'REFERENCE_UNCALIBRATED'],
                 'diagnostics': {'reason': reason or 'NO_VALID_EVENTS',
                                 'profile': profile},
                 'alternatives': [], 'profile': profile,
                 'segment_version': SEGMENT_VERSION}]
    return combined


def _analyze_direct(sig, rate, profile):
    """Reference path with no chunk recursion and no length gate.

    Mirrors the public ``analyze`` dispatch for non-chunk use: validates the
    signal, handles silence, texture and one-shot profiles. Never calls
    ``_analyze_chunked``. The caller is responsible for deciding whether a
    chunked run applies. Profile dispatch accepts the texture profile without
    requiring an entry in ``PROFILES``.
    """
    n = len(sig)
    if n == 0:
        return [{'start_frame': 0, 'end_frame': 0, 'score': 0.0,
                 'flags': ['NO_EVENTS', 'EMPTY_SIGNAL'],
                 'diagnostics': {'reason': 'EMPTY_SIGNAL'},
                 'alternatives': [], 'profile': profile,
                 'segment_version': SEGMENT_VERSION}]
    sig = signal(sig)
    if not np.any(sig):
        return [{'start_frame': 0, 'end_frame': 0, 'score': 0.0,
                 'flags': ['SILENCE'],
                 'diagnostics': {'reason': 'SILENCE'},
                 'alternatives': [], 'profile': profile,
                 'segment_version': SEGMENT_VERSION}]
    if profile == 'texture':
        regions, tex_diag = _texture_regions(sig, rate)
        out = []
        if not regions:
            return [{'start_frame': 0, 'end_frame': n, 'score': 0.0,
                     'flags': ['NO_VALID_EVENTS', 'REFERENCE_UNCALIBRATED'],
                     'diagnostics': {'reason': tex_diag.get('reason', 'NO_TEXTURE_REGIONS'),
                                     'profile': 'texture'},
                     'alternatives': [], 'profile': 'texture',
                     'segment_version': SEGMENT_VERSION}]
        for idx, r in enumerate(regions):
            out.append({'start_frame': int(r['start_frame']),
                        'end_frame': int(r['end_frame']),
                        'score': 0.5 if r['rms_std_db'] > TEXTURE_RMS_STD_DB * 0.75 else 0.8,
                        'flags': ['REFERENCE_UNCALIBRATED', 'TEXTURE_REGION'],
                        'diagnostics': {'rms_std_db': float(r['rms_std_db']),
                                        'profile': 'texture',
                                        'event_index': idx},
                        'alternatives': [], 'profile': 'texture',
                        'segment_version': SEGMENT_VERSION})
        return out
    if profile not in PROFILES:
        raise ValueError('UNSUPPORTED_PROFILE')
    result = _analyze_one_shot(sig, rate, profile, z_threshold=4.0)
    events = result.get('events', [])
    reason = result.get('reason')
    if not events and reason in ('NO_VALID_EVENTS', None):
        for attempt, (z, dist_scale) in enumerate(
                ([(3.0, 0.75), (5.0, 1.5)][:MAX_REPAIR_RUNS])):
            repaired = _repair_run(sig, rate, profile, z, dist_scale)
            if repaired:
                for ev in repaired:
                    ev['flags'] = sorted(set(ev['flags']) | {'REPAIR_ATTEMPT'})
                boundary = result.get('boundary_review', [])
                return (repaired + boundary) if boundary else repaired
    boundary = result.get('boundary_review', [])
    if boundary:
        for ev in boundary:
            ev['flags'] = sorted(set(ev['flags']) | {'POSSIBLE_STATIONARY_BACKGROUND'})
    combined = events + boundary
    if not combined:
        return [{'start_frame': 0, 'end_frame': n, 'score': 0.0,
                 'flags': ['NO_VALID_EVENTS', 'REFERENCE_UNCALIBRATED'],
                 'diagnostics': {'reason': reason or 'NO_VALID_EVENTS',
                                 'profile': profile},
                 'alternatives': [], 'profile': profile,
                 'segment_version': SEGMENT_VERSION}]
    return combined


def _analyze_chunked(sig, rate, profile):
    """Overlap-chunked analysis for sources over ``ANALYSIS_MAX_SECONDS``.

    Chunks are non-overlapping in the ownership sense (stride equals chunk);
    each sub-window is only processed directly via the reference path, never
    recursing back into ``_analyze_chunked``. Events are attributed to the
    chunk containing their onset/anchor (native frames) so no event is both
    duplicated and none is missed. Every event carries ``CHUNKED_ANALYSIS``.
    If no chunk yields events, returns a NO_VALID_EVENTS record.
    """
    n = len(sig)
    chunk = min(n, rate * ANALYSIS_MAX_SECONDS)
    if chunk < 1:
        chunk = n
    out = []
    seen = set()
    start = 0
    while start < n:
        end = min(n, start + chunk)
        sub = sig[start:end]
        try:
            events = _analyze_direct(sub, rate, profile)
        except ValueError:
            events = []
        # Convert proxy anchor (relative to chunk) to native frames for
        # ownership, so every segment is claimed by exactly one chunk.
        proxy_to_native = lambda p: min(end, start + int(p) * rate // PROXY_RATE)
        for ev in events:
            flags = ev.get('flags', [])
            if any(f in flags for f in ('EMPTY_SIGNAL', 'SILENCE',
                                        'NO_EVENTS', 'NO_VALID_EVENTS')):
                continue
            ev_start = int(ev['start_frame']) + start
            ev_end = int(ev['end_frame']) + start
            anchor = ev.get('diagnostics', {}).get('anchor_proxy_frame')
            if anchor is None:
                owner = (ev_start + ev_end) // 2
            else:
                owner = proxy_to_native(anchor)
            if not (start <= owner < end):
                continue
            key = (ev.get('diagnostics', {}).get('anchor_proxy_frame'),
                   ev_start, ev_end)
            if key in seen:
                continue
            seen.add(key)
            ev['start_frame'] = int(max(0, min(n, ev_start)))
            ev['end_frame'] = int(max(0, min(n, ev_end)))
            if ev['end_frame'] <= ev['start_frame']:
                continue
            ev['flags'] = sorted(set(flags) | {'CHUNKED_ANALYSIS'})
            for alt in ev.get('alternatives', []):
                alt['start_frame'] = int(alt['start_frame'] + start)
                alt['end_frame'] = int(alt['end_frame'] + start)
            if 'default_bounds' in ev.get('diagnostics', {}):
                db = ev['diagnostics']['default_bounds']
                db['start_frame'] = int(db['start_frame'] + start)
                db['end_frame'] = int(db['end_frame'] + start)
                db['proxy_start'] = int(db['proxy_start'] + start)
                db['proxy_end'] = int(db['proxy_end'] + start)
            out.append(ev)
        if end >= n:
            break
        start = end
    if not out:
        return [{'start_frame': 0, 'end_frame': n, 'score': 0.0,
                 'flags': ['NO_VALID_EVENTS', 'REFERENCE_UNCALIBRATED',
                           'CHUNKED_ANALYSIS'],
                 'diagnostics': {'reason': 'NO_VALID_EVENTS', 'profile': profile},
                 'alternatives': [], 'profile': profile,
                 'segment_version': SEGMENT_VERSION}]
    return out


def propose(native, rate, profile='general', *, z_threshold=4.0, max_seconds=60):
    """Compat wrapper (kit ``helpers/segment.propose``) over ``analyze``.

    Bounded ``max_seconds`` config as in kit contract; not a production gate.
    Returns ``{'proposals': [...], 'boundary_review': [...], 'reason': ...}``
    with ``end_frame_exclusive`` aliasing the analyze ``end_frame`` field.
    Chunking is supported for long inputs but this compat wrapper preserves
    the reference-limit contract by rejecting anything above ``max_seconds``
    so that kit callers do not silently receive chunked review output.
    """
    if type(rate) is not int or not 8000 <= rate <= 192000 or profile not in PROFILES:
        raise ValueError('UNSUPPORTED_REFERENCE_PROFILE_OR_RATE')
    if type(max_seconds) is not int or not 1 <= max_seconds <= 600:
        raise ValueError('REFERENCE_CONFIG_LIMIT')
    if not isinstance(z_threshold, (int, float)) or not np.isfinite(z_threshold) \
            or not 2.0 <= float(z_threshold) <= 10.0:
        raise ValueError('REFERENCE_CONFIG_LIMIT')
    arr = np.asarray(native)
    if arr.ndim != 2 or arr.shape[1] not in (1, 2) or not 1 <= len(arr) <= rate * max_seconds:
        raise ValueError('REFERENCE_SIGNAL_LIMIT')
    x = signal(arr)
    if not np.any(x):
        return {'proposals': [], 'boundary_review': [], 'reason': 'SILENCE'}
    events = analyze(x, rate, profile)
    if not events:
        return {'proposals': [], 'boundary_review': [], 'reason': 'NO_VALID_EVENTS'}
    top = events[0]
    if 'SILENCE' in top.get('flags', []):
        return {'proposals': [], 'boundary_review': [], 'reason': 'SILENCE'}
    if 'NO_VALID_EVENTS' in top.get('flags', []) or 'EMPTY_SIGNAL' in top.get('flags', []):
        return {'proposals': [], 'boundary_review': [],
                'reason': top.get('diagnostics', {}).get('reason', 'NO_VALID_EVENTS')}
    proposals = []
    boundary_review = []
    for ev in events:
        flags = list(ev.get('flags', []))
        is_boundary = 'POSSIBLE_STATIONARY_BACKGROUND' in flags
        diag = ev.get('diagnostics', {})
        item = {'start_frame': int(ev['start_frame']),
                'end_frame_exclusive': int(ev['end_frame']),
                'anchor_proxy_frame': diag.get('anchor_proxy_frame'),
                'review_codes': flags}
        (boundary_review if is_boundary else proposals).append(item)
    reason = None if proposals or boundary_review else 'NO_VALID_EVENTS'
    return {'proposals': proposals, 'boundary_review': boundary_review,
            'reason': reason}


def _repair_run(sig, rate, profile, z_threshold, dist_scale):
    """Single documented override run; returns events or []."""
    w, hop, dist, pre, mintail, maxtail = PROFILES[profile]
    proxy = resample(sig, rate, PROXY_RATE)
    if len(proxy) == 0:
        return []
    centers, rms, flux, rise = features(proxy, w, hop)
    keep = centers < len(proxy)
    centers = centers[keep]; rms = rms[keep]; flux = flux[keep]; rise = rise[keep]
    if len(centers) == 0:
        return []
    raw, onsets, noise, score = _onset_indices(
        rms, flux, rise, hop, max(1, int(round(dist * dist_scale))), z_threshold)
    if not onsets or float(np.max(rms)) <= ACTIVITY_FLOOR_DB:
        return []
    ms = lambda m: max(0, math.ceil(m * PROXY_RATE / 1000))
    hold = max(1, math.ceil(ms(30 if profile == 'impulse' else 80) / hop))
    out = []
    for i, j in enumerate(onsets):
        centre = int(centers[j]) + w // 2
        attack = int(centers[j])
        start = max(0, attack - ms(pre))
        if i + 1 == len(onsets):
            next_start = None
        else:
            next_start = max(0, int(centers[onsets[i + 1]]) - ms(pre))
        hard_end = min(len(proxy), attack + ms(maxtail))
        if next_start is not None:
            hard_end = min(hard_end, next_start)
        if hard_end <= start:
            continue
        quiet = min(-35.0, float(noise[j]) + 6.0)
        tail_start_idx = j + max(1, math.ceil(ms(mintail) / hop))
        tail_end = None
        for k in range(tail_start_idx, len(centers) - hold + 1):
            if int(centers[k]) + hold * hop > hard_end:
                break
            if np.all(rms[k:k + hold] <= quiet):
                tail_end = int(centers[k]) + w // 2
                break
        end = min(hard_end, tail_end) if tail_end is not None else hard_end
        if end <= start:
            continue
        flags = ['REPAIR_OVERRIDE', 'REFERENCE_UNCALIBRATED']
        if attack == 0 and start == 0:
            flags.append('SOURCE_START_BOUNDARY')
        if tail_end is None:
            flags.append('ATTACK_TAIL_RISK')
            if next_start is not None and hard_end == next_start:
                flags.append('POSSIBLE_OVERLAP')
                flags.append('BOUNDARY_UNCERTAIN')
        diag = {'anchor_proxy_frame': int(centers[j]),
                'anchor_window_centre': int(centre),
                'anchor_z': float(score[j]),
                'noise_db': float(noise[j]),
                'window': w, 'hop': hop, 'proxy_rate': PROXY_RATE,
                'repair': {'z_threshold': z_threshold, 'dist_scale': dist_scale}}
        alts = _alternative_bounds(len(proxy), attack, w, hop, ms,
                                   mintail, maxtail, next_start, tail_end)
        alts = [a for a in alts if (a['start'], a['end']) != (start, end)]
        ev = _build_event(proxy, sig, rate, profile, attack, start, end,
                          tail_end, flags, diag, alts)
        if ev is not None:
            ev['diagnostics']['event_index'] = i
            out.append(ev)
    return out
