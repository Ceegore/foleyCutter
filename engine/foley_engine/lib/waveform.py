"""Bounded per-channel min/max peaks for waveform viewport; no renderer PCM.
Caller owns decoded source, authorization, cache and multi-level storage.
"""
import numpy as np
from .dsp import signal


BLOCK_FRAMES = 1 << 20


def peaks(audio, start, end, bins, *, max_bins=4096):
    # Ein PcmTrack bleibt lazy: es wird immer nur ein Block geladen.
    x=audio if hasattr(audio,'read_native') else np.asarray(audio)
    if x.ndim!=2 or x.shape[1] not in (1,2): raise ValueError('BAD_CHANNELS')
    if any(type(n) is not int for n in (start,end,bins,max_bins)) or not 0<=start<end<=len(x) or not 1<=bins<=max_bins<=4096:
        raise ValueError('BAD_VIEWPORT')
    count=min(bins,end-start)
    edges=np.array([start+i*(end-start)//count for i in range(count+1)],dtype=np.int64)
    # Der Ausschnitt wird in grossen Bloecken gelesen und je Block auf die Bins
    # verteilt. Ein Lesezugriff je Bin kostete bei einem lazy Track ein
    # Dateioeffnen pro Bildspalte: Sekunden fuer eine einzige Ansicht.
    low=high=None
    for at in range(start,end,BLOCK_FRAMES):
        stop=min(end,at+BLOCK_FRAMES)
        block=signal(x[at:stop])
        if low is None:
            low=np.full((count,block.shape[1]),np.inf,dtype=np.float64)
            high=np.full((count,block.shape[1]),-np.inf,dtype=np.float64)
        # Bins, die diesen Block beruehren; jedes hat mindestens einen Frame.
        first=int(np.searchsorted(edges,at,side='right'))-1
        last=int(np.searchsorted(edges,stop,side='left'))-1
        offsets=np.maximum(edges[first:last+1],at)-at
        # Kein Mitteln: Transienten bleiben als Minimum und Maximum erhalten.
        np.minimum(low[first:last+1],np.minimum.reduceat(block,offsets,axis=0),out=low[first:last+1])
        np.maximum(high[first:last+1],np.maximum.reduceat(block,offsets,axis=0),out=high[first:last+1])
    return [{'start_frame':int(lo),'end_frame_exclusive':int(hi),
        'min':mn.tolist(),'max':mx.tolist()}
        for lo,hi,mn,mx in zip(edges[:-1],edges[1:],low,high)]
