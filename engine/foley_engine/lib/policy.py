"""Policy decision primitives, not a calibration certificate validator."""
import math


def can_export(*, current, retired, artifact_verified, hard_codes, review_codes,
               acknowledged, decision, auto_ready, certificate_matches, policy_allows,
               sample_gate_passed):
    if not current or retired or not artifact_verified or hard_codes:
        return False
    if decision == 'accepted':
        return set(review_codes) <= set(acknowledged)
    if decision != 'unreviewed' or review_codes:
        return False
    return bool(auto_ready and certificate_matches and policy_allows and sample_gate_passed)


def wilson_lower(k,n,z=1.6448536269514722):
    if type(k) is not int or type(n) is not int or not 0 <= k <= n or n == 0:
        raise ValueError('NO_VALID_EVIDENCE')
    p=k/n
    return (p+z*z/(2*n)-z*math.sqrt(p*(1-p)/n+z*z/(4*n*n)))/(1+z*z/n)
