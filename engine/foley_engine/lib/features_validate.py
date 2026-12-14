"""Helpers validating geometry and finite-bound contract for P3 features.

Feature frames are index-anchored at ``j*hop`` in padded coordinates; usable
analysis time centres are documented in segment.py. This module only asserts
structural invariants and is not a UI/QC gate.
"""
import numpy as np


def validate_features(centers, rms, flux, rise, hop, window, native_frames):
    if hop < 1 or window < 4:
        raise ValueError('BAD_FEATURE_CONFIG')
    if centers.ndim != 1 or rms.shape != centers.shape or flux.shape != centers.shape:
        raise ValueError('FEATURE_SHAPE')
    if rise.shape[0] != centers.shape[0]:
        raise ValueError('FEATURE_SHAPE')
    if len(centers) and centers[0] != 0:
        raise ValueError('FEATURE_ANCHOR')
    if len(centers) > 1 and not np.all(np.diff(centers) == hop):
        raise ValueError('FEATURE_STEP')
    # Last usable frame centre must stay within native bounds. Anchor j*hop
    # has centre j*hop + window//2 - window//2 = j*hop after padding.
    if len(centers):
        last = int(centers[-1])
        if last > native_frames:
            raise ValueError('FEATURE_BEYOND_TRACK')
    if not (np.isfinite(rms).all() and np.isfinite(flux).all() and np.isfinite(rise).all()):
        raise ValueError('NONFINITE_FEATURE')
    return True
