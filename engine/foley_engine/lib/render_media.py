"""Trusted short-track file adapter for the common render recipe (not product export).
Parent is a verified P1 decoded track. No renderer-supplied paths; private staging only.
"""
import datetime as dt
import hashlib
import sys
from collections import OrderedDict
from pathlib import Path
from threading import Lock
import uuid
import wave
from importlib import metadata as _metadata
import numpy as np
from . import dsp, render_recipe
from .contracts import canonical_hash, sha256_file, strict_json, tool_sha256
from .media import LIMIT_BYTES, run, streams, SCHEMA, write_json
from .pcm_track import PcmTrack
from .provenance_p1 import load_schema, verify
from .publication import regular
from .verify_members import member_name

SCHEMA_FORMAT = Path(__file__).resolve().parents[2]/'schemas/render.format-reference.schema.json'
# The parent is a whole decoded source (up to the import budget); only the cut
# is ever loaded. The encoded output is one cut of at most MAX_CLIP_SECONDS.
LIMIT = LIMIT_BYTES
ENCODED_LIMIT = 1024**3
_PARENT_CACHE_MAX = 32
_PARENT_CACHE = OrderedDict()
_PARENT_CACHE_LOCK = Lock()


_VERSION_CACHE = {}


def _ffmpeg_version(ff):
    """First line of ``ffmpeg -version``, asked once per unchanged binary.

    Every render and every verification needs it. Launching FFmpeg each time
    cost several process starts per clip, and on a busy machine a single slow
    start aborted a whole export through the probe timeout.
    """
    key=(str(ff),tool_sha256(ff))
    if key not in _VERSION_CACHE:
        _VERSION_CACHE.clear()
        _VERSION_CACHE[key]=run(ff,'-version',timeout=120).decode().splitlines()[0]
    return _VERSION_CACHE[key]


def _scipy_version():
    """SciPy's version from package metadata: the receipt records it, but the
    package itself is only loaded when a render really resamples."""
    try:
        return _metadata.version('scipy')
    except _metadata.PackageNotFoundError:
        import scipy
        return scipy.__version__


def tool_info(ff,fp):
    return {'ffmpeg_version':_ffmpeg_version(ff),
            'ffmpeg_sha256':tool_sha256(ff),'ffprobe_sha256':tool_sha256(fp),
            'python':sys.version.split()[0],'numpy':np.__version__,'scipy':_scipy_version(),
            'recipe_code_sha256':sha256_file(render_recipe.__file__),
            'dsp_code_sha256':sha256_file(dsp.__file__),
            'adapter_sha256':sha256_file(__file__)}


def observe_track(fp,track):
    """Format facts of a decoded track without decoding it.

    FFprobe and the RIFF header must agree; the frame count comes from the data
    chunk. Sample values are covered by the SHA-256 that ``verify`` compares
    with the import-time provenance, so a second full decode proves nothing new.
    """
    s=streams(fp,track,'wav')
    if len(s)!=1 or s[0]['codec_type']!='audio':
        raise ValueError('EXPECTED_PCM_TRACK')
    st=s[0]; view=PcmTrack(track)
    if (int(st['sample_rate']),int(st['channels']),st['codec_name'])!=(view.rate,view.channels,view.codec()):
        raise ValueError('ACTUAL_AUDIO_MISMATCH:header')
    if view.frames<1:
        raise ValueError('REFERENCE_DURATION_OR_SIGNAL_LIMIT')
    return {'container':'wav','codec':st['codec_name'],'sample_rate':view.rate,
            'channels':view.channels,'frames':view.frames},view


def parent(track,sidecar,ff,fp,source=None):
    """Verified parent track as ``(info, lazy PcmTrack, source_status)``.

    The full check (schema, provenance, SHA-256 of the whole track) runs once
    per unchanged file; later cuts from the same source reuse it. Identity is
    path + size + mtime + inode of the track plus the sidecar hash, the same
    trust model as the tool hash cache: project artefacts are engine-owned and
    never rewritten in place. A requested source check is never cached.
    """
    track,sidecar=Path(track),Path(sidecar)
    st=regular(track)
    if st.st_size>LIMIT or regular(sidecar).st_size>1024**2:
        raise ValueError('REFERENCE_FILE_LIMIT')
    if sidecar.name!=track.name+'.provenance.json':
        raise ValueError('PARENT_SIDECAR_PATH')
    raw=sidecar.read_bytes()
    key=(str(track.resolve()),int(st.st_dev),int(st.st_ino),int(st.st_size),int(st.st_mtime_ns),
         hashlib.sha256(raw).hexdigest(),str(ff),str(fp))
    if source is None:
        with _PARENT_CACHE_LOCK:
            hit=_PARENT_CACHE.get(key)
            if hit is not None:
                _PARENT_CACHE.move_to_end(key)
        if hit is not None:
            return dict(hit[0]),PcmTrack(track),hit[1]
    meta=strict_json(raw)
    if meta['artifact_type']!='decoded_track':
        raise ValueError('AUTHORITATIVE_TRACK_REQUIRED')
    observed,x=observe_track(fp,track)
    verified=verify(meta,load_schema(SCHEMA),track,observed,source_path=source)
    info={'artifact_id':meta['artifact_id'],'audio_sha256':meta['output']['sha256'],
          'sidecar_sha256':sha256_file(sidecar),'source_sha256':meta['source']['sha256'],
          'source_basename':meta['source']['original_basename'],'source_stream_index':meta['source']['stream_index'],
          'project_id':meta['project_id'],'assignment_id':meta['assignment_id'],
          'sample_rate':observed['sample_rate'],'channels':observed['channels'],'frames':observed['frames'],
          'decode_operation_id':meta['operations'][0]['operation_id']}
    if source is None:
        with _PARENT_CACHE_LOCK:
            _PARENT_CACHE[key]=(dict(info),verified['source'])
            _PARENT_CACHE.move_to_end(key)
            while len(_PARENT_CACHE)>_PARENT_CACHE_MAX:
                _PARENT_CACHE.popitem(last=False)
    return info,x,verified['source']


def check_basename(path,container):
    # The caller chooses a reserved name. Single safe basename; no directory traversal.
    if Path(path.name).suffix!='.'+container or '/' in path.name or '\\' in path.name:
        raise ValueError('FORMAT_FILENAME')
    member_name(path.name)


def inspect_encoded(ff,fp,path,r,trace,expected):
    path=Path(path); check_basename(path,r['container'])
    if regular(path).st_size>ENCODED_LIMIT:
        raise ValueError('REFERENCE_FILE_LIMIT')
    s=streams(fp,path,r['container'])
    if len(s)!=1 or s[0]['codec_type']!='audio':
        raise ValueError('ENCODE_STREAM_COUNT')
    st=s[0]; bits=r['bits']; codec='pcm_s'+str(bits)+'le' if r['container']=='wav' else 'flac'
    actual_bits=int(st.get('bits_per_raw_sample') or st.get('bits_per_sample') or 0)
    if (st['codec_name'],int(st['sample_rate']),st['channels'],actual_bits)!=(codec,trace['sample_rate'],trace['channels'],bits):
        raise ValueError('ENCODE_FORMAT_MISMATCH')
    raw=run(ff,'-nostdin','-v','error','-xerror','-protocol_whitelist','file',
            '-format_whitelist',r['container'],'-i',path,'-map','0:a:0',
            '-t',str(render_recipe.MAX_CLIP_SECONDS+1),
            '-c:a','pcm_s'+str(bits)+'le','-f','s'+str(bits)+'le','pipe:1',timeout=180)
    # ``expected`` is the replayed PCM. Without a replay (file rendered by another
    # engine build) the PCM hash recorded in the receipt pins the samples.
    same=(raw==expected) if expected is not None else (
        hashlib.sha256(raw).hexdigest()==trace.get('pcm_sha256'))
    if not same or len(raw)!=trace['frames']*trace['channels']*(bits//8):
        raise ValueError('PCM_ROUNDTRIP_MISMATCH')
    return {'filename':path.name,'sha256':sha256_file(path),'size_bytes':path.stat().st_size,
            'container':r['container'],'codec':codec,'bits':bits,'sample_rate':trace['sample_rate'],
            'channels':trace['channels'],'frames':trace['frames']}


def encoding(r):
    if r['container']=='wav':
        return {'writer':'python_wave','format':'signed_pcm_le','sample_width_bytes':r['bits']//8}
    return {'writer':'ffmpeg','format':'flac','input_format':f"s{r['bits']}le",'sample_fmt':'s16' if r['bits']==16 else 's32',
            'bits_per_raw_sample':r['bits'],'compression_level':5}


def encode(ff,path,r,trace,raw):
    if path.exists() or path.is_symlink():
        raise FileExistsError(path)
    if r['container']=='wav':
        with path.open('xb') as f:
            with wave.open(f,'wb') as w:
                w.setnchannels(trace['channels']); w.setsampwidth(r['bits']//8)
                w.setframerate(trace['sample_rate']); w.writeframes(raw)
            if len(raw)%2:
                # RIFF: a chunk with an odd size is followed by one pad byte that
                # counts towards the RIFF size but not the chunk size. Python's
                # ``wave`` leaves it out (24-bit mono with an odd frame count);
                # strict readers then see a truncated file.
                f.seek(0,2); f.write(b'\x00')
                size=f.tell()-8
                f.seek(4); f.write(size.to_bytes(4,'little'))
    else:
        # Send explicitly quantized signed integer samples. No float requantization.
        import subprocess
        e=encoding(r)
        subprocess.run([ff,'-nostdin','-v','error','-xerror','-n','-f',e['input_format'],
                        '-ar',str(trace['sample_rate']),'-ac',str(trace['channels']),'-i','pipe:0',
                        '-map','0:a:0','-c:a','flac','-sample_fmt',e['sample_fmt'],
                        '-bits_per_raw_sample',str(e['bits_per_raw_sample']),'-compression_level',str(e['compression_level']),'-f','flac',str(path)],
                       input=raw,capture_output=True,check=True,timeout=180)


def materialize(track,sidecar,out,filename,start,end,r,ff,fp,*,source=None,verify=True):
    """Fresh private output dir only. Failure leaves diagnostic staging, never a valid export.

    With ``verify`` (the default) the persisted receipt is reopened and the
    render replayed from the parent samples before returning. A caller that
    runs ``verify_render`` itself right afterwards passes ``verify=False`` so
    the same replay and the same two tool launches are not done twice per cut.
    """
    out=Path(out).absolute()
    if out.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError('OUTPUT_MUST_BE_OUTSIDE_KIT')
    if type(filename) is not str or Path(filename).name!=filename:
        raise ValueError('FORMAT_FILENAME')
    path=out/filename; render_recipe.validate(r); check_basename(path,r['container'])
    info,x,_=parent(track,sidecar,ff,fp,source)
    q,trace=render_recipe.apply(x,info['sample_rate'],start,end,r)
    raw=dsp.pcm_bytes(q,r['bits'])
    out.mkdir(parents=True,exist_ok=False)
    encode(ff,path,r,trace,raw)
    output=inspect_encoded(ff,fp,path,r,trace,raw)
    meta={'schema_version':'format-reference-v1','artifact_id':str(uuid.uuid4()),
          'created_at':dt.datetime.now(dt.timezone.utc).isoformat(),
          'parent':info,'interval':{'start_frame':start,'end_frame_exclusive':end},
          'recipe':r,'trace':trace,'encoding':encoding(r),'tools':tool_info(ff,fp),'output':output,
          'scope':'reference_only_not_export_approved'}
    meta['technical_fingerprint']=canonical_hash({k:v for k,v in meta.items() if k not in ('artifact_id','created_at')})
    load_schema(SCHEMA_FORMAT).validate(meta)
    dest=out/(filename+'.provenance.json');write_json(dest,meta)
    # Reopen actual persisted receipt and replay independently from original native samples.
    if verify:
        verify_render(track,sidecar,path,dest,ff,fp,source=source)
    return meta


def verify_render(track,sidecar,audio,receipt,ff,fp,*,source=None,allow_other_build=False):
    """Check a rendered file against its receipt and its parent track.

    With the build that rendered it, the recipe is replayed from the parent
    samples and must reproduce trace and PCM exactly (``recipe_replay: pass``).

    A file rendered by a *different* engine/FFmpeg build cannot be replayed
    bit-exactly by definition. A fresh render never accepts that. For an
    existing artefact the caller may set ``allow_other_build``: parent, receipt
    fingerprint, format and the decoded PCM against the recorded PCM hash are
    still verified, and the status says ``recipe_replay: other_build``. Without
    this, every engine update would make all earlier accepted clips
    unverifiable and block their export.
    """
    audio,receipt=Path(audio),Path(receipt)
    if regular(receipt).st_size>1024**2 or receipt.name!=audio.name+'.provenance.json':
        raise ValueError('RECEIPT_PATH_OR_SIZE')
    m=strict_json(receipt.read_bytes());load_schema(SCHEMA_FORMAT).validate(m)
    dt.datetime.fromisoformat(m['created_at'].replace('Z','+00:00'))
    info,x,source_status=parent(track,sidecar,ff,fp,source)
    same_build=m['tools']==tool_info(ff,fp)
    if m['parent']!=info or not (same_build or allow_other_build):
        raise ValueError('PARENT_OR_BUILD_MISMATCH')
    b=m['interval'];r=m['recipe']
    if same_build:
        q,trace=render_recipe.apply(x,info['sample_rate'],b['start_frame'],b['end_frame_exclusive'],r)
        if m['trace']!=trace or m['encoding']!=encoding(r):
            raise ValueError('TRACE_MISMATCH')
        expected=dsp.pcm_bytes(q,r['bits'])
    else:
        render_recipe.validate(r)
        trace=m['trace'];expected=None
    output=inspect_encoded(ff,fp,audio,r,trace,expected)
    if m['output']!=output:
        raise ValueError('OUTPUT_MISMATCH')
    if m['technical_fingerprint']!=canonical_hash({k:v for k,v in m.items() if k not in ('artifact_id','created_at','technical_fingerprint')}):
        raise ValueError('FINGERPRINT_MISMATCH')
    return {'audio':'pass','schema':'pass','recipe_replay':'pass' if same_build else 'other_build',
            'parent':'pass','source':source_status,
            'semantic':'not_checked','export_approved':False}
