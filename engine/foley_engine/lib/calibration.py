"""Offline G2 evidence evaluator. No product authorization or automatic labels.
Inputs are trusted controller snapshots, not arbitrary renderer assertions.
"""
from collections import defaultdict
from datetime import date
import re
from .contracts import canonical_hash
from .policy import wilson_lower

HASH = re.compile(r'[0-9a-f]{64}\Z')
MAX_SOURCES = 2000
MAX_EVENTS = 128
CONTRACT = 'g2-reference-v1'


def require(ok, code):
    if not ok:
        raise ValueError(code)


def fields(obj, names):
    require(type(obj) is dict and set(obj) == set(names.split()), 'FIELDS')


def ident(v):
    require(type(v) is str and 0 < len(v) <= 128 and v.strip() == v and all(ord(c) >= 32 for c in v), 'ID')
    return v


def digest(v):
    require(type(v) is str and HASH.fullmatch(v) is not None, 'HASH')
    return v


def integer(v, lo, hi):
    require(type(v) is int and lo <= v <= hi, 'INTEGER')
    return v


def boolean(v):
    require(type(v) is bool, 'BOOLEAN')
    return v


def records(v, limit):
    require(type(v) is list and len(v) <= limit, 'RECORD_LIMIT')
    return v


def unique(rows, key):
    out = {}
    for r in rows:
        k = ident(r[key])
        require(k not in out, 'DUPLICATE_ID')
        out[k] = r
    return out


def scope_check(scope):
    fields(scope, 'profile_hash engine_hash qc_hash format_hash policy_hash model_hash source_scope_hash')
    for k, v in scope.items():
        if k == 'model_hash' and v is None:
            continue
        digest(v)


def bounds(row, frames):
    s = integer(row['start'], 0, frames-1)
    integer(row['end'], s+1, frames)
    ident(row['target'])


def freeze(plan):
    """Freeze corpus, scope, annotations and tolerance BEFORE predictions/labels."""
    fields(plan, 'scope corpus_kind reviewer min_coverage_bp start_tolerance_ms end_tolerance_ms sources')
    scope_check(plan['scope']); ident(plan['reviewer'])
    require(plan['corpus_kind'] in ('real', 'synthetic'), 'CORPUS_KIND')
    integer(plan['min_coverage_bp'], 7000, 10000)
    for k in ('start_tolerance_ms', 'end_tolerance_ms'):
        integer(plan[k], 0, 1000)
    groups = defaultdict(set)
    source_hashes = set()
    for row in unique(records(plan['sources'], MAX_SOURCES), 'id').values():
        fields(row, 'id sha256 series family cluster split rate frames events')
        digest(row['sha256']); require(row['sha256'] not in source_hashes,'DUPLICATE_SOURCE_BYTES'); source_hashes.add(row['sha256']); ident(row['series']); ident(row['family']); ident(row['cluster'])
        require(row['split'] in ('tune', 'holdout'), 'SPLIT')
        integer(row['rate'], 8000, 192000); integer(row['frames'], 1, 2**40)
        # Shared source, series OR prompt family must remain in one cluster and split.
        for k in ('sha256', 'series', 'family', 'cluster'):
            groups[(k,row[k])].add((row['cluster'],row['split']))
        for e in unique(records(row['events'],MAX_EVENTS),'id').values():
            fields(e,'id start end target acceptable'); bounds(e,row['frames']); boolean(e['acceptable'])
    require(all(len(g)==1 for g in groups.values()), 'CORRELATED_SPLIT_OR_CLUSTER')
    return canonical_hash({'contract':CONTRACT,'plan':plan})


def match(events, candidates, rate, start_ms, end_ms):
    """Deterministic maximum-cardinality one-to-one matching (no greedy loss).
    Only eligible edges: target identity and both predeclared boundary tolerances.
    Caller selects candidate/event subset; at most 128 each in evaluator.
    """
    edges={}
    for c in candidates:
        valid=[e for e in events if c['target']==e['target'] and
               abs(c['start']-e['start'])*1000<=start_ms*rate and
               abs(c['end']-e['end'])*1000<=end_ms*rate]
        edges[c['id']]=[e['id'] for e in sorted(valid,key=lambda e:(abs(c['start']-e['start'])+abs(c['end']-e['end']),e['id']))]
    owners={}
    def visit(cid,seen):
        for eid in edges[cid]:
            if eid in seen: continue
            seen.add(eid)
            if eid not in owners or visit(owners[eid],seen):
                owners[eid]=cid
                return True
        return False
    for cid in sorted(edges): visit(cid,set())
    return {cid:eid for eid,cid in sorted(owners.items())}


def evaluate(plan, plan_hash, prediction, prediction_hash, labels):
    require(freeze(plan)==digest(plan_hash),'PLAN_CHANGED')
    require(canonical_hash(prediction)==digest(prediction_hash),'PREDICTIONS_CHANGED')
    fields(prediction,'plan_hash sources'); require(prediction['plan_hash']==plan_hash,'PLAN_BINDING')
    fields(labels,'prediction_hash reviewer sources'); require(labels['prediction_hash']==prediction_hash,'LABEL_BINDING'); ident(labels['reviewer'])
    hold={s['id']:s for s in plan['sources'] if s['split']=='holdout'}
    preds=unique(records(prediction['sources'],MAX_SOURCES),'id'); labs=unique(records(labels['sources'],MAX_SOURCES),'id')
    require(set(hold)==set(preds)==set(labs),'INCOMPLETE_HOLDOUT')
    clusters=defaultdict(list); details=[]; seen=set(); detected=proposed=truth=covered=eligible=auto_total=auto_good=0
    for sid,s in sorted(hold.items()):
        p,l=preds[sid],labs[sid]
        fields(p,'id candidates'); fields(l,'id judgments')
        cs=unique(records(p['candidates'],MAX_EVENTS),'id'); ls=unique(records(l['judgments'],MAX_EVENTS),'id')
        require(set(cs)==set(ls),'INCOMPLETE_LABELS')
        require(not seen.intersection(cs),'DUPLICATE_CANDIDATE'); seen.update(cs)
        for cid,c in cs.items():
            fields(c,'id start end target artifact_sha revision_id auto hard_block'); bounds(c,s['frames']); digest(c['artifact_sha']); ident(c['revision_id']); boolean(c['auto']); boolean(c['hard_block'])
            require(not (c['auto'] and c['hard_block']),'HARD_BLOCK_AUTO')
            j=ls[cid]; fields(j,'id artifact_sha revision_id verdict reason')
            require(j['artifact_sha']==c['artifact_sha'] and j['revision_id']==c['revision_id'],'STALE_LABEL')
            require(j['verdict'] in ('acceptable','unacceptable','uncertain'),'VERDICT'); ident(j['reason'])
        args=(s['rate'],plan['start_tolerance_ms'],plan['end_tolerance_ms'])
        detected+=len(match(s['events'],list(cs.values()),*args)); proposed+=len(cs); truth+=len(s['events'])
        accept=[e for e in s['events'] if e['acceptable']]; eligible+=len(accept)
        auto=[c for c in cs.values() if c['auto']]; auto_total+=len(auto)
        good=[c for c in auto if ls[c['id']]['verdict']=='acceptable']
        m=match(accept,good,*args); covered+=len(m); auto_good+=len(m)
        if auto: clusters[s['cluster']].append(len(m)==len(auto))
        details.append({'source':sid,'cluster':s['cluster'],'auto':len(auto),'matched_acceptable':len(m),'eligible':len(accept),'unmatched_auto':sorted(c['id'] for c in auto if c['id'] not in m)})
    n=len(clusters); k=sum(all(v) for v in clusters.values()); lower=wilson_lower(k,n) if n else 0.0
    reasons=[]
    if plan['corpus_kind']!='real':reasons.append('SYNTHETIC_ONLY')
    if not n:reasons.append('NO_AUTO_CLUSTERS')
    if not n or k*100<98*n:reasons.append('OBSERVED_QUALITY')
    if lower<0.95:reasons.append('WILSON_LOWER')
    if not eligible or covered*10000<eligible*plan['min_coverage_bp']:reasons.append('COVERAGE')
    return {'contract':CONTRACT,'plan_hash':plan_hash,'prediction_hash':prediction_hash,'labels_hash':canonical_hash(labels),'scope':plan['scope'],'reviewer':labels['reviewer'],'corpus_kind':plan['corpus_kind'],'n':n,'k':k,'wilson_lower':format(lower,'.17g'),'coverage':{'matched':covered,'eligible':eligible},'event_detection':{'matched':detected,'proposed':proposed,'annotated':truth},'auto_events':{'acceptable_matched':auto_good,'total':auto_total},'sources':details,'reasons':reasons,'eligible_for_human_approval':not reasons,'export_authorized':False}


def issue(plan, plan_hash, prediction, prediction_hash, labels, *, trusted_label_hash, human_confirmed, approved_by, epoch, issued, expires):
    """Reference issuance from re-evaluated evidence, never from supplied report.
    trusted_* hashes and human confirmation must originate in product's trusted DB/UI.
    """
    require(human_confirmed is True,'HUMAN_APPROVAL_REQUIRED'); ident(approved_by)
    require(canonical_hash(labels)==digest(trusted_label_hash),'LABELS_CHANGED')
    report=evaluate(plan,plan_hash,prediction,prediction_hash,labels)
    require(report['eligible_for_human_approval'],'G2_NOT_QUALIFIED')
    integer(epoch,0,2**53-1)
    start,end=date.fromisoformat(issued),date.fromisoformat(expires)
    require(start.isoformat()==issued and end.isoformat()==expires and start<end,'CERT_DATES')
    return {'contract':CONTRACT,'scope':report['scope'],'report_hash':canonical_hash(report),'epoch':epoch,'issued':issued,'expires':expires,'approved_by':approved_by}


def certificate_matches(cert, trusted_hash, scope, epoch, today, *, revoked):
    """Fail closed; caller retrieves trusted hash, epoch and date, not from IPC."""
    try:
        fields(cert,'contract scope report_hash epoch issued expires approved_by'); scope_check(scope); scope_check(cert['scope'])
        digest(cert['report_hash']); ident(cert['approved_by']); integer(epoch,0,2**53-1); integer(cert['epoch'],0,2**53-1)
        return (revoked is False and cert['contract']==CONTRACT and canonical_hash(cert)==digest(trusted_hash) and cert['scope']==scope and cert['epoch']==epoch and date.fromisoformat(cert['issued'])<=date.fromisoformat(today)<date.fromisoformat(cert['expires']))
    except (ValueError,TypeError,KeyError):
        return False
