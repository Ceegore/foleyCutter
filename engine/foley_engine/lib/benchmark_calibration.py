"""Kalibrierungshelfer für den Reproduzierbarkeits-Benchmark (P10-Vorbereitung).

Reine Evidenz-/Numerikfunktionen, keine Freigabe, kein Auto-Export, keine
Hörbeurteilung. Der Benchmark nutzt diese Helfer, um deterministisches
1:1-Matching (Kardinalität, Zielidentität, rationale Frame-Toleranzen) und
Coverage-/Cluster-Kennzahlen reproduzierbar zu berechnen. `export_authorized`
ist immer False; Zertifikate werden hier nicht ausgestellt.
"""
from collections import defaultdict
from fractions import Fraction

CONTRACT = 'benchmark-calibration-v1'
MAX_EVENTS = 128


def require(ok, code):
    if not ok:
        raise ValueError(code)


def unsigned(v, lo, hi, code='INTEGER'):
    require(type(v) is int and lo <= v <= hi, code)
    return v


def ident(v):
    require(type(v) is str and 0 < len(v) <= 128 and v.strip() == v
            and all(ord(c) >= 32 for c in v), 'ID')
    return v


def bounds(start, end, frames):
    s = unsigned(start, 0, frames - 1)
    unsigned(end, s + 1, frames)
    return s, end


def within_tolerance(a_start, a_end, b_start, b_end, rate, start_tol_ms, end_tol_ms):
    """Rationaler Toleranzvergleich in ms auf nativen Frames (keine Float-Rundung)."""
    require(type(rate) is int and 8000 <= rate <= 192000, 'RATE')
    require(type(start_tol_ms) is int and 0 <= start_tol_ms <= 1000, 'TOLERANCE')
    require(type(end_tol_ms) is int and 0 <= end_tol_ms <= 1000, 'TOLERANCE')
    ds = Fraction(abs(int(a_start) - int(b_start)) * 1000, rate)
    de = Fraction(abs(int(a_end) - int(b_end)) * 1000, rate)
    return ds <= start_tol_ms and de <= end_tol_ms


def match_events(events, candidates, rate, start_tol_ms, end_tol_ms):
    """Deterministisches 1:1-Matching mit maximaler Kardinalität.

    Kante nur bei gleicher Zielidentität und beiden vorab definierten
    Grenztoleranzen. Reihenfolge stabil (Sortierung nach ID), damit gleiche
    Eingaben immer dasselbe Ergebnis liefern. Gibt ``{candidate_id: event_id}``
    zurück. Limitiert auf ``MAX_EVENTS`` je Seite.
    """
    require(type(events) is list and len(events) <= MAX_EVENTS, 'EVENT_LIMIT')
    require(type(candidates) is list and len(candidates) <= MAX_EVENTS, 'EVENT_LIMIT')
    ev = {ident(e['id']): e for e in events}
    require(len(ev) == len(events), 'DUPLICATE_EVENT_ID')
    ca = {ident(c['id']): c for c in candidates}
    require(len(ca) == len(candidates), 'DUPLICATE_EVENT_ID')
    edges = {}
    for cid in sorted(ca):
        c = ca[cid]
        valid = []
        for eid in sorted(ev):
            e = ev[eid]
            if c['target'] != e['target']:
                continue
            if within_tolerance(c['start'], c['end'], e['start'], e['end'],
                                rate, start_tol_ms, end_tol_ms):
                cost = abs(c['start'] - e['start']) + abs(c['end'] - e['end'])
                valid.append((cost, eid))
        edges[cid] = [eid for _, eid in sorted(valid)]
    owners = {}

    def visit(cid, seen):
        for eid in edges[cid]:
            if eid in seen:
                continue
            seen.add(eid)
            if eid not in owners or visit(owners[eid], seen):
                owners[eid] = cid
                return True
        return False

    for cid in sorted(edges):
        visit(cid, set())
    return {cid: eid for eid, cid in sorted(owners.items(), key=lambda kv: kv[1])}


def cluster_summary(clusters):
    """Cluster-Gate: Erfolg nur wenn ein Cluster >=1 Auto-Kandidat hat und
    *alle* Auto-Kandidaten akzeptabel gematcht sind. Kein Auto -> kein Erfolg,
    Cluster ohne Auto werden nicht gezählt. Gibt Rohzahlen, keine Freigabe."""
    require(type(clusters) is dict, 'CLUSTERS')
    n = k = 0
    for name, values in clusters.items():
        ident(name)
        require(type(values) is list, 'CLUSTERS')
        if not values:
            continue
        require(all(type(v) is bool for v in values), 'CLUSTERS')
        n += 1
        if all(values):
            k += 1
    return {'n': n, 'k': k,
            'observed_rate': (k / n) if n else 0.0,
            'zero_cluster': n == 0}


def wilson_lower(k, n, z=1.6448536):
    """Einseitige Wilson-Untergrenze (95 %, z=1.6448536). N=0 -> 0.0."""
    require(type(k) is int and type(n) is int and 0 <= k <= n, 'WILSON_ARGS')
    if n == 0:
        return 0.0
    p = k / n
    z2 = z * z
    denom = 1 + z2 / n
    centre = p + z2 / (2 * n)
    spread = z * ((p * (1 - p) / n) + z2 / (4 * n * n)) ** 0.5
    return max(0.0, (centre - spread) / denom)


def coverage(matched, eligible):
    require(type(matched) is int and type(eligible) is int, 'COVERAGE_ARGS')
    require(0 <= matched <= eligible, 'COVERAGE_ARGS')
    if eligible == 0:
        return 0.0
    return matched / eligible


def evaluate_match(events, candidates, rate, start_tol_ms, end_tol_ms,
                   min_coverage_bp=7000):
    """Rohmetriken einer Quelle. Keine Freigabe, ``export_authorized`` immer False."""
    require(type(min_coverage_bp) is int and 7000 <= min_coverage_bp <= 10000,
            'COVERAGE_BP')
    m = match_events(events, candidates, rate, start_tol_ms, end_tol_ms)
    accepted = [e for e in events if e.get('acceptable')]
    auto_ok = [c for c in candidates
               if c.get('auto') and c['id'] in m
               and any(e['id'] == m[c['id']] and e.get('acceptable')
                       for e in events)]
    covered = len(auto_ok)
    eligible = len(accepted)
    cov = coverage(covered, eligible)
    return {'matched': len(m), 'coverage_bp': round(cov * 10000),
            'coverage_ratio': cov,
            'meets_min_coverage': eligible > 0 and cov * 10000 >= min_coverage_bp,
            'detected': len(candidates),
            'annotated': len(events),
            'export_authorized': False}
