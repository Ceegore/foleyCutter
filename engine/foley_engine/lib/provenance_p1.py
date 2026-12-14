"""Executable schema + semantic checks for P1 PCM-only provenance subset.
Extend the SAME product validator for later format/ML/loop contracts; not release-valid.
The schema is supplied by the caller so packaging can resolve it from trusted resources.
"""
import math
import uuid
import datetime as dt
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker
from .contracts import canonical_hash, interval, sha256_file, strict_json
from .publication import regular


def load_schema(path):
    schema=strict_json(Path(path).read_bytes())
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema,format_checker=FormatChecker())


def _base(name):
    if name in ('.','..') or any(c in name for c in '/\\:') or name.endswith(('.', ' ')) or any(ord(c)<32 for c in name):
        raise ValueError('BAD_BASENAME')


def fingerprint(meta):
    """Versioned P1 whitelist; excludes export UUID and time, duration display.
    P1 params use ints/strings/bools/null only. Stable operation IDs must persist.
    No cross-language hashing. Later types require their own explicit whitelist.
    """
    fields={k:meta[k] for k in ('artifact_type','project_id','assignment_id','candidate_id','revision_id','source','prompt','track','interval','parents','operations','qc','decision_at_creation','engine_build','render_recipe_hash','profile_hash')}
    # Exclude export-copy operation's fresh UUID only; its kind and params remain.
    # Stable historical IDs remain in earlier operations and parent refs.
    fields['operations']=[{k:v for k,v in op.items() if not (op['type']=='export_copy' and k in ('operation_id','output_artifact_id'))} for op in meta['operations']]
    fields['output']={k:v for k,v in meta['output'].items() if k!='duration_seconds'}
    return canonical_hash({'fingerprint_version':'p1-reference-v1','data':fields})


def verify(meta, validator, audio_path, observed, *, parents=None, source_path=None):
    """Observed is independent trusted actual probe+decoded frame count, not sidecar.
    Parents map ID -> verified parent metadata (with bytes checked by caller).
    Missing parent/source bytes explicitly report not_available, never pass.
    Caller authorizes all paths and locks owned tree against simultaneous edits.
    """
    validator.validate(meta)
    # Explicit date validation even when optional jsonschema format extras are absent.
    dt.datetime.fromisoformat(meta['created_at'].replace('Z','+00:00'))
    _base(meta['source']['original_basename']); _base(meta['output']['filename'])
    if 'observed_basename' in meta['source']:_base(meta['source']['observed_basename'])
    t,o,b=meta['track'],meta['output'],meta['interval']
    interval(b['start_frame'],b['end_frame_exclusive'],t['frames'])
    ops=meta['operations']; ids=[op['operation_id'] for op in ops]
    if len(set(ids))!=len(ids) or ops[0]['type']!='decode':raise ValueError('OPERATION_CHAIN')
    decode=ops[0]['params']
    if decode.get('stream_index')!=meta['source']['stream_index'] or decode.get('codec')!='pcm_f32le' or decode.get('native_rate')!=t['sample_rate'] or decode.get('channels')!=t['channels']:
        raise ValueError('DECODE_PARAMS_MISMATCH')
    if 'reference_reuse' in decode:
        reuse = decode['reference_reuse']
        if not isinstance(reuse, dict) or set(reuse) != {'artifact_id','operation_id','native_sha256'}:
            raise ValueError('DECODE_REUSE_PARAMS')
        try:
            for field in ('artifact_id','operation_id'):
                if str(uuid.UUID(reuse[field])) != reuse[field] or reuse[field] in (meta['artifact_id'],ops[0]['operation_id']):
                    raise ValueError('DECODE_REUSE_ID')
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError('DECODE_REUSE_ID') from exc
        sha = reuse['native_sha256']
        if not isinstance(sha,str) or len(sha)!=64 or any(c not in '0123456789abcdef' for c in sha):
            raise ValueError('DECODE_REUSE_HASH')
        if meta['artifact_type']=='decoded_track' and sha != o['sha256']:
            raise ValueError('DECODE_REUSE_HASH')
    if any(test['status']=='fail' for test in meta['qc']['tests']):
        raise ValueError('FAILED_REFERENCE_QC')
    refs=meta['parents']; pids=[p['artifact_id'] for p in refs]
    if len(set(pids))!=len(pids) or meta['artifact_id'] in pids:raise ValueError('PARENT_CHAIN')
    if meta['artifact_type']=='decoded_track':
        if t['artifact_id']!=meta['artifact_id'] or b!={'start_frame':0,'end_frame_exclusive':t['frames']} or o['codec']!='pcm_f32le' or len(ops)!=1:
            raise ValueError('DECODE_CONTRACT')
    elif meta['artifact_type']=='candidate':
        if o['codec'] not in ('pcm_s16le','pcm_s24le') or [op['type'] for op in ops] not in (['decode','manual_trim','encode'], ['decode','automatic_trim','encode']) or pids!=[t['artifact_id']]:
            raise ValueError('CANDIDATE_CONTRACT')
    else:
        if [op['type'] for op in ops] not in (['decode','manual_trim','encode','export_copy'], ['decode','automatic_trim','encode','export_copy']) or len(pids)!=1 or meta['decision_at_creation']!='accepted' or o['codec'] not in ('pcm_s16le','pcm_s24le'):
            raise ValueError('EXPORT_COPY_CONTRACT')
    if meta['artifact_type']!='decoded_track':
        trim,encode=ops[1]['params'],ops[2]['params']
        if ops[1]['type']=='automatic_trim':
            if (set(trim) != {'start_frame','end_frame_exclusive','profile','review_codes','anchor_proxy_frame','profile_parameters','segment_sha256','proxy_rate','z_threshold_milli'}
                    or trim['profile'] not in ('general','event','impulse')
                    or type(trim['anchor_proxy_frame']) is not int or trim['anchor_proxy_frame']<0
                    or not isinstance(trim['review_codes'],list) or not trim['review_codes']
                    or not all(isinstance(x,str) for x in trim['review_codes'])
                    or not isinstance(trim['profile_parameters'],list) or len(trim['profile_parameters'])!=6
                    or not all(type(x) is int and x>0 for x in trim['profile_parameters'])
                    or not isinstance(trim['segment_sha256'],str) or len(trim['segment_sha256'])!=64
                    or any(ch not in '0123456789abcdef' for ch in trim['segment_sha256'])
                    or trim['proxy_rate']!=24000 or trim['z_threshold_milli']!=4000):
                raise ValueError('AUTOMATIC_TRIM_PARAMS')
            ph=canonical_hash({k:trim[k] for k in ('profile','profile_parameters','segment_sha256','proxy_rate','z_threshold_milli')})
            if meta['profile_hash']!=ph or meta['render_recipe_hash']!=canonical_hash({'bounds':b,'codec':o['codec'],'profile_hash':ph}):
                raise ValueError('AUTOMATIC_RECIPE_MISMATCH')
        if any(trim.get(k)!=v for k,v in b.items()) or encode.get('codec')!=o['codec']:
            raise ValueError('RENDER_PARAMS_MISMATCH')
    # P1 only: no rate/channel changes, no loop or separation.
    if o['sample_rate']!=t['sample_rate'] or o['channels']!=t['channels'] or o['frames']!=b['end_frame_exclusive']-b['start_frame']:
        raise ValueError('P1_FRAME_CONTRACT')
    if o['channel_layout']!=('mono' if o['channels']==1 else 'stereo') or not math.isclose(o['duration_seconds'],o['frames']/o['sample_rate'],abs_tol=1e-9,rel_tol=0):
        raise ValueError('DURATION_OR_LAYOUT')
    if meta['technical_fingerprint']!=fingerprint(meta):raise ValueError('FINGERPRINT_MISMATCH')
    path=Path(audio_path); st=regular(path)
    if path.name!=o['filename'] or st.st_size!=o['size_bytes'] or sha256_file(path)!=o['sha256']:
        raise ValueError('AUDIO_BYTES_MISMATCH')
    for key in ('container','codec','sample_rate','channels','frames'):
        if observed.get(key)!=o[key]:raise ValueError('ACTUAL_AUDIO_MISMATCH:'+key)
    if source_path is not None:
        st=regular(Path(source_path))
        if st.st_size!=meta['source']['size_bytes'] or sha256_file(source_path)!=meta['source']['sha256']:
            raise ValueError('SOURCE_MISMATCH')
    available=parents or {}; missing=[]
    for p in refs:
        previous=available.get(p['artifact_id'])
        if previous is None:
            missing.append(p['artifact_id']);continue
        if (previous['artifact_id']!=p['artifact_id'] or previous['output']['sha256']!=p['sha256'] or previous['source']['sha256']!=meta['source']['sha256'] or previous['source']['stream_index']!=meta['source']['stream_index'] or previous['project_id']!=meta['project_id'] or previous['track']!=t):
            raise ValueError('PARENT_MISMATCH')
        if meta['artifact_id'] in {q['artifact_id'] for q in previous['parents']}:
            raise ValueError('PARENT_CYCLE')
        if ops[:len(previous['operations'])]!=previous['operations']:
            raise ValueError('PARENT_OPERATIONS_MISMATCH')
        if meta['artifact_type']=='candidate' and previous['artifact_type']!='decoded_track':
            raise ValueError('CANDIDATE_PARENT_TYPE')
        if meta['artifact_type']=='export':
            same_fields=('assignment_id','candidate_id','revision_id','source','prompt','interval','render_recipe_hash','profile_hash')
            parent_output={k:v for k,v in previous['output'].items() if k!='filename'}
            current_output={k:v for k,v in o.items() if k!='filename'}
            if previous['artifact_type']!='candidate' or any(previous[k]!=meta[k] for k in same_fields) or parent_output!=current_output:
                raise ValueError('COPY_PARENT_MISMATCH')
    return {'audio':'pass','schema':'pass','source':'pass' if source_path is not None else 'not_available','parents':'not_available' if missing else 'pass','missing_parent_ids':missing,'semantic':'not_checked','scope':'P1 reference only'}
