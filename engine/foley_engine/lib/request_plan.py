"""P2 reference: request normalization, deterministic mapping and counts.
No IO from prompts, no authorization, no LLM, no export decisions.

Three kinds of names are kept apart:
* ``filename`` is an OUTPUT name the user typed: strictly validated;
* ``label`` is display text: kept verbatim, the name stem is derived from it;
* names of existing sources are observations: never validated as if we were
  about to create them. An odd one can at most stay unmatched.
"""
import hashlib
import re
import unicodedata
from .contracts import strict_json, canonical_hash, normalize_token, parse_filename_hint, safe_token

FIELDS = {'id','filename','label','expected_count','scope','target_description','loop','prompt','source_names'}
ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z')
SHA = re.compile(r'[0-9a-f]{64}\Z')
MEDIA_EXT = ('.wav','.flac','.aiff','.aif','.mp3','.ogg','.opus','.m4a','.aac',
             '.wma','.mp4','.mkv','.mov','.webm','.avi','.m4v','.ts','.mts',
             '.m2ts','.caf','.snd','.au','.w64','.rf64')

def _strip_media_ext(value):
    if not isinstance(value,str): return value
    low=value.casefold()
    for ext in MEDIA_EXT:
        if low.endswith(ext) and len(value)>len(ext): return value[:-len(ext)]
    return value


LABEL_CHARS = 1024
BASE_CHARS = 100
OPTION_LIMIT = 200


def stem_of(value):
    """Tolerant name stem of an observed file name or label; ``None`` if empty."""
    token=safe_token(_strip_media_ext(value))
    return shorten(token) if token else None


def shorten(token):
    """Bound a stem like ``preview_name`` does: cut plus digest, never silent reuse."""
    if len(token)<=BASE_CHARS: return token
    digest=hashlib.sha256(token.encode('utf-8')).hexdigest()[:12]
    return token[:BASE_CHARS-13].rstrip('_-')+'_'+digest


def ident(value):
    if not isinstance(value,str) or not ID.fullmatch(value): raise ValueError('BAD_ID')
    return value


def text(value, limit, *, optional=True):
    if value is None and optional: return None
    if not isinstance(value,str) or not value.strip() or len(value.encode('utf-8'))>limit:
        raise ValueError('BAD_TEXT')
    if any(unicodedata.category(c).startswith('C') and c not in '\n\r\t' for c in value):
        raise ValueError('BAD_TEXT')
    return value


def basename(value):
    text(value,512,optional=False)
    if any(unicodedata.category(c).startswith('C') for c in value): raise ValueError('UNSAFE_NAME')
    if value != value.strip() or value.endswith('.') or unicodedata.normalize('NFKC',value).endswith((' ','.')):
        raise ValueError('UNSAFE_NAME')
    normalize_token(value)  # checks separators, devices and traversal after NFKC
    return value


def observed(value):
    """Name of an existing source file: any printable text."""
    text(value,512,optional=False)
    if any(unicodedata.category(c).startswith('C') for c in value): raise ValueError('BAD_SOURCE_NAMES')
    return value


def normalize(raw):
    if not isinstance(raw,dict) or 'id' not in raw: raise ValueError('BAD_REQUEST')
    key=ident(raw['id']); filename=raw.get('filename'); label=text(raw.get('label'),65536)
    if filename is not None: basename(filename)
    if filename is None and label is None: raise ValueError('NAME_REQUIRED')
    prompt=text(raw.get('prompt'),65536)
    # Structured filename wins. Lower-priority hint conflicts still visible.
    warnings=[f'UNKNOWN_FIELD:{k}'[:128] for k in sorted(set(raw)-FIELDS)]
    if label is not None and len(label)>LABEL_CHARS:
        label=label[:LABEL_CHARS].rstrip(); warnings.append('LABEL_TRUNCATED')
    hint=None
    if prompt is not None:
        try: hint=parse_filename_hint(prompt)
        except ValueError:
            if filename is None: raise
            warnings.append('PROMPT_HINT_CONFLICT_OR_UNSAFE')
    if filename is not None and hint is not None and normalize_token(filename)!=normalize_token(hint):
        warnings.append('STRUCTURED_NAME_OVERRIDES_HINT')
    if filename or hint: base=shorten(normalize_token(_strip_media_ext(filename or hint)))
    else:
        # A label is display text ("Tür: zu?"): derive the stem, never reject it.
        base=stem_of(label)
        if base is None:
            base=shorten('request_'+(safe_token(key,strip_extension=False) or 'x')); warnings.append('NAME_FALLBACK')
        else:
            try: normalize_token(_strip_media_ext(label))
            except ValueError: warnings.append('NAME_ADJUSTED')
    count=raw.get('expected_count'); scope=raw.get('scope','request'); loop=raw.get('loop',False)
    if count is not None and (type(count) is not int or not 1<=count<=100000): raise ValueError('BAD_EXPECTED_COUNT')
    if scope not in ('request','source') or type(loop) is not bool: raise ValueError('BAD_SCOPE_OR_LOOP')
    sources=raw.get('source_names',[])
    if not isinstance(sources,list) or len(sources)>1000: raise ValueError('BAD_SOURCE_NAMES')
    unique={}
    for name in sources:
        observed(name); folded=unicodedata.normalize('NFKC',name).casefold()
        if folded in unique and unique[folded]!=name: raise ValueError('AMBIGUOUS_SOURCE_NAMES')
        unique[folded]=name
    result={'id':key,'filename':filename,'label':label,'base':base,'expected_count':count,'scope':scope,
            'target_description':text(raw.get('target_description'),8192),'loop':loop,'prompt':prompt,
            'source_names':[unique[k] for k in sorted(unique)]}
    return result,warnings


def parse(raw):
    document=strict_json(raw,4*1024*1024)
    if not isinstance(document,dict) or set(document)!={'schema_version','requests'} or type(document['schema_version']) is not int or document['schema_version']!=1:
        raise ValueError('BAD_REQUEST_DOCUMENT')
    rows=document['requests']
    if not isinstance(rows,list) or not 1<=len(rows)<=2000: raise ValueError('REQUEST_LIMIT')
    result=parse_rows(rows)
    if not result['requests']: raise ValueError(result['issues'][0]['code'])
    return result


def parse_rows(rows, lines=None):
    """Normalize every row on its own; one bad row never rejects the others.

    ``issues`` names the row (1-based), its id and, when known, its line.
    ``severity`` is ``error`` for a skipped row, ``warning`` otherwise.
    """
    result=[]; issues=[]; seen={}
    for index,row in enumerate(rows):
        rid=row.get('id') if isinstance(row,dict) and isinstance(row.get('id'),str) else None
        where={'row':index+1,'id':rid[:128] if rid else None,
               'line':lines[index] if lines and index<len(lines) else None}
        try:
            item,codes=normalize(row)
            if item['id'] in seen: raise ValueError('DUPLICATE_REQUEST_ID')
        except ValueError as exc:
            issues.append({**where,'severity':'error','code':str(exc)}); continue
        seen[item['id']]=index; result.append(item)
        issues.extend({**where,'severity':'warning','code':c} for c in codes)
    return {'requests':result,'issues':issues,
            'warnings':[{'id':i['id'],'code':i['code']} for i in issues if i['severity']=='warning']}


def source(row):
    if not isinstance(row,dict) or set(row)!={'alias_id','sha256','basename'}: raise ValueError('BAD_SOURCE')
    ident(row['alias_id'])
    if not isinstance(row['basename'],str) or not row['basename']: raise ValueError('BAD_SOURCE')
    if not isinstance(row['sha256'],str) or not SHA.fullmatch(row['sha256']): raise ValueError('BAD_SHA')
    return row


def mapping(sources, requests, explicit=None):
    """One proposal per alias; explicit multiple assignments are separate commands.
    Never fall through an ambiguous higher-priority rule.
    """
    explicit={} if explicit is None else explicit
    ids={r['id']:r for r in requests}
    if len(ids)!=len(requests): raise ValueError('DUPLICATE_REQUEST_ID')
    if len(sources)>2000 or len({s['alias_id'] for s in sources})!=len(sources): raise ValueError('SOURCE_LIMIT_OR_DUPLICATE')
    if set(explicit)-{s['alias_id'] for s in sources} or any(v is not None and v not in ids for v in explicit.values()): raise ValueError('UNKNOWN_MAPPING_ID')
    exact={}; stems={}
    for r in requests:
        for name in r['source_names']:
            exact.setdefault(unicodedata.normalize('NFKC',name).casefold(),set()).add(r['id'])
        stems.setdefault(r['base'],set()).add(r['id'])
    result=[]
    for s in sources:
        source(s); a=s['alias_id']; name=s['basename']
        if a in explicit: options=[] if explicit[a] is None else [explicit[a]]; rule='manual'
        else:
            options=sorted(exact.get(unicodedata.normalize('NFKC',name).casefold(),()))
            rule='source_name'
            if not options:
                # Unusable name (no Latin letters or digits): only this source stays unmatched.
                stem=stem_of(name); options=sorted(stems.get(stem,())) if stem else []; rule='stem'
        result.append({'alias_id':a,'source_sha256':s['sha256'],'basename':name,'rule':rule if options or rule=='manual' else 'unresolved',
                       'request_id':options[0] if len(options)==1 else None,'options':options[:OPTION_LIMIT],
                       'status':'matched' if len(options)==1 else 'ambiguous' if options else 'unassigned'})
    return result


def progress(requests, assignments, active):
    """Controller supplies one active row per stable candidate, with central guard result.
    Group source scope by physical source hash within request, not alias count.
    Each request revision is reported separately. Unknown target != zero.
    """
    req={r['revision_id']:r for r in requests}; ass={a['assignment_id']:a for a in assignments}
    if len(req)!=len(requests) or len(ass)!=len(assignments): raise ValueError('DUPLICATE_ID')
    groups={rid:{} for rid in req}; unassigned=[]; seen=set()
    def counters(): return dict(active=0,accepted=0,rejected=0,open=0,deferred=0,export_ready=0)
    def bucket(a):
        rid=a['revision_id']
        if rid is None: return None
        if rid not in req: raise ValueError('UNKNOWN_REQUEST_REVISION')
        key=a['source_sha256'] if req[rid]['scope']=='source' else 'request'
        return groups[rid].setdefault(key,counters())
    for a in assignments: bucket(a)
    for row in active:
        cid=row['candidate_id']; decision=row['decision']; ready=row['export_ready']
        if cid in seen: raise ValueError('DUPLICATE_ACTIVE_CANDIDATE')
        seen.add(cid)
        if row['assignment_id'] not in ass or decision not in ('accepted','rejected','unreviewed','deferred') or type(ready) is not bool or (ready and decision in ('rejected','deferred')):
            raise ValueError('BAD_ACTIVE_ROW')
        b=bucket(ass[row['assignment_id']])
        if b is None: unassigned.append(cid); continue
        b['active']+=1; b['open' if decision=='unreviewed' else decision]+=1; b['export_ready']+=int(ready)
    out=[]
    for rid,r in req.items():
        if r['scope']=='request': groups[rid].setdefault('request',counters())
        for key,b in sorted(groups[rid].items()):
            target=r['expected_count']; ready=b['export_ready']
            out.append({'revision_id':rid,'request_id':r['id'],'scope_key':key,'target':target,**b,
                        'missing':None if target is None else max(0,target-ready),'surplus':None if target is None else max(0,ready-target)})
    return {'groups':out,'unassigned_candidates':unassigned,
            'unmapped_source_scope_revisions':[rid for rid,r in req.items() if r['scope']=='source' and not groups[rid]]}
