"""Trusted short-track file adapter for the common render recipe (not product export).
Parent is a verified P1 decoded track. No renderer-supplied paths; private staging only.
"""
import datetime as dt
import sys
from pathlib import Path
import uuid
import wave
import numpy as np
import scipy
from . import dsp, render_recipe
from .contracts import canonical_hash, sha256_file, strict_json, tool_sha256
from .media import inspect_pcm, run, streams, SCHEMA, write_json
from .provenance_p1 import load_schema, verify
from .publication import regular
from .verify_members import member_name

SCHEMA_FORMAT = Path(__file__).resolve().parents[2]/'schemas/render.format-reference.schema.json'
LIMIT = 128*1024**2


def tool_info(ff,fp):
    return {'ffmpeg_version':run(ff,'-version').decode().splitlines()[0],
            'ffmpeg_sha256':tool_sha256(ff),'ffprobe_sha256':tool_sha256(fp),
            'python':sys.version.split()[0],'numpy':np.__version__,'scipy':scipy.__version__,
            'recipe_code_sha256':sha256_file(render_recipe.__file__),
            'dsp_code_sha256':sha256_file(dsp.__file__),
            'adapter_sha256':sha256_file(__file__)}


def parent(track,sidecar,ff,fp,source=None):
    track,sidecar=Path(track),Path(sidecar)
    if regular(track).st_size>LIMIT or regular(sidecar).st_size>1024**2:
        raise ValueError('REFERENCE_FILE_LIMIT')
    if sidecar.name!=track.name+'.provenance.json':
        raise ValueError('PARENT_SIDECAR_PATH')
    raw=sidecar.read_bytes(); meta=strict_json(raw)
    if meta['artifact_type']!='decoded_track':
        raise ValueError('AUTHORITATIVE_TRACK_REQUIRED')
    observed,x=inspect_pcm(ff,fp,track)
    verified=verify(meta,load_schema(SCHEMA),track,observed,source_path=source)
    info={'artifact_id':meta['artifact_id'],'audio_sha256':meta['output']['sha256'],
          'sidecar_sha256':sha256_file(sidecar),'source_sha256':meta['source']['sha256'],
          'source_basename':meta['source']['original_basename'],'source_stream_index':meta['source']['stream_index'],
          'project_id':meta['project_id'],'assignment_id':meta['assignment_id'],
          'sample_rate':observed['sample_rate'],'channels':observed['channels'],'frames':observed['frames'],
          'decode_operation_id':meta['operations'][0]['operation_id']}
    return info,x,verified['source']


def check_basename(path,container):
    # The caller chooses a reserved name. Single safe basename; no directory traversal.
    if Path(path.name).suffix!='.'+container or '/' in path.name or '\\' in path.name:
        raise ValueError('FORMAT_FILENAME')
    member_name(path.name)


def inspect_encoded(ff,fp,path,r,trace,expected):
    path=Path(path); check_basename(path,r['container'])
    if regular(path).st_size>LIMIT:
        raise ValueError('REFERENCE_FILE_LIMIT')
    s=streams(fp,path,r['container'])
    if len(s)!=1 or s[0]['codec_type']!='audio':
        raise ValueError('ENCODE_STREAM_COUNT')
    st=s[0]; bits=r['bits']; codec='pcm_s'+str(bits)+'le' if r['container']=='wav' else 'flac'
    actual_bits=int(st.get('bits_per_raw_sample') or st.get('bits_per_sample') or 0)
    if (st['codec_name'],int(st['sample_rate']),st['channels'],actual_bits)!=(codec,trace['sample_rate'],trace['channels'],bits):
        raise ValueError('ENCODE_FORMAT_MISMATCH')
    raw=run(ff,'-nostdin','-v','error','-xerror','-protocol_whitelist','file',
            '-format_whitelist',r['container'],'-i',path,'-map','0:a:0','-t','31',
            '-c:a','pcm_s'+str(bits)+'le','-f','s'+str(bits)+'le','pipe:1')
    if raw!=expected or len(raw)!=trace['frames']*trace['channels']*(bits//8):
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
        with path.open('xb') as f, wave.open(f,'wb') as w:
            w.setnchannels(trace['channels']); w.setsampwidth(r['bits']//8)
            w.setframerate(trace['sample_rate']); w.writeframes(raw)
    else:
        # Send explicitly quantized signed integer samples. No float requantization.
        import subprocess
        e=encoding(r)
        subprocess.run([ff,'-nostdin','-v','error','-xerror','-n','-f',e['input_format'],
                        '-ar',str(trace['sample_rate']),'-ac',str(trace['channels']),'-i','pipe:0',
                        '-map','0:a:0','-c:a','flac','-sample_fmt',e['sample_fmt'],
                        '-bits_per_raw_sample',str(e['bits_per_raw_sample']),'-compression_level',str(e['compression_level']),'-f','flac',str(path)],
                       input=raw,capture_output=True,check=True,timeout=30)


def materialize(track,sidecar,out,filename,start,end,r,ff,fp,*,source=None):
    """Fresh private output dir only. Failure leaves diagnostic staging, never a valid export."""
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
    verify_render(track,sidecar,path,dest,ff,fp,source=source)
    return meta


def verify_render(track,sidecar,audio,receipt,ff,fp,*,source=None):
    audio,receipt=Path(audio),Path(receipt)
    if regular(receipt).st_size>1024**2 or receipt.name!=audio.name+'.provenance.json':
        raise ValueError('RECEIPT_PATH_OR_SIZE')
    m=strict_json(receipt.read_bytes());load_schema(SCHEMA_FORMAT).validate(m)
    dt.datetime.fromisoformat(m['created_at'].replace('Z','+00:00'))
    info,x,source_status=parent(track,sidecar,ff,fp,source)
    if m['parent']!=info or m['tools']!=tool_info(ff,fp):
        raise ValueError('PARENT_OR_BUILD_MISMATCH')
    b=m['interval'];r=m['recipe'];q,trace=render_recipe.apply(x,info['sample_rate'],b['start_frame'],b['end_frame_exclusive'],r)
    if m['trace']!=trace or m['encoding']!=encoding(r):
        raise ValueError('TRACE_MISMATCH')
    output=inspect_encoded(ff,fp,audio,r,trace,dsp.pcm_bytes(q,r['bits']))
    if m['output']!=output:
        raise ValueError('OUTPUT_MISMATCH')
    if m['technical_fingerprint']!=canonical_hash({k:v for k,v in m.items() if k not in ('artifact_id','created_at','technical_fingerprint')}):
        raise ValueError('FINGERPRINT_MISMATCH')
    return {'audio':'pass','schema':'pass','recipe_replay':'pass','parent':'pass','source':source_status,
            'semantic':'not_checked','export_approved':False}
