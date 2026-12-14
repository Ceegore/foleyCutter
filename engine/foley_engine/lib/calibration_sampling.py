"""Deterministic batch sampling and fail-closed gate, no DB writes.
Product binds trusted snapshot hash, certificate hash and current epoch in DB.
"""
from collections import defaultdict
from .contracts import canonical_hash
from .calibration import fields, require, ident, digest, integer, records, unique, scope_check

CONTRACT='g2-sample-v1'


def sampling_plan(batch, *, percent_bp=500, minimum=5):
    fields(batch,'batch_id scope epoch certificate_hash candidates')
    ident(batch['batch_id']); scope_check(batch['scope']); digest(batch['certificate_hash']); integer(batch['epoch'],0,2**53-1)
    integer(percent_bp,1,10000); integer(minimum,1,1000)
    groups=defaultdict(list)
    for c in unique(records(batch['candidates'],100000),'id').values():
        fields(c,'id source_sha revision_id artifact_sha qc_hash')
        for k in ('source_sha','artifact_sha','qc_hash'):digest(c[k])
        ident(c['revision_id']); groups[c['source_sha']].append(c)
    # Normalize row ordering to prevent UI reorder changing selection.
    normalized={**batch,'candidates':sorted(batch['candidates'],key=lambda c:c['id'])}
    snapshot=canonical_hash(normalized)
    count=min(len(groups),max(minimum,(len(groups)*percent_bp+9999)//10000))
    chosen=sorted(groups,key=lambda s:(canonical_hash({'contract':CONTRACT,'snapshot':snapshot,'source':s}),s))[:count]
    selected=sorted((c for s in chosen for c in groups[s]),key=lambda c:c['id'])
    return {'contract':CONTRACT,'snapshot_hash':snapshot,'epoch':batch['epoch'],'certificate_hash':batch['certificate_hash'],'percent_bp':percent_bp,'minimum':minimum,'source_count':len(groups),'chosen_sources':chosen,'selected':selected}


def sample_gate(batch, plan, trusted_plan_hash, judgments, *, mode, certificate_valid):
    require(mode in ('off','advisory','required'),'SAMPLE_MODE')
    require(type(certificate_valid) is bool,'BOOLEAN')
    require(canonical_hash(plan)==digest(trusted_plan_hash),'SAMPLE_PLAN_CHANGED')
    require(sampling_plan(batch,percent_bp=plan['percent_bp'],minimum=plan['minimum'])==plan,'SAMPLE_STALE')
    expected={c['id']:c for c in plan['selected']}
    actual=unique(records(judgments,100000),'id')
    require(set(actual)<=set(expected),'UNSELECTED_LABEL')
    critical=[]; failed=[]; uncertain=[]
    for cid,j in actual.items():
        fields(j,'id revision_id artifact_sha qc_hash verdict reason reviewer')
        ident(j['reason']); ident(j['reviewer'])
        require(all(j[k]==expected[cid][k] for k in ('revision_id','artifact_sha','qc_hash')),'STALE_SAMPLE_LABEL')
        require(j['verdict'] in ('acceptable','unacceptable','critical','uncertain'),'SAMPLE_VERDICT')
        if j['verdict']=='critical':critical.append(cid)
        elif j['verdict']=='unacceptable':failed.append(cid)
        elif j['verdict']=='uncertain':uncertain.append(cid)
    missing=sorted(set(expected)-set(actual))
    complete=bool(expected) and not missing and not uncertain
    # Conservative default: any negative/uncertain sample pauses profile auto-use.
    passed=certificate_valid and not(critical or failed or uncertain) and (mode!='required' or complete)
    return {'passed':passed,'complete':complete,'missing':missing,'critical':sorted(critical),'failed':sorted(failed),'uncertain':sorted(uncertain),'invalidate_certificate':bool(critical),'pause_auto_for_drift':bool(failed or uncertain),'requires_controller_transaction':bool(critical or failed or uncertain)}
