"""Pure P3/P8 recipe reference. Reuses dsp.py; never grants review or export.
Native bounds are half-open; fade/crossfade counts refer to output-rate frames.
"""
import math
import hashlib
import numpy as np
from . import dsp
from .contracts import interval, canonical_hash, MAX_CLIP_SECONDS  # noqa: F401 - re-exported

VERSION = 'format-reference-v1'
DEFAULT = dict(container='wav', bits=24, rate='48000', channels='native',
               dc_remove=False, fade_in=0, fade_out=0, safe_pre=0, safe_tail=0,
               mode='one_shot', crossfade=0, peak_target_mdb=None)


def recipe(**overrides):
    value = {**DEFAULT, **overrides}
    validate(value)
    return value


def validate(r):
    if type(r) is not dict or set(r) != set(DEFAULT):
        raise ValueError('RECIPE_KEYS')
    if (r['container'] not in ('wav', 'flac') or type(r['bits']) is not int
            or r['bits'] not in (16,24) or r['rate'] not in ('native','48000')
            or r['channels'] not in ('native','mono') or type(r['dc_remove']) is not bool
            or r['mode'] not in ('one_shot','loop')):
        raise ValueError('RECIPE_ENUM')
    for key in ('fade_in','fade_out','safe_pre','safe_tail','crossfade'):
        if type(r[key]) is not int or not 0 <= r[key] <= 2880000:
            raise ValueError('RECIPE_FRAMES:'+key)
    if r['peak_target_mdb'] is not None and (type(r['peak_target_mdb']) is not int or not -60000 <= r['peak_target_mdb'] <= -3000):
        raise ValueError('RECIPE_GAIN')
    if r['mode']=='loop' and any(r[k] for k in ('fade_in','fade_out','safe_pre','safe_tail')):
        raise ValueError('LOOP_WITH_FADE')
    if r['mode']=='one_shot' and r['crossfade']:
        raise ValueError('ONESHOT_WITH_CROSSFADE')


def dec(value):
    """Finite round-trippable float as a string, canonical JSON remains integer/string based."""
    v = float(value)
    if not math.isfinite(v):
        raise ValueError('NONFINITE_METRIC')
    return format(v, '.17g')


def measurements(x):
    return {'peak': [dec(v) for v in np.max(np.abs(x), axis=0)],
            'rms': [dec(v) for v in np.sqrt(np.mean(x*x, axis=0))],
            'dc': [dec(v) for v in np.mean(x, axis=0)],
            'aggregate_peak': dec(np.max(np.abs(x)))}


def seam(x):
    if len(x)<2:
        raise ValueError('LOOP_TOO_SHORT')
    jump = x[0]-x[-1]
    return {'wrap_jump_peak': dec(np.max(np.abs(jump))),
            'wrap_slope_change_peak': dec(max(np.max(np.abs(jump-(x[-1]-x[-2]))),
                                              np.max(np.abs((x[1]-x[0])-jump)))),
            'internal_step_peak': dec(np.max(np.abs(np.diff(x,axis=0))))}


def apply(audio, rate, start, end, r):
    """Render ``audio[start:end]``. ``audio`` is ``[frames, channels]``: a real
    array or a lazy ``PcmTrack``. Only the cut is loaded and validated, so the
    source may be as long as the import allows; the limit applies to the cut.
    """
    validate(r)
    if type(rate) is not int or not 8000 <= rate <= 96000:
        raise ValueError('REFERENCE_RATE')
    shape = getattr(audio, 'shape', None)
    if shape is None:
        audio = np.asarray(audio)
        shape = audio.shape
    if len(shape) != 2 or min(shape) < 1:
        raise ValueError('INVALID_SIGNAL')
    if shape[1] not in (1,2):
        raise ValueError('REFERENCE_TRACK_LIMIT')
    interval(start,end,shape[0])
    if end-start > rate*MAX_CLIP_SECONDS:
        raise ValueError('CLIP_TOO_LONG')
    x = np.array(dsp.signal(audio[start:end]), dtype=np.float64, copy=True)
    if not np.any(x):
        raise ValueError('DIGITAL_SILENCE')
    warnings = ['SEMANTIC_QUALITY_NOT_CHECKED']
    ops = [{'type':'slice','start_frame':start,'end_frame_exclusive':end}]
    source_metrics = measurements(x)
    if np.max(np.abs(x))>=1:
        warnings.append('SOURCE_PEAK_REVIEW')
    if np.max(np.abs(np.mean(x,axis=0)))>0.005:
        warnings.append('DC_REVIEW')
    if r['dc_remove']:
        means = np.mean(x,axis=0)
        x -= means
        ops.append({'type':'dc_remove','means':[dec(v) for v in means]})
    if r['channels']=='mono' and x.shape[1]==2:
        loss=dsp.mono_energy_loss_db(x)
        if loss < -12:
            warnings.append('CHANNEL_CANCEL')
        x=np.mean(x,axis=1,keepdims=True)
        ops.append({'type':'mono_average','energy_loss_db':dec(loss)})
    out_rate=rate if r['rate']=='native' else 48000
    before=len(x)
    if out_rate!=rate:
        x=dsp.resample(x,rate,out_rate)
        ops.append({'type':'resample','in_rate':rate,'out_rate':out_rate,
                    'input_frames':before,'output_frames':len(x),
                    'window':'kaiser_5.0','pad':'constant','axis':0})
    pre_loop_frames=len(x)
    if r['mode']=='loop':
        if len(x)<2:
            raise ValueError('LOOP_TOO_SHORT')
        # Blend law follows the material: linear for a seam that joins the same
        # waveform, power-compensated for unrelated material (most textures),
        # so the loop does not dip in level once per repeat.
        seam_r=dsp.seam_correlation(x,r['crossfade']) if r['crossfade'] else 1.0
        x=dsp.loop(x,r['crossfade'],seam_r)
        ops.append({'type':'loop','crossfade_frames':r['crossfade'],
                    'input_frames':pre_loop_frames,'output_frames':len(x),
                    'algorithm':'power_compensated_v1','correlation':dec(seam_r)})
        warnings.append('LOOP_SEAM_REVIEW')
    else:
        a,b=r['fade_in'],r['fade_out']
        if r['safe_pre']>len(x) or r['safe_tail']>len(x):
            raise ValueError('FADE_SAFE_REGION_BOUNDS')
        # The requested fades are applied as requested. The safe regions (frames
        # known to hold no wanted sound) never shorten a fade; they only decide
        # whether the fade touches the sound and therefore needs a listen.
        aa,bb=a,b
        if len(x)<=2 or aa+bb>=len(x):
            aa=bb=0
        if (a,b)!=(aa,bb) or a>r['safe_pre'] or b>r['safe_tail']:
            warnings.append('ATTACK_TAIL_RISK')
        if len(x)<=2:
            warnings.append('SHORT_CLIP_REVIEW')
        if aa or bb:
            x=dsp.fades(x,aa,bb)
        ops.append({'type':'fade','requested':[a,b],'applied':[aa,bb],
                    'safe_regions':[r['safe_pre'],r['safe_tail']]})
    peak=float(np.max(np.abs(x)))
    if peak==0:
        raise ValueError('DIGITAL_SILENCE')
    gain_db=0.0
    full_scale=(2**(r['bits']-1)-1)/2**(r['bits']-1)
    if r['peak_target_mdb'] is not None:
        wanted=r['peak_target_mdb']/1000-20*math.log10(peak)
        gain_db=min(12.0,wanted)
        if wanted>12.0:
            # Target not reached: say so instead of handing over a quiet file.
            warnings.append('GAIN_LIMITED')
        x=x*10**(gain_db/20)
    else:
        # Representable range is [-1, full_scale]. Resampling overshoot, DC
        # removal or a float/lossy source above 0 dBFS can leave it; quantising
        # would then be impossible. Attenuate just enough and report it. A
        # source that only touches -1.0 stays bit-exact.
        over=max(float(x.max())/full_scale,-float(x.min()))
        if over>1:
            gain_db=-20*math.log10(over)
            x=x/over
            np.clip(x,-1.0,full_scale,out=x)
            warnings.append('OVER_RANGE_ATTENUATED')
    ops.append({'type':'gain','enabled':r['peak_target_mdb'] is not None,
                'target_mdb':r['peak_target_mdb'],'cap_mdb':12000,'applied_db':dec(gain_db)})
    q=dsp.quantize(x,r['bits'])
    final=q.astype(np.float64)/(2**(r['bits']-1))
    if np.max(np.abs(final))<0.001:
        warnings.append('QUIET_REVIEW')
    ops.append({'type':'quantize','bits':r['bits'],'rounding':'nearest_even','dither':'off'})
    trace={'version':VERSION,'recipe_hash':canonical_hash({'version':VERSION,'recipe':r}),
           'operations':ops,'sample_rate':out_rate,'channels':q.shape[1],
           'frames':len(q),'pcm_sha256':hashlib.sha256(dsp.pcm_bytes(q,r['bits'])).hexdigest(),'source_metrics':source_metrics,'final_metrics':measurements(final),
           'seam':seam(final) if r['mode']=='loop' else None,
           'warnings':sorted(set(warnings)),'semantic':'not_checked','review':'unreviewed'}
    return q,trace
