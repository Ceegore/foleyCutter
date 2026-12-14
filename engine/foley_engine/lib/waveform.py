"""Bounded per-channel min/max peaks for waveform viewport; no renderer PCM.
Caller owns decoded source, authorization, cache and multi-level storage.
"""
import numpy as np
from .dsp import signal


def peaks(audio, start, end, bins, *, max_bins=4096):
    x=np.asarray(audio)
    if x.ndim!=2 or x.shape[1] not in (1,2): raise ValueError('BAD_CHANNELS')
    if any(type(n) is not int for n in (start,end,bins,max_bins)) or not 0<=start<end<=len(x) or not 1<=bins<=max_bins<=4096:
        raise ValueError('BAD_VIEWPORT')
    count=min(bins,end-start)
    edges=[start+i*(end-start)//count for i in range(count+1)]
    # Work in blocks; no second full-track allocation or averaging away transients.
    result=[]
    for lo,hi in zip(edges,edges[1:]):
        block=signal(x[lo:hi]); result.append({'start_frame':lo,'end_frame_exclusive':hi,
            'min':block.min(axis=0).tolist(),'max':block.max(axis=0).tolist()})
    return result
