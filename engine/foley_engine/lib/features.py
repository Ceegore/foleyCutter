"""Whole-track feature reference for P3a/P3b, vectorized and bounded in memory.

Public API preserved: ``features(x, window, hop)`` returning
``(centers, rms_db, flux, rise_db)`` on proxy frames.

Semancy:
- analysis window is symmetric around frame centre via explicit zero padding
  ``(window//2, window-window//2)`` (documented double-sided pad only once),
- frame j maps to proxy-time ``j*hop`` and its centre is ``j*hop + window//2``
  only relative to padded data; anchors consumed downstream are described
  there. The returned ``centers`` are the analysis frame anchor indices
  ``0, hop, 2*hop, ...`` clipped to ``len(x)`` exactly as before,
- RMS from ``sqrt(mean(x*x))`` per channel then mean over channels (RMS from
  mean energy), not ``|L+R|``, so anti-phase stereo survives,
- spectral flux from positive log1p magnitude difference of the windowed
  per-channel rfft, mean over bins, then mean over channels; first frame
  compared to zero reference (detect frame-0 attack),
- no additional library padding/center is applied; no clipping of peaks >1 FS.
"""
import math
import numpy as np


def _signal(x):
    a = np.asarray(x, dtype=np.float64)
    if a.ndim != 2 or min(a.shape) < 1 or not np.isfinite(a).all():
        raise ValueError('INVALID_SIGNAL')
    return a


def _pad(x, window):
    # Symmetric window around each frame anchor: left window//2, right
    # window-window//2 so total padded length covers frame anchors up to
    # len(x)-hop. Explicit once; callers must not pad again.
    left = window // 2
    right = window - left
    return np.pad(x, ((left, right), (0, 0)), mode='constant')


def _validate(window, hop):
    if type(window) is not int or type(hop) is not int or window < 4 or hop < 1:
        raise ValueError('BAD_FEATURE_CONFIG')


def _frame_starts(n, window, hop, max_memory_bytes):
    """Chunk starts along the padded array so each block stays bounded."""
    if n <= 0:
        return 0
    per_frame = float(window + 2 * window * 8)
    budget = max(1024 * 1024, int(max_memory_bytes))
    per_block = max(1, int(budget // per_frame))
    return per_block


def features(x, window=512, hop=120, *, max_memory_bytes=64 * 1024 * 1024):
    x = _signal(x)
    _validate(window, hop)
    if type(max_memory_bytes) is not int or max_memory_bytes < 1024:
        raise ValueError('BAD_FEATURE_CONFIG')
    n = len(x)
    channels = x.shape[1]
    centers = np.arange(0, n, hop, dtype=np.int64)
    frames = len(centers)
    rms = np.empty(frames, dtype=np.float64)
    flux = np.empty(frames, dtype=np.float64)
    if frames == 0:
        return centers, rms, flux, np.zeros(0)
    hann = np.hanning(window)
    scale = 2.0 / float(hann.sum())
    padded = _pad(x, window)
    # Per-channel magnitude reference for spectral flux (previous frame).
    previous = None
    per_block = _frame_starts(n, window, hop, max_memory_bytes)
    floor = 1e-8
    for b0 in range(0, frames, per_block):
        b1 = min(frames, b0 + per_block)
        idx = centers[b0:b1]
        # Gather block: shape [nblock, window, channels]
        offsets = np.arange(window)
        block = padded[idx[:, None] + offsets[None, :]]
        # RMS from mean energy per channel then mean over channels.
        energy = np.mean(block * block, axis=1)  # [nblock, channels]
        rms_block = 20.0 * np.log10(np.maximum((energy ** 0.5).mean(axis=1), floor))
        # Spectral flux: per channel rfft of windowed block, log1p magnitude.
        spec = np.fft.rfft(block * hann[None, :, None], axis=1)
        mag = np.log1p(np.abs(spec) * scale)  # [nblock, bins, channels]
        if previous is None:
            ref = np.zeros_like(mag[:1])
        else:
            ref = np.concatenate([previous[None, ...], mag[:-1]], axis=0)
        diff = np.maximum(mag - ref, 0.0)
        flux_block = diff.mean(axis=(1, 2))
        rms[b0:b1] = rms_block
        flux[b0:b1] = flux_block
        previous = mag[-1].copy()
        del block, spec, mag, diff
    rise = np.maximum(0.0, np.diff(rms, prepend=-160.0))
    if not np.isfinite(rms).all() or not np.isfinite(flux).all() or not np.isfinite(rise).all():
        raise ValueError('NONFINITE_FEATURE')
    return centers, rms, flux, rise
