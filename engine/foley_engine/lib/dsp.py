"""Pure DSP reference; [frames,channels]; no I/O, no hidden processing."""
import math
import numpy as np
from scipy.signal import resample_poly


def signal(x):
    x = np.asarray(x, dtype=np.float64)
    if x.ndim != 2 or min(x.shape) < 1 or not np.isfinite(x).all():
        raise ValueError('INVALID_SIGNAL')
    return x


def resample(x, in_rate, out_rate):
    x = signal(x)
    if any(type(r) is not int or r <= 0 for r in (in_rate, out_rate)):
        raise ValueError('BAD_RATE')
    if in_rate == out_rate:
        return x.copy()
    gcd = math.gcd(in_rate, out_rate)
    y = resample_poly(x, out_rate//gcd, in_rate//gcd, axis=0, window=('kaiser',5.0), padtype='constant')
    if len(y) != (len(x)*out_rate+in_rate-1)//in_rate:
        raise ValueError('RESAMPLE_LENGTH')
    return signal(y)


def fades(x, start_frames, end_frames):
    """Caller has proved safe pre/tail regions; this never chooses them."""
    y = signal(x).copy()
    if any(type(n) is not int or n < 0 for n in (start_frames,end_frames)) or start_frames+end_frames >= len(y):
        raise ValueError('FADE_BOUNDS')
    if start_frames:
        y[:start_frames] *= np.linspace(0,1,start_frames)[:,None]
    if end_frames:
        weights = np.array([0.]) if end_frames == 1 else np.linspace(1,0,end_frames)
        y[-end_frames:] *= weights[:,None]
    return y


def loop(x, crossfade_frames):
    x = signal(x)
    n, l = len(x), crossfade_frames
    if type(l) is not int or l < 0 or l == 1 or (l and 2*l >= n):
        raise ValueError('LOOP_BOUNDS')
    if not l:
        return x.copy()
    w = np.linspace(0,1,l)[:,None]
    return np.concatenate([x[l:n-l], (1-w)*x[n-l:]+w*x[:l]], axis=0)


def quantize(x, bits):
    """Explicit nearest-even; reject unrepresentable result; dither off."""
    x = signal(x)
    if bits not in (16,24):
        raise ValueError('BIT_DEPTH')
    scale = 2**(bits-1)
    # Reject actual overrange before multiplying, even if rounding would hide it.
    if x.min() < -1 or x.max() >= 1:
        raise ValueError('OVER_RANGE')
    q = np.rint(x*scale)
    if q.min() < -scale or q.max() > scale-1:
        raise ValueError('QUANTIZATION_OVER_RANGE')
    if not np.any(q):
        raise ValueError('DIGITAL_SILENCE')
    return q.astype(np.int32)


def pcm_bytes(q, bits):
    q = np.asarray(q)
    if bits not in (16,24) or q.ndim != 2 or not q.size or q.dtype.kind not in 'iu':
        raise ValueError('INVALID_PCM')
    scale = 2**(bits-1)
    if int(q.min()) < -scale or int(q.max()) >= scale:
        raise ValueError('PCM_OVER_RANGE')
    if bits == 16:
        return q.astype('<i2').tobytes()
    if bits == 24:
        u = q.astype('<i4').view(np.uint8).reshape(-1,4)
        return u[:,:3].copy().tobytes()
    raise ValueError('BIT_DEPTH')


def mono_energy_loss_db(x):
    x = signal(x)
    if x.shape[1] != 2:
        raise ValueError('STEREO_REQUIRED')
    energy = float(np.mean(x*x))
    mono = float(np.mean(np.mean(x, axis=1)**2))
    return 10*math.log10(max(mono,1e-20)/max(energy,1e-20))
