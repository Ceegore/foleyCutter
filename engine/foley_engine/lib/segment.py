"""segment_v2: level-gated event segmentation. Deterministic, review-only.

Public entry ``analyze(x, rate, profile='general')`` returns JSON-safe dicts
with ``start_frame``, ``end_frame`` (exclusive, native frames), ``score``,
``flags``, ``diagnostics``, ``safe_pre`` / ``safe_tail`` and ``alternatives``.
Nothing here releases anything; flags describe what a person should listen for.

Why not one cut per onset (segment_v1)
--------------------------------------
v1 proposed one event per onset peak and ended it at the next onset or after a
fixed maximum tail. Measured against recordings with known events that meant:
a footstep (heel, then toe 130 ms later) became two clips, a 2.6 s cloth rustle
was chopped at 1 s in the middle of the sound, a ringing tail was cut while
still clearly audible, and the room noise at the start of every file became a
clip of its own.

v2 asks the question an editor asks: *where is there sound, and where is there
only the room?*

1. Level envelope: RMS per 10 ms hop over a 40 ms window on the native signal
   (the running mean of the last 1/30 s is subtracted first, so DC offset and
   rumble do not hide quiet events). Streamed in blocks; memory does not grow
   with the length of the source.
2. Noise floor: rolling 10th percentile of the envelope over 30 s. Digital
   silence is excluded from the statistic, so padding or gaps cannot drag the
   floor down and turn plain room tone into an "event".
3. Gate with hysteresis: a region opens ``OPEN_DB`` above the floor and lasts
   until the level is back within ``CLOSE_DB`` of the floor measured at its
   start. A sound is kept whole however long it is; there is no maximum tail.
4. Regions closer than the profile's merge gap are one gesture and are merged;
   a quieter part that comes back above the closing level within that gap (the
   toe after the heel in a noisy room) belongs to the region as well.
5. A long region that never returns to the floor it opened on sits on a raised
   bed (the fridge started). If that bed is flat like noise, the region is
   gated again against the bed, so the events on top of it are found. A long
   steady sound with nothing on top (pouring water) stays one event.
6. A region is split only where the level falls into a valley at least
   ``SPLIT_VALLEY_DB`` below both neighbouring peaks and the two peaks are
   further apart than the profile's minimum separation. If the valley reaches
   the floor (a short pause between two distinct events) the cut is clean. If
   it does not, the tails overlap: both pieces are flagged, because the
   boundary is a judgement.
7. The start is refined on the native samples (1 ms resolution). A sound that
   fades in has part of its attack hidden under the noise; the start is moved
   earlier by the measured rise time before the pre-roll is added. The end
   gets a post-roll. ``safe_pre`` / ``safe_tail`` say how many native frames at
   each end hold no wanted sound, so the caller can place fades there.

The ``texture`` profile is separate: it looks for stationary stretches.

This module needs NumPy only. The analysis runs in a freshly started worker
process, and what that process has to load before it can do anything is paid
on every batch: SciPy's signal and ndimage packages pull in most of SciPy
(hundreds of files of native code), which took seconds on an idle machine and
many minutes on a busy one. The three things that were used from it (a
high-pass, a rolling percentile, peak prominence) are a few lines each here.
"""
import math
import numpy as np
from .contracts import MAX_CLIP_SECONDS


def signal(x):
    """``[frames, channels]`` float64, finite. Same contract as ``dsp.signal``."""
    x = np.asarray(x, dtype=np.float64)
    if x.ndim != 2 or min(x.shape) < 1 or not np.isfinite(x).all():
        raise ValueError('INVALID_SIGNAL')
    return x

SEGMENT_VERSION = 'segment_v2'
PROXY_RATE = 24000            # unit of the stored anchor only; nothing is resampled
ANALYSIS_MAX_SECONDS = 900    # chunk length of the texture path

FRAME_MS = 10                 # hop of the level envelope
WINDOW_HOPS = 4               # 40 ms RMS window
BLOCK_SECONDS = 30            # streaming block of the envelope
HIGHPASS_HZ = 30.0

OPEN_DB = 10.0                # a region opens this far above the noise floor
CLOSE_DB = 5.0                # ... and ends within this distance of it
ABS_OPEN_DB = -66.0           # never open below this (near-silent sources)
ABS_CLOSE_DB = -72.0
DIGITAL_SILENCE_DB = -100.0   # frames at or below are gaps, not noise
NOISE_WINDOW_S = 30.0
NOISE_PERCENTILE = 10
SPLIT_VALLEY_DB = 12.0        # valley depth that separates two overlapping events
ONSET_FINE_DB = 8.0           # 1 ms blocks this far above the floor mark the onset
ONSET_RISE_DB = 6.0           # ... and this much further up measures the rise time
ONSET_RISE_MAX_MS = 120       # upper bound for the attack hidden under the noise
BED_MIN_SECONDS = 3.0         # only regions this long are checked for a raised bed
BED_RAISE_DB = 3.0            # bed must sit this far above the closing level
BED_FLAT_DB = 1.0             # ... and be this flat (std of the level) to be noise
BED_MAX_COVER = 0.5           # events on a bed cover at most this share of it
STEADY_SOURCE_DB = -50.0      # a steady source louder than this is "one sound", not "a quiet room"

# merge_gap_ms, min_separation_ms, preroll_ms, postroll_ms
PROFILES = {
    'impulse': (40, 90, 3, 15),
    'event':   (350, 600, 10, 60),
    'general': (150, 250, 5, 30),
}

# Absolute activity floor kept for callers that import it.
ACTIVITY_FLOOR_DB = -90.0

# Texture: absolute RMS floor for a stationary region (dBFS) in addition to
# the local flatness test, so digital-silence-adjacent blocks never qualify.
TEXTURE_ABS_FLOOR_DB = -70.0

# Texture initial engineering thresholds.
TEXTURE_WIN_MS = 500
TEXTURE_HOP_MS = 100
TEXTURE_RMS_STD_DB = 3.0
TEXTURE_SPEC_L1 = 0.2
TEXTURE_MIN_MS = 400


def _policy(profile):
    gap, sep, pre, post = PROFILES[profile]
    return {'version': SEGMENT_VERSION, 'profile': profile, 'frame_ms': FRAME_MS,
            'window_ms': FRAME_MS * WINDOW_HOPS, 'open_db': OPEN_DB, 'close_db': CLOSE_DB,
            'merge_gap_ms': gap, 'min_separation_ms': sep, 'preroll_ms': pre,
            'postroll_ms': post, 'split_valley_db': SPLIT_VALLEY_DB,
            'auto_release': False, 'count_targeting': False}


def _marker(flags, reason, start, end, profile):
    return {'start_frame': int(start), 'end_frame': int(end), 'score': 0.0,
            'flags': list(flags), 'diagnostics': {'reason': reason, 'profile': profile},
            'alternatives': [], 'safe_pre': 0, 'safe_tail': 0, 'profile': profile,
            'segment_version': SEGMENT_VERSION}


# ---------------------------------------------------------------------------
# Level envelope
# ---------------------------------------------------------------------------

def _highpass(rate):
    """Length in samples of the running mean that is subtracted (1/30 s)."""
    return max(1, int(rate / HIGHPASS_HZ))


def _filter_block(width, block, carry):
    """High-pass one ``[n, ch]`` block: ``y[n] = x[n] - mean(x[n-width+1 .. n])``.

    ``carry`` holds the last ``width - 1`` input samples of the previous block
    (``None`` at the start of the file), so blocks join without a seam. The
    filter is causal: nothing leaks ahead of an attack, so onset times stay
    exact; and at the very first sample the mean is the sample itself, so a DC
    offset never shows up as a click at the start of the file.
    """
    ext = block if carry is None or not len(carry) else np.concatenate([carry, block])
    lead = len(ext) - len(block)
    c = np.concatenate([np.zeros((1, ext.shape[1])), np.cumsum(ext, axis=0)])
    end = np.arange(lead, len(ext)) + 1
    lo = np.maximum(end - width, 0)
    y = block - (c[end] - c[lo]) / (end - lo)[:, None]
    keep = width - 1
    return y, (ext[len(ext) - keep:] if keep > 0 else ext[:0])


def _hop_energy(x, rate):
    """Per-hop, per-channel energy of the high-passed signal.

    ``x`` is ``[frames, channels]`` in any float dtype and is converted block by
    block, so a half-hour float32 source never becomes one float64 array.
    """
    n, ch = tuple(x.shape)
    hop = max(1, rate * FRAME_MS // 1000)
    frames = -(-n // hop)
    energy = np.zeros((frames, ch))
    width = _highpass(rate)
    carry = None
    block = hop * (1000 // FRAME_MS) * BLOCK_SECONDS
    for a in range(0, n, block):
        seg = np.asarray(x[a:a + block], dtype=np.float64)
        if not np.isfinite(seg).all():
            raise ValueError('INVALID_SIGNAL')
        y, carry = _filter_block(width, seg, carry)
        sq = y * y
        k = a // hop
        full = len(sq) // hop
        if full:
            energy[k:k + full] = sq[:full * hop].reshape(full, hop, ch).sum(axis=1)
        if len(sq) % hop:
            energy[k + full] = sq[full * hop:].sum(axis=0)
    return energy, hop


def _frame_db(energy, hop, n):
    """RMS in dBFS per frame; frame ``j`` is centred on native sample ``j*hop``.

    The window covers hops ``j-2 .. j+1``. At the file edges it is normalised by
    the samples actually present, so the first and last frames do not dip.
    RMS is taken per channel and then averaged, so anti-phase stereo survives.
    """
    frames, ch = energy.shape
    c = np.concatenate([np.zeros((1, ch)), np.cumsum(energy, axis=0)])
    idx = np.arange(frames)
    lo = np.clip(idx - WINDOW_HOPS // 2, 0, frames)
    hi = np.clip(idx + WINDOW_HOPS // 2, 0, frames)
    samples = np.minimum(hi * hop, n) - lo * hop
    mean = (c[hi] - c[lo]) / np.maximum(samples, 1)[:, None]
    rms = np.sqrt(np.maximum(mean, 0.0)).mean(axis=1)
    return 20.0 * np.log10(np.maximum(rms, 1e-8))


def _noise_floor(db, silent):
    """Rolling noise floor in dB, one value per frame.

    Frames of digital silence carry no information about the room; they are
    replaced by the overall floor of the audible frames before the rolling
    percentile, so gaps cannot pull the floor down.
    """
    ref = float(np.percentile(db[~silent], NOISE_PERCENTILE))
    filled = np.where(silent, ref, db)
    per_s = 1000 // FRAME_MS
    step = max(1, per_s // 10)                     # 100 ms resolution is plenty
    pad = (-len(filled)) % step
    blocks = np.pad(filled, (0, pad), mode='edge').reshape(-1, step)
    coarse = np.median(blocks, axis=1)
    size = int(NOISE_WINDOW_S * per_s / step) | 1
    if len(coarse) <= size:
        floor = np.full(len(coarse), np.percentile(coarse, NOISE_PERCENTILE))
    else:
        padded = np.pad(coarse, size // 2, mode='edge')
        windows = np.lib.stride_tricks.sliding_window_view(padded, size)
        floor = np.empty(len(coarse))
        chunk = 4096                                # bounds the temporary copy
        for a in range(0, len(coarse), chunk):
            floor[a:a + chunk] = np.percentile(windows[a:a + chunk], NOISE_PERCENTILE, axis=1)
    return np.repeat(floor, step)[:len(db)]


# ---------------------------------------------------------------------------
# Regions
# ---------------------------------------------------------------------------

def _regions(db, noise, silent, hold):
    """Hysteresis gate. Returns ``[(first_frame, end_frame_exclusive, floor_db)]``.

    The closing level is the floor measured where the region opened. A long
    sustained sound therefore cannot raise its own "noise floor" and close
    itself half-way through. Once open, the gate holds for ``hold`` frames: a
    part that comes back above the closing level within that time is still the
    same gesture, even if it is too quiet to have opened a region by itself.
    The same applies to a quiet lead-in just before the region.
    """
    n = len(db)
    open_thr = np.maximum(noise + OPEN_DB, ABS_OPEN_DB)
    close_thr = np.maximum(noise + CLOSE_DB, ABS_CLOSE_DB)
    loud = (db > open_thr) & ~silent
    out = []
    end = 0
    for i in np.flatnonzero(loud):
        if i < end:
            continue
        level = close_thr[i]
        above = lambda k: db[k] > level and not silent[k]
        a = int(i)
        while True:
            while a > end and above(a - 1):
                a -= 1
            back = next((k for k in range(a - 2, max(end, a - 1 - hold) - 1, -1) if above(k)), None)
            if back is None:
                break
            a = back
        b = int(i) + 1
        while True:
            while b < n and above(b):
                b += 1
            ahead = next((k for k in range(b + 1, min(n, b + hold)) if above(k)), None)
            if ahead is None:
                break
            b = ahead + 1
        out.append((a, b, float(noise[i])))
        end = b
    return out


def _merge(regions, gap_frames):
    merged = []
    for a, b, floor in regions:
        if merged and a - merged[-1][1] < gap_frames:
            merged[-1] = (merged[-1][0], b, merged[-1][2])
        else:
            merged.append((a, b, floor))
    return merged


def _unbed(db, regions, silent, hold):
    """Re-gate long regions that sit on a raised, noise-like bed.

    When the room gets louder (a fridge starts, the camera gain changes) the
    level never returns to the floor the region opened on and the region would
    run on, swallowing every event after it. Such a bed is flat like noise.
    A long sound with real movement (a rustle with a snap in it) is not flat
    and is left alone; a steady sound with nothing on top has no sub-events
    and is left alone too.
    """
    out = []
    minimum = int(BED_MIN_SECONDS * 1000 / FRAME_MS)
    for a, b, floor in regions:
        if b - a < minimum:
            out.append((a, b, floor))
            continue
        seg = db[a:b]
        bed = float(np.percentile(seg, NOISE_PERCENTILE))
        if bed < max(floor + CLOSE_DB, ABS_CLOSE_DB) + BED_RAISE_DB:
            out.append((a, b, floor))
            continue
        inner = _regions(seg, np.full(len(seg), bed), silent[a:b], hold)
        covered = np.zeros(len(seg), dtype=bool)
        for ia, ib, _ in inner:
            covered[ia:ib] = True
        rest = seg[~covered]
        if (not inner or covered.mean() > BED_MAX_COVER or len(rest) < 10
                or float(np.std(rest)) > BED_FLAT_DB):
            out.append((a, b, floor))
            continue
        out.extend((a + ia, a + ib, bed) for ia, ib, _ in inner)
    return out


def _span_minimum(values):
    """For each index the minimum since the nearest earlier value that is higher.

    One pass with a stack; used from both sides to get peak prominence.
    """
    out = np.empty(len(values))
    stack = []                       # (value, minimum of the span it closes)
    for i, v in enumerate(values.tolist()):
        low = v
        while stack and stack[-1][0] <= v:
            low = min(low, stack[-1][1])
            stack.pop()
        out[i] = low
        stack.append((v, low))
    return out


def _prominent_peaks(seg, minimum):
    """Indices of local maxima whose prominence is at least ``minimum`` dB.

    Prominence is how far a peak stands above the higher of the two valleys
    that separate it from the nearest higher level on either side (or from the
    end of ``seg``). A plateau counts once, at its first frame.
    """
    n = len(seg)
    if n < 3:
        return []
    rise = seg[1:-1] > seg[:-2]
    hold = seg[1:-1] >= seg[2:]
    candidates = np.flatnonzero(rise & hold) + 1
    if not len(candidates):
        return []
    left = _span_minimum(seg)
    right = _span_minimum(seg[::-1])[::-1]
    prominence = seg[candidates] - np.maximum(left[candidates], right[candidates])
    return [int(i) for i in candidates[prominence >= minimum]]


def _split_points(db, a, b, sep_frames):
    """Frames inside ``[a, b)`` where one region is really two events.

    A split needs two neighbouring level peaks at least ``sep_frames`` apart
    with a valley ``SPLIT_VALLEY_DB`` below both (peak prominence). A
    footstep's heel and toe, a phrase of short bursts, or the wobble of a
    sustained rustle therefore stay whole; hammer blows ringing into each
    other, or a ring followed closely by the next hit, split.
    """
    if b - a < sep_frames + 2:
        return []
    # Look a few frames beyond the region so its first and last peak are
    # measured against the quiet around them, not against the region's own
    # edge (which already sits half-way up the attack).
    lo = max(0, a - WINDOW_HOPS)
    hi = min(len(db), b + WINDOW_HOPS)
    seg = db[lo:hi]
    peaks = [k for k in _prominent_peaks(seg, SPLIT_VALLEY_DB) if a <= lo + k < b]
    cuts = []
    for left, right in zip(peaks[:-1], peaks[1:]):
        if right - left < sep_frames:
            continue
        cuts.append(lo + left + int(np.argmin(seg[left:right + 1])))
    return cuts


def _fine_onset(x, rate, sos, lo, hi, noise_db):
    """First native sample in ``[lo, hi)`` where the sound clearly starts.

    Works on 1 ms blocks and needs three consecutive blocks ``ONSET_FINE_DB``
    above the floor, so a single noise spike is not an onset. Returns
    ``(sample, rise_samples)`` or ``None`` when the sound fades in too gently
    to pin down inside the window.

    ``rise_samples`` is the time the level takes to climb a further
    ``ONSET_RISE_DB`` (double the amplitude). For a hit it is about zero. For
    a sound that fades in, the same stretch of attack lies hidden below the
    detection level, so the caller starts the cut that much earlier.
    """
    block = max(1, rate // 1000)
    ctx = min(lo, block * 20)                       # let the filter settle
    reach = min(int(x.shape[0]), hi + block * ONSET_RISE_MAX_MS)
    seg = np.asarray(x[lo - ctx:reach], dtype=np.float64)
    if len(seg) < ctx + 3 * block:
        return None
    y, _ = _filter_block(sos, seg, None)   # ``sos`` is the running-mean width
    y = y[ctx:]
    count = len(y) // block
    rms = np.sqrt((y[:count * block] ** 2).reshape(count, block, -1).mean(axis=1)).mean(axis=1)
    level = 20.0 * np.log10(np.maximum(rms, 1e-8))
    above = level > noise_db + ONSET_FINE_DB
    run = above[:-2] & above[1:-1] & above[2:]
    first = np.flatnonzero(run[:max(0, (hi - lo) // block)])
    if not len(first):
        return None
    t1 = int(first[0])
    higher = np.flatnonzero(level[t1:] > noise_db + ONSET_FINE_DB + ONSET_RISE_DB)
    rise = int(higher[0]) if len(higher) else min(count - t1, ONSET_RISE_MAX_MS)
    return lo + t1 * block, min(rise, ONSET_RISE_MAX_MS) * block


def _one_shot(x, rate, profile):
    """Events for ``general`` / ``event`` / ``impulse``. ``x`` is ``[n, ch]``."""
    n, ch = tuple(x.shape)
    gap_ms, sep_ms, pre_ms, post_ms = PROFILES[profile]
    energy, hop = _hop_energy(x, rate)
    db = _frame_db(energy, hop, n)
    silent = db <= DIGITAL_SILENCE_DB
    if silent.all():
        return [_marker(['SILENCE'], 'SILENCE', 0, 0, profile)]
    noise = _noise_floor(db, silent)
    frames = len(db)
    ms = lambda v: max(0, v * rate // 1000)
    to_frames = lambda v: max(1, -(-v // FRAME_MS))

    hold = to_frames(gap_ms)
    regions = _merge(_regions(db, noise, silent, hold), hold)
    regions = _merge(_unbed(db, regions, silent, hold), hold)
    if not regions:
        # Nothing stands out from the floor. Whether that is an empty room or
        # one continuous sound (rain, a drone) cannot be told from the level
        # curve, and guessing "one clip of the whole file" turned plain room
        # noise into a clip. Say what was found instead: the reason tells the
        # caller whether the source is loud and steady (use the ``texture``
        # profile or cut it by hand) or just background.
        steady = float(np.median(db[~silent])) >= STEADY_SOURCE_DB
        return [_marker(['NO_VALID_EVENTS', 'REFERENCE_UNCALIBRATED'],
                        'STEADY_SOURCE' if steady else 'ONLY_BACKGROUND', 0, n, profile)]

    # Region -> pieces. Each piece: (first_frame, end_frame, cut_left, cut_right, floor).
    pieces = []
    for a, b, floor in regions:
        close_level = max(floor + CLOSE_DB, ABS_CLOSE_DB)
        cuts = _split_points(db, a, b, to_frames(sep_ms))
        first, cut_left = a, False
        for v in cuts:
            if db[v] <= close_level:
                # The valley is a pause at floor level: end the piece where the
                # pause begins and start the next where it ends. A clean cut.
                left = v
                while left > first + 1 and db[left - 1] <= close_level:
                    left -= 1
                right = v + 1
                while right < b - 1 and db[right] <= close_level:
                    right += 1
                pieces.append((first, left, cut_left, False, floor))
                first, cut_left = right, False
            else:
                pieces.append((first, v, cut_left, True, floor))
                first, cut_left = v, True
        pieces.append((first, b, cut_left, False, floor))

    sos = _highpass(rate)
    limit = rate * MAX_CLIP_SECONDS
    # A split inside a region belongs right before the next attack. The valley
    # of the 40 ms envelope lies some 20 ms earlier, so look for the attack on
    # the native samples (relative to the valley level) and cut just ahead of
    # it; the ringing piece before keeps those extra milliseconds of tail.
    cut_at = {}
    for a, b, cut_left, cut_right, _floor in pieces:
        if cut_left and a not in cut_at:
            lo = a * hop
            fine = _fine_onset(x, rate, sos, lo, min(n, lo + (WINDOW_HOPS + 1) * hop), float(db[a]))
            cut_at[a] = lo if fine is None else max(lo, fine[0] - ms(pre_ms))
    events = []
    previous_end = 0
    for index, (a, b, cut_left, cut_right, noise_db) in enumerate(pieces):
        flags = ['REFERENCE_UNCALIBRATED']
        peak_db = float(np.max(db[a:b]))
        # --- start
        if cut_left:
            onset = start = max(previous_end, cut_at[a])
            safe_pre = 0
            flags += ['POSSIBLE_OVERLAP', 'BOUNDARY_UNCERTAIN']
        elif a == 0:
            onset = start = 0
            safe_pre = 0
            flags.append('SOURCE_START_BOUNDARY')
        else:
            lo = max(previous_end, (a - WINDOW_HOPS // 2 - 1) * hop, 0)
            hi = min(n, (a + WINDOW_HOPS // 2) * hop)
            fine = _fine_onset(x, rate, sos, lo, hi, noise_db) if hi > lo else None
            if fine is not None:
                # A fade-in hides as much attack below the detection level as
                # it takes to rise the next few dB; start that much earlier.
                onset = max(previous_end, fine[0] - fine[1], 0)
            else:
                onset = max(lo, (a - 1) * hop)
            start = max(previous_end, onset - ms(pre_ms), 0)
            safe_pre = onset - start
        # --- end
        if cut_right:
            end = cut_at.get(b, b * hop)
            safe_tail = 0
            flags += ['POSSIBLE_OVERLAP', 'BOUNDARY_UNCERTAIN']
        elif b >= frames:
            end = n
            safe_tail = 0
            flags.append('SOURCE_END_BOUNDARY')
        else:
            quiet = min(n, (b + WINDOW_HOPS // 2 - 1) * hop)   # level is back at the floor
            end = min(n, quiet + ms(post_ms))
            if index + 1 < len(pieces) and not pieces[index + 1][2]:
                end = min(end, max(quiet, (pieces[index + 1][0] - WINDOW_HOPS // 2 - 1) * hop))
            safe_tail = max(0, end - quiet)
        if end - start > limit:
            end = start + limit
            safe_tail = 0
            flags += ['EVENT_TRUNCATED', 'ATTACK_TAIL_RISK']
        if end <= start:
            continue
        previous_end = end
        snr = peak_db - noise_db
        score = min(1.0, max(0.0, (snr - OPEN_DB) / 30.0))
        if 'BOUNDARY_UNCERTAIN' in flags:
            score = max(0.0, score - 0.15)
        if 'SOURCE_START_BOUNDARY' in flags or 'SOURCE_END_BOUNDARY' in flags:
            score = max(0.0, score - 0.10)
        events.append({
            'start_frame': int(start), 'end_frame': int(end),
            'score': float(round(score, 6)),
            'flags': sorted(set(flags)),
            'diagnostics': {'anchor_frame': int(onset),
                            'anchor_proxy_frame': int(onset * PROXY_RATE // rate),
                            'anchor_z': float(round(snr, 3)),
                            'noise_db': float(round(noise_db, 3)),
                            'peak_db': float(round(peak_db, 3)),
                            'event_index': len(events), 'profile': profile,
                            'reason': None, 'proxy_rate': PROXY_RATE},
            'alternatives': [],
            'safe_pre': int(safe_pre), 'safe_tail': int(safe_tail),
            'profile': profile, 'segment_version': SEGMENT_VERSION})
    if not events:
        return [_marker(['NO_VALID_EVENTS', 'REFERENCE_UNCALIBRATED'],
                        'NO_VALID_EVENTS', 0, n, profile)]
    return events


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
        bands[b] = float(power[lo:min(hi, bins)].sum())
    bands[0] += float(power[:1].sum())  # DC into lowest band
    return bands / bands.sum()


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
    # ``drift[i]``: the spectrum changed too much between window i-1 and i,
    # so a stationary run must not continue across that step.
    drift = np.zeros(len(starts), dtype=bool)
    short_half = max(1, int(round(500.0 / TEXTURE_HOP_MS)))
    for i in range(len(starts)):
        lo = max(0, i - short_half); hi = min(len(starts), i + short_half + 1)
        # Absolute energy floor: blocks at/near quantisation silence never
        # qualify. Combined with the local flatness test this keeps
        # quasi-silence indistinguishable noise from being a texture region.
        if rms[i] <= TEXTURE_ABS_FLOOR_DB or not active[i]:
            continue
        if np.ptp(rms[lo:hi]) > TEXTURE_RMS_STD_DB:
            continue
        stationary[i] = True
        if i and stationary[i - 1]:
            drift[i] = (len(specs[i]) != len(specs[i - 1])
                        or float(np.abs(specs[i] - specs[i - 1]).sum()) > TEXTURE_SPEC_L1)
    # A window qualifies by its own level and flatness; the spectral test only
    # decides where a run of qualifying windows breaks. (The earlier version
    # required the previous window to be stationary already, which only the
    # very first window of a file could satisfy: a texture that began later
    # was never found.)
    regions = []
    i = 0
    min_win = max(1, int(math.ceil(TEXTURE_MIN_MS / TEXTURE_HOP_MS)))
    while i < len(starts):
        if not stationary[i]:
            i += 1; continue
        j = i
        while j + 1 < len(starts) and stationary[j + 1] and not drift[j + 1]:
            j += 1
        if j - i + 1 >= min_win:
            start_n = starts[i]
            end_n = min(n, starts[j] + win)
            regions.append({'start_frame': int(start_n), 'end_frame': int(end_n),
                            'rms_std_db': float(np.ptp(rms[i:j + 1]))})
        i = j + 1
    return regions, {'reason': None}


PROFILE_KEYS = ('general', 'event', 'impulse', 'texture')


def _texture_events(sig, rate, offset=0):
    """Stationary regions of one float64 block as event dicts (native frames)."""
    regions, tex_diag = _texture_regions(sig, rate)
    out = []
    for r in regions:
        out.append({'start_frame': int(r['start_frame']) + offset,
                    'end_frame': int(r['end_frame']) + offset,
                    'score': 0.5 if r['rms_std_db'] > TEXTURE_RMS_STD_DB * 0.75 else 0.8,
                    'flags': ['REFERENCE_UNCALIBRATED', 'TEXTURE_REGION'],
                    'diagnostics': {'rms_std_db': float(r['rms_std_db']),
                                    'profile': 'texture', 'reason': None},
                    'alternatives': [], 'safe_pre': 0, 'safe_tail': 0,
                    'profile': 'texture', 'segment_version': SEGMENT_VERSION})
    return out, tex_diag.get('reason')


def _texture(x, rate):
    """Texture profile. Long sources are scanned in chunks of
    ``ANALYSIS_MAX_SECONDS``; a region that reaches a chunk border simply ends
    there (flagged), which is harmless for picking a loop region."""
    n = int(x.shape[0])
    chunk = rate * ANALYSIS_MAX_SECONDS
    out = []
    reason = None
    for a in range(0, n, chunk):
        sig = signal(x[a:a + chunk])
        if not np.any(sig):
            continue
        events, why = _texture_events(sig, rate, a)
        reason = reason or why
        if n > chunk:
            for ev in events:
                ev['flags'] = sorted(set(ev['flags']) | {'CHUNKED_ANALYSIS'})
        out.extend(events)
    if not out:
        return [_marker(['NO_VALID_EVENTS', 'REFERENCE_UNCALIBRATED'],
                        reason or 'NO_TEXTURE_REGIONS', 0, n, 'texture')]
    for i, ev in enumerate(out):
        ev['diagnostics']['event_index'] = i
    return out


def analyze(x, rate, profile='general'):
    """Deterministic review-only proposals on native frames.

    - ``profile`` is ``general``, ``event``, ``impulse`` or ``texture``.
    - ``x`` is ``[frames, channels]`` of finite floats in any float dtype; it is
      never copied as a whole, so a long float32 source stays float32.
    - Returns a non-empty list. When there is nothing to propose it holds one
      marker entry flagged ``SILENCE``, ``NO_EVENTS`` or ``NO_VALID_EVENTS``.
    - No I/O and no release decision. Same input, same output.
    """
    if profile not in PROFILE_KEYS:
        raise ValueError('UNSUPPORTED_PROFILE')
    if type(rate) is not int or not 8000 <= rate <= 192000:
        raise ValueError('UNSUPPORTED_RATE')
    # Anything with ``shape`` and ``start:stop`` slicing will do: a NumPy array
    # or a lazy ``PcmTrack`` straight from disk. The lazy form is read block by
    # block, so analysing an hour of audio needs no more memory than a minute.
    lazy = not isinstance(x, np.ndarray) and hasattr(x, 'shape') and hasattr(x, '__getitem__')
    arr = x if (lazy or isinstance(x, np.ndarray)) else np.asarray(x)
    shape = tuple(arr.shape)
    if len(shape) != 2 or shape[1] < 1 or (not lazy and arr.dtype.kind not in 'fiu'):
        raise ValueError('INVALID_SIGNAL')
    n = shape[0]
    if n == 0:
        return [_marker(['NO_EVENTS', 'EMPTY_SIGNAL'], 'EMPTY_SIGNAL', 0, 0, profile)]
    if not lazy:
        if n <= rate * ANALYSIS_MAX_SECONDS and not np.isfinite(arr).all():
            raise ValueError('INVALID_SIGNAL')
        if not np.any(arr):
            return [_marker(['SILENCE'], 'SILENCE', 0, 0, profile)]
    # (A lazy source is checked for non-finite values and silence while it is
    # streamed: ``_hop_energy`` rejects NaN/Inf per block, and a source without
    # any signal has no frame above the digital-silence level.)
    if profile == 'texture':
        return _texture(arr, rate)
    return _one_shot(arr, rate, profile)


def propose(native, rate, profile='general', *, z_threshold=4.0, max_seconds=60):
    """Compat wrapper (kit ``helpers/segment.propose``) over ``analyze``.

    Keeps the kit's argument checks and result shape. ``z_threshold`` is
    validated for compatibility but has no effect on segment_v2, which gates on
    level above the noise floor rather than on a robust-z onset score.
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
    if 'SILENCE' in top['flags']:
        return {'proposals': [], 'boundary_review': [], 'reason': 'SILENCE'}
    if 'NO_VALID_EVENTS' in top['flags'] or 'EMPTY_SIGNAL' in top['flags']:
        return {'proposals': [], 'boundary_review': [],
                'reason': top['diagnostics'].get('reason') or 'NO_VALID_EVENTS'}
    proposals = [{'start_frame': int(ev['start_frame']),
                  'end_frame_exclusive': int(ev['end_frame']),
                  'anchor_proxy_frame': ev['diagnostics'].get('anchor_proxy_frame'),
                  'review_codes': list(ev['flags'])} for ev in events]
    return {'proposals': proposals, 'boundary_review': [], 'reason': None}
