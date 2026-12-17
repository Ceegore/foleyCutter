"""Kit reference tests for the offline G2 calibration and sampling helpers."""
import copy
import unittest
from foley_engine.lib.contracts import canonical_hash as H
from foley_engine.lib.calibration import freeze, evaluate, issue, certificate_matches, match
from foley_engine.lib.calibration_sampling import sampling_plan, sample_gate


def fixture(n=52, *, kind='synthetic', auto=True):
    scope={k:H(k) for k in ('profile_hash','engine_hash','qc_hash','format_hash','policy_hash','source_scope_hash')}; scope['model_hash']=None
    plan={'scope':scope,'corpus_kind':kind,'reviewer':'fixture-only','min_coverage_bp':7000,'start_tolerance_ms':10,'end_tolerance_ms':10,'sources':[]}
    pred={'sources':[]}; labels={'reviewer':'fixture-only','sources':[]}
    for i in range(n):
        sid=f's{i}'; cid=f'c{i}'; artifact=H(cid); rev=f'r{i}'
        e={'id':'e','start':100,'end':400,'target':'door','acceptable':True}
        plan['sources'].append({'id':sid,'sha256':H(sid),'series':sid,'family':sid,'cluster':sid,'split':'holdout','rate':48000,'frames':1000,'events':[e]})
        pred['sources'].append({'id':sid,'candidates':[{'id':cid,'start':100,'end':400,'target':'door','artifact_sha':artifact,'revision_id':rev,'auto':auto,'hard_block':False}]})
        labels['sources'].append({'id':sid,'judgments':[{'id':cid,'artifact_sha':artifact,'revision_id':rev,'verdict':'acceptable','reason':'synthetic fixture only'}]})
    return plan,pred,labels


def bound(p,d,l):
    ph=freeze(p); d['plan_hash']=ph; dh=H(d); l['prediction_hash']=dh
    return p,ph,d,dh,l


class Calibration(unittest.TestCase):
    def test_wilson_51_52_and_synthetic_block(self):
        r=evaluate(*bound(*fixture(51)))
        self.assertIn('WILSON_LOWER',r['reasons'])
        r=evaluate(*bound(*fixture(52)))
        self.assertNotIn('WILSON_LOWER',r['reasons']); self.assertEqual(r['reasons'],['SYNTHETIC_ONLY']); self.assertFalse(r['export_authorized'])
    def test_zero_auto(self):
        r=evaluate(*bound(*fixture(auto=False)))
        self.assertEqual(r['n'],0); self.assertIn('COVERAGE',r['reasons'])
    def test_low_coverage_even_perfect(self):
        p,d,l=fixture(100)
        for x in d['sources'][52:]:x['candidates'][0]['auto']=False
        r=evaluate(*bound(p,d,l)); self.assertEqual(r['k'],52); self.assertIn('COVERAGE',r['reasons'])
    def test_correlated_clusters_not_independent(self):
        p,d,l=fixture()
        for s in p['sources']:s['cluster']='same';s['series']='same'
        self.assertEqual(evaluate(*bound(p,d,l))['n'],1)
    def test_split_leakage_and_duplicate_bytes(self):
        p,d,l=fixture(2);p['sources'][1]['series']=p['sources'][0]['series'];p['sources'][1]['split']='tune'
        with self.assertRaisesRegex(ValueError,'CORRELATED'):freeze(p)
        p,d,l=fixture(2);p['sources'][1]['sha256']=p['sources'][0]['sha256']
        with self.assertRaisesRegex(ValueError,'DUPLICATE_SOURCE'):freeze(p)
    def test_wrong_target_fails_even_good_label(self):
        p,d,l=fixture();d['sources'][0]['candidates'][0]['target']='wrong'
        r=evaluate(*bound(p,d,l));self.assertEqual(r['k'],51);self.assertEqual(r['auto_events']['acceptable_matched'],51)
    def test_duplicate_auto_does_not_inflate_coverage(self):
        p,d,l=fixture();c=copy.deepcopy(d['sources'][0]['candidates'][0]);c['id']='duplicate';d['sources'][0]['candidates'].append(c)
        j=copy.deepcopy(l['sources'][0]['judgments'][0]);j['id']='duplicate';l['sources'][0]['judgments'].append(j)
        r=evaluate(*bound(p,d,l));self.assertEqual(r['coverage']['matched'],52);self.assertEqual(r['k'],51)
    def test_missing_source_label_and_stale_hash(self):
        p,d,l=fixture();l['sources'].pop()
        with self.assertRaisesRegex(ValueError,'INCOMPLETE_HOLDOUT'):evaluate(*bound(p,d,l))
        p,d,l=fixture();l['sources'][0]['judgments'][0]['artifact_sha']=H('changed')
        with self.assertRaisesRegex(ValueError,'STALE_LABEL'):evaluate(*bound(p,d,l))
    def test_frozen_plan_and_predictions(self):
        args=bound(*fixture());args[0]['min_coverage_bp']=9000
        with self.assertRaisesRegex(ValueError,'PLAN_CHANGED'):evaluate(*args)
        args=bound(*fixture());args[2]['sources'][0]['candidates'][0]['auto']=False
        with self.assertRaisesRegex(ValueError,'PREDICTIONS_CHANGED'):evaluate(*args)
    def test_hard_block_and_uncertainty(self):
        p,d,l=fixture();d['sources'][0]['candidates'][0]['hard_block']=True
        with self.assertRaisesRegex(ValueError,'HARD_BLOCK_AUTO'):evaluate(*bound(p,d,l))
        p,d,l=fixture();l['sources'][0]['judgments'][0]['verdict']='uncertain'
        self.assertEqual(evaluate(*bound(p,d,l))['k'],51)
    def test_maximum_matching_augmenting_path(self):
        es=[{'id':'e1','target':'x','start':0,'end':100},{'id':'e2','target':'x','start':10,'end':110}]
        cs=[{'id':'a','target':'x','start':5,'end':105},{'id':'b','target':'x','start':0,'end':100}]
        self.assertEqual(len(match(es,cs,1000,5,5)),2)
    def test_certificate_rejects_synthetic_and_missing_confirmation(self):
        args=bound(*fixture()); kw=dict(trusted_label_hash=H(args[-1]),human_confirmed=True,approved_by='test',epoch=2,issued='2026-01-01',expires='2027-01-01')
        with self.assertRaisesRegex(ValueError,'G2_NOT'):issue(*args,**kw)
        with self.assertRaisesRegex(ValueError,'HUMAN_APPROVAL'):issue(*args,**(kw|{'human_confirmed':False}))
    def test_certificate_scope_epoch_expiry_revocation_simulated(self):
        # Mock certificate DTO only, NOT a real corpus or issued certificate.
        scope=fixture(0)[0]['scope']; cert={'contract':'g2-reference-v1','scope':scope,'report_hash':H('mock'),'epoch':2,'issued':'2026-01-01','expires':'2027-01-01','approved_by':'mock'}; pin=H(cert)
        self.assertTrue(certificate_matches(cert,pin,scope,2,'2026-06-01',revoked=False))
        for sc,ep,day,rev in [(scope,3,'2026-06-01',False),(scope,2,'2027-01-01',False),(scope,2,'2026-06-01',True),(scope|{'format_hash':H('new')},2,'2026-06-01',False)]:
            self.assertFalse(certificate_matches(cert,pin,sc,ep,day,revoked=rev))


def batch(n=8):
    return {'batch_id':'batch','scope':fixture(0)[0]['scope'],'epoch':2,'certificate_hash':H('mock'),'candidates':[{'id':f'c{i}','source_sha':H(f's{i//2}'),'revision_id':f'r{i}','artifact_sha':H(f'a{i}'),'qc_hash':H(f'q{i}')} for i in range(n)]}


def judgments(plan):
    return [{**{k:c[k] for k in ('id','revision_id','artifact_sha','qc_hash')},'verdict':'acceptable','reason':'test only','reviewer':'mock'} for c in plan['selected']]


class Sampling(unittest.TestCase):
    def test_small_batch_all_sources_and_variants(self):
        b=batch();p=sampling_plan(b);self.assertEqual(len(p['chosen_sources']),4);self.assertEqual(len(p['selected']),8)
    def test_deterministic_reorder_and_5_percent(self):
        b=batch(240);p=sampling_plan(b);self.assertEqual(len(p['chosen_sources']),6);self.assertEqual(len(p['selected']),12)
        b['candidates'].reverse();self.assertEqual(p,sampling_plan(b))
    def test_required_incomplete_vs_advisory(self):
        b=batch();p=sampling_plan(b);j=judgments(p)[:-1]
        self.assertFalse(sample_gate(b,p,H(p),j,mode='required',certificate_valid=True)['passed'])
        self.assertTrue(sample_gate(b,p,H(p),j,mode='advisory',certificate_valid=True)['passed'])
        self.assertTrue(sample_gate(b,p,H(p),judgments(p),mode='required',certificate_valid=True)['passed'])
    def test_critical_invalidates_even_advisory(self):
        b=batch();p=sampling_plan(b);j=judgments(p);j[0]['verdict']='critical'
        r=sample_gate(b,p,H(p),j,mode='advisory',certificate_valid=True);self.assertFalse(r['passed']);self.assertTrue(r['invalidate_certificate'])
    def test_unacceptable_verdict_marks_failed_without_invalidation(self):
        b=batch();p=sampling_plan(b);j=judgments(p);j[0]['verdict']='unacceptable'
        r=sample_gate(b,p,H(p),j,mode='required',certificate_valid=True)
        self.assertEqual(r['failed'],[j[0]['id']])
        self.assertFalse(r['invalidate_certificate'])
        self.assertTrue(r['pause_auto_for_drift'])
        self.assertFalse(r['passed'])

    def test_changed_artifact_and_plan(self):
        b=batch();p=sampling_plan(b);j=judgments(p);b['candidates'][0]['artifact_sha']=H('changed')
        with self.assertRaisesRegex(ValueError,'SAMPLE_STALE'):sample_gate(b,p,H(p),j,mode='required',certificate_valid=True)
        b=batch();p=sampling_plan(b);pin=H(p);p['minimum']=1
        with self.assertRaisesRegex(ValueError,'SAMPLE_PLAN_CHANGED'):sample_gate(b,p,pin,[],mode='required',certificate_valid=True)
    def test_no_certificate_no_gate_even_off(self):
        b=batch();p=sampling_plan(b);self.assertFalse(sample_gate(b,p,H(p),[],mode='off',certificate_valid=False)['passed'])
    def test_zero_sources_required(self):
        b=batch(0);p=sampling_plan(b);self.assertFalse(sample_gate(b,p,H(p),[],mode='required',certificate_valid=True)['passed'])


class CertificateIssuance(unittest.TestCase):
    def test_real_fixture_can_be_issued_and_matched(self):
        args=bound(*fixture(52,kind='real'))
        scope=args[0]['scope']
        kw=dict(trusted_label_hash=H(args[-1]),human_confirmed=True,
                approved_by='fixture-only',epoch=2,issued='2026-01-01',
                expires='2027-01-01')
        cert=issue(*args,**kw)
        self.assertEqual(cert['contract'],'g2-reference-v1')
        self.assertEqual(cert['scope'],scope)
        self.assertEqual(cert['approved_by'],'fixture-only')
        self.assertEqual(cert['epoch'],2)
        self.assertTrue(certificate_matches(cert,H(cert),scope,2,'2026-06-01',revoked=False))
        with self.assertRaisesRegex(ValueError,'HUMAN_APPROVAL_REQUIRED'):
            issue(*args,**{**kw,'human_confirmed':False})
        with self.assertRaisesRegex(ValueError,'CERT_DATES'):
            issue(*args,**{**kw,'issued':'2027-01-01','expires':'2027-01-01'})
        with self.assertRaisesRegex(ValueError,'LABELS_CHANGED'):
            issue(*args,**{**kw,'trusted_label_hash':H('other')})

    def test_malformed_certificate_fails_closed(self):
        cert={'contract':'g2-reference-v1','scope':fixture(0)[0]['scope'],
              'report_hash':H('mock'),'epoch':2,'issued':'2026-01-01',
              'expires':'2027-01-01','approved_by':'mock'}
        scope=fixture(0)[0]['scope']
        self.assertTrue(certificate_matches(cert,H(cert),scope,2,'2026-06-01',revoked=False))
        for broken in (None,{}, {**cert,'scope':{}}, {**cert,'issued':'bad'},
                       {**cert,'epoch':True}, {**cert,'approved_by':''}):
            with self.subTest(broken=broken):
                self.assertFalse(certificate_matches(broken,H(cert),scope,2,
                                                     '2026-06-01',revoked=False))
