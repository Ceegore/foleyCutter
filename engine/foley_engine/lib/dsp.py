"""Pure DSP reference; [frames,channels]; no I/O, no hidden processing."""
import math
import numpy as np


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
    # Imported here, not at module level: SciPy's signal package pulls in most
    # of SciPy (hundreds of files, >100 MB of native code). Loading that in
    # every engine process cost seconds on a healthy machine and minutes on a
    # busy one, although a 48 kHz source rendered at 48 kHz never resamples.
    from scipy.signal import resample_poly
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


def seam_correlation(x, crossfade_frames):
    """How alike the two stretches are that a loop crossfade blends: the last
    ``crossfade_frames`` and the first ``crossfade_frames`` of ``x``.

    1.0 = the same waveform (a hum, a tone), 0.0 = unrelated (rain, cloth,
    room tone - most foley textures). Negative values are clamped to 0.
    """
    x = signal(x)
    n, l = len(x), crossfade_frames
    if type(l) is not int or l < 2 or 2*l >= n:
        raise ValueError('LOOP_BOUNDS')
    tail, head = x[n-l:], x[:l]
    power = float(np.sum(tail*tail))*float(np.sum(head*head))
    if power <= 0:
        return 1.0
    return float(min(1.0, max(0.0, float(np.sum(tail*head))/math.sqrt(power))))


def loop(x, crossfade_frames, correlation=1.0):
    """Loop by crossfading the tail into the head; output is ``n - l`` frames.

    With ``correlation=1.0`` the blend is the plain linear crossfade. That is
    right when tail and head are the same waveform. For unrelated material it
    is not: two uncorrelated signals at half gain each add up to 3 dB less
    power, so the loop dips audibly once per repeat. Passing the measured
    ``seam_correlation`` divides the blend by the gain the mix would have for
    that correlation, which keeps the level constant through the seam. The
    weights are still 1 and 0 at the ends, so the wrap stays continuous.
    """
    x = signal(x)
    n, l = len(x), crossfade_frames
    if type(l) is not int or l < 0 or l == 1 or (l and 2*l >= n):
        raise ValueError('LOOP_BOUNDS')
    if not isinstance(correlation, (int, float)) or isinstance(correlation, bool) \
            or not 0.0 <= float(correlation) <= 1.0:
        raise ValueError('LOOP_CORRELATION')
    if not l:
        return x.copy()
    w = np.linspace(0,1,l)[:,None]
    blend = (1-w)*x[n-l:]+w*x[:l]
    if correlation < 1.0:
        blend = blend/np.sqrt((1-w)**2+w**2+2*w*(1-w)*float(correlation))
    return np.concatenate([x[l:n-l], blend], axis=0)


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
    if bits == 24:
        u = q.astype('<i4').view(np.uint8).reshape(-1,4)
        return u[:,:3].copy().tobytes()
    return q.astype('<i2').tobytes()


def mono_energy_loss_db(x):
    x = signal(x)
    if x.shape[1] != 2:
        raise ValueError('STEREO_REQUIRED')
    energy = float(np.mean(x*x))
    mono = float(np.mean(np.mean(x, axis=1)**2))
    return 10*math.log10(max(mono,1e-20)/max(energy,1e-20))
