import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useEscapeClose } from '../state/useEscapeClose';
import { useStudio } from '../state/StudioProvider';
import { useStudioStore } from '../state/StudioStore';
import { RpcError, type Candidate } from '../state/studio-api';
import { Icon } from '../components/Icon';
import { BusyBar, EmptyState } from '../components/Busy';
import { formatFrameCompact } from '../components/Format';
import './review.css';

export interface RightRailProps {
  onSequence?: (ids: string[], loop: boolean, nextRound?: () => Promise<string[]>) => void;
}

type Decision = 'accepted' | 'rejected' | 'deferred';
type FilterDecision = 'all' | 'unreviewed' | 'accepted' | 'rejected' | 'deferred' | 'warnings';

interface DecisionFilterOption {
  value: FilterDecision;
  label: string;
}

interface BulkResultItem {
  candidate_id?: string;
  revision_id?: string;
  status?: string;
  code?: string;
  decision_id?: string;
  state_version?: number;
  decision?: string;
}

interface BulkResponse {
  action_id?: string | null;
  results?: BulkResultItem[];
  counts?: { applied?: number; skipped?: number; conflict?: number; total?: number };
  applied_ids?: Array<{ candidate_id?: string; revision_id?: string; decision_id?: string }>;
}

interface BulkAction {
  action_id: string;
  applied_ids: NonNullable<BulkResponse['applied_ids']>;
}

interface ScopeCounts {
  total: number;
  accepted: number;
  rejected: number;
  deferred: number;
  unreviewed: number;
  with_warnings: number;
}

interface UndoOutcome {
  candidate_id: string;
  name: string;
  ok: boolean;
  code?: string;
}

const PAGE_LIMIT = 200;
const BULK_LIMIT = 200;
const DECISION_FILTERS: ReadonlyArray<DecisionFilterOption> = [
  { value: 'all', label: 'Alle' },
  { value: 'unreviewed', label: 'Offen' },
  { value: 'accepted', label: 'Akzeptiert' },
  { value: 'rejected', label: 'Abgelehnt' },
  { value: 'deferred', label: 'Zurückgestellt' },
  { value: 'warnings', label: 'Mit Warnung' },
];

function errorText(err: unknown): string {
  if (err instanceof RpcError) return err.message;
  if (err instanceof Error) return err.message;
  return 'Unbekannter Fehler';
}

async function newMutationToken(): Promise<string> {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

function decisionLabel(decision: Candidate['decision']): string {
  switch (decision) {
    case 'accepted':
      return 'Akzeptiert';
    case 'rejected':
      return 'Abgelehnt';
    case 'deferred':
      return 'Zurückgestellt';
    default:
      return 'Ungeprüft';
  }
}

function warningKey(c: Candidate, code: string): string {
  return `${c.candidate_id}:${c.revision_id}:${code}`;
}

function warningLabel(code: string): string {
  return code === 'SEMANTIC_QUALITY_NOT_CHECKED' ? 'Klang bitte selbst prüfen' : code;
}

export function RightRail({ onSequence }: RightRailProps): JSX.Element {
  const { studio, notify } = useStudio();
  const { state, selectCandidate, selectItem, loadCandidates, setDecision } = useStudioStore();

  const [filter, setFilter] = useState<FilterDecision>('all');
  const [search, setSearch] = useState('');
  const [offset, setOffset] = useState(0);
  const [filtered, setFiltered] = useState<Candidate[]>([]);
  const [total, setTotal] = useState(0);
  const [counts, setCounts] = useState<ScopeCounts | null>(null);
  const [listLoading, setListLoading] = useState(false);
  const [listError, setListError] = useState<string | null>(null);

  const [marked, setMarked] = useState<Set<string>>(() => new Set());
  const [markingScope, setMarkingScope] = useState(false);
  const [acked, setAcked] = useState<Set<string>>(() => new Set());
  const [bulkBusy, setBulkBusy] = useState(false);
  const [bulkError, setBulkError] = useState<string | null>(null);
  const [confirmDecision, setConfirmDecision] = useState<Decision | null>(null);
  const [lastBulk, setLastBulk] = useState<BulkResponse | null>(null);
  const [lastBulkActions, setLastBulkActions] = useState<BulkAction[]>([]);
  const [undoBusy, setUndoBusy] = useState(false);
  const [undoOutcome, setUndoOutcome] = useState<UndoOutcome[] | null>(null);

  useEscapeClose(confirmDecision !== null, () => setConfirmDecision(null), bulkBusy);

  const requestIdRef = useRef(0);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const decisionParam = useMemo<string | null>(() => {
    switch (filter) {
      case 'unreviewed':
        return 'unreviewed';
      case 'accepted':
        return 'accepted';
      case 'rejected':
        return 'rejected';
      case 'deferred':
        return 'deferred';
      default:
        return null;
    }
  }, [filter]);

  const trimmedSearch = search.trim();

  const fetchList = useCallback(
    async (nextOffset: number) => {
      if (!studio) return;
      const reqId = requestIdRef.current + 1;
      requestIdRef.current = reqId;
      setListLoading(true);
      setListError(null);
      try {
        const params: Record<string, unknown> = {
          limit: PAGE_LIMIT,
          offset: nextOffset,
        };
        if (decisionParam) params['decision'] = decisionParam;
        if (trimmedSearch.length > 0) params['search'] = trimmedSearch;
        if (filter === 'warnings') params['warnings'] = true;
        const res = (await studio.call('candidates.list', params)) as {
          items?: Candidate[];
          total?: number;
          counts?: ScopeCounts;
        };
        if (!mountedRef.current || requestIdRef.current !== reqId) return;
        setFiltered(Array.isArray(res?.items) ? res.items : []);
        setTotal(typeof res?.total === 'number' ? res.total : 0);
        setCounts(res?.counts && typeof res.counts.total === 'number' ? res.counts : null);
      } catch (err) {
        if (!mountedRef.current || requestIdRef.current !== reqId) return;
        setListError(errorText(err));
      } finally {
        if (mountedRef.current && requestIdRef.current === reqId) setListLoading(false);
      }
    },
    [studio, decisionParam, trimmedSearch, filter],
  );

  useEffect(() => {
    if (!studio) return undefined;
    void fetchList(offset);
    return undefined;
  }, [studio, fetchList, offset, state.lastRender?.candidate_id, state.candidates]);

  // Filterwechsel setzt die Seite zurück; auch der Warnungsfilter ist ein
  // eigener Scope, obwohl er denselben Decision-Parameter nutzt.
  useEffect(() => {
    setOffset(0);
  }, [filter, decisionParam, trimmedSearch]);

  // Entfernt eine Entscheidung den letzten Eintrag der aktuellen Seite, bleibt
  // der Offset sonst hinter dem neuen total zurueck (leere Liste mit
  // falscher Seitenanzeige). Auf die letzte gueltige Seite wechseln.
  useEffect(() => {
    if (offset > 0 && offset >= total) {
      setOffset(total > 0 ? Math.floor((total - 1) / PAGE_LIMIT) * PAGE_LIMIT : 0);
    }
  }, [offset, total]);

  const visibleItems = filtered;

  const stats = useMemo(() => {
    if (counts) {
      return {
        accepted: counts.accepted,
        rejected: counts.rejected,
        deferred: counts.deferred,
        unreviewed: counts.unreviewed,
        withWarnings: counts.with_warnings,
        total: counts.total,
      };
    }
    return {
      accepted: 0,
      rejected: 0,
      deferred: 0,
      unreviewed: 0,
      withWarnings: 0,
      total: 0,
    };
  }, [counts]);

  // Markierungen nur für real vorhandene Kandidaten, across filters erhalten.
  const markedCandidates = useMemo<Candidate[]>(() => {
    const known = new Map<string, Candidate>();
    for (const c of state.candidates) known.set(c.candidate_id, c);
    for (const c of filtered) known.set(c.candidate_id, c);
    const out: Candidate[] = [];
    for (const id of marked) {
      const c = known.get(id);
      if (c) out.push(c);
    }
    return out;
  }, [marked, state.candidates, filtered]);

  const toggleMark = useCallback((id: string) => {
    setMarked((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }, []);

  // Die aktuelle gefilterte Auswahl umfasst alle Seiten, nicht nur die
  // aktuell gerenderte Seite. Die Reihenfolge des Servers bleibt erhalten.
  const fetchAllFiltered = useCallback(async (): Promise<Candidate[]> => {
    if (!studio) return [];
    const all: Candidate[] = [];
    let nextOffset = 0;
    for (;;) {
      const params: Record<string, unknown> = {
        limit: PAGE_LIMIT,
        offset: nextOffset,
      };
      if (decisionParam) params['decision'] = decisionParam;
      if (trimmedSearch.length > 0) params['search'] = trimmedSearch;
      if (filter === 'warnings') params['warnings'] = true;
      const res = (await studio.call('candidates.list', params)) as {
        items?: Candidate[];
        total?: number;
      };
      const page = Array.isArray(res?.items) ? res.items : [];
      all.push(...page);
      nextOffset += page.length;
      if (page.length < PAGE_LIMIT) break;
      if (typeof res?.total === 'number' && nextOffset >= res.total) break;
      if (page.length === 0) break;
    }
    return all;
  }, [studio, decisionParam, trimmedSearch, filter]);

  const markAllFiltered = useCallback(async () => {
    if (!studio) return;
    setMarkingScope(true);
    try {
      const items = await fetchAllFiltered();
      if (!mountedRef.current) return;
      setMarked(new Set(items.map((c) => c.candidate_id)));
    } catch (err) {
      if (mountedRef.current) setBulkError(errorText(err));
    } finally {
      if (mountedRef.current) setMarkingScope(false);
    }
  }, [studio, fetchAllFiltered]);

  // Spielliste einer Runde: Sind Varianten markiert, gelten ausschliesslich
  // die markierten nicht abgelehnten Varianten (auch seiten- und
  // filteruebergreifend). Sind keine markiert, gilt die gesamte aktuelle
  // Filterauswahl ueber alle Seiten. Die aktive Variante beginnt die Runde.
  const resolvePlaylist = useCallback(async (): Promise<Candidate[]> => {
    let scope: Candidate[];
    if (markedCandidates.length > 0) {
      const order = new Map<string, number>();
      state.candidates.forEach((c, i) => order.set(c.candidate_id, i));
      scope = markedCandidates
        .filter((c) => c.decision !== 'rejected')
        .sort(
          (a, b) =>
            (order.get(a.candidate_id) ?? Number.MAX_SAFE_INTEGER) -
            (order.get(b.candidate_id) ?? Number.MAX_SAFE_INTEGER),
        );
    } else {
      scope = (await fetchAllFiltered()).filter((c) => c.decision !== 'rejected');
    }
    const activeIndex = scope.findIndex((c) => c.candidate_id === state.selectedCandidateId);
    return activeIndex > 0 ? [...scope.slice(activeIndex), ...scope.slice(0, activeIndex)] : scope;
  }, [markedCandidates, state.candidates, state.selectedCandidateId, fetchAllFiltered]);

  const resolvePlaylistRef = useRef(resolvePlaylist);
  resolvePlaylistRef.current = resolvePlaylist;

  const nextSequenceRound = useCallback(async () => {
    const items = await resolvePlaylistRef.current();
    if (!items.length) notify('Keine abspielbaren Varianten mehr.');
    return items.map((c) => c.artifact_id);
  }, [notify]);

  const clearMarks = useCallback(() => {
    setMarked(new Set());
  }, []);

  const toggleAck = useCallback((c: Candidate, code: string) => {
    const key = warningKey(c, code);
    setAcked((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }, []);

  const missingAcks = useMemo<string[]>(() => {
    if (confirmDecision !== 'accepted') return [];
    const missing: string[] = [];
    for (const c of markedCandidates) {
      for (const w of c.warnings) {
        if (!acked.has(warningKey(c, w))) {
          missing.push(`${c.name || c.candidate_id.slice(0, 8)}: ${w}`);
        }
      }
    }
    return missing;
  }, [confirmDecision, markedCandidates, acked]);

  const requestBulk = useCallback(
    (decision: Decision) => {
      setBulkError(null);
      setUndoOutcome(null);
      if (!markedCandidates.length) {
        setBulkError('Keine Variante markiert.');
        return;
      }
      setConfirmDecision(decision);
    },
    [markedCandidates.length],
  );

  const applyBulk = useCallback(async () => {
    if (!studio || !confirmDecision) return;
    const decision = confirmDecision;
    const items = markedCandidates;
    if (!items.length) {
      setBulkError('Keine Variante markiert.');
      return;
    }
    if (decision === 'accepted') {
      for (const c of items) {
        if (c.warnings.some((w) => !acked.has(warningKey(c, w)))) {
          setBulkError('Alle Warnungen der ausgewählten Varianten müssen bestätigt werden.');
          return;
        }
      }
    }
    setBulkBusy(true);
    setBulkError(null);
    setUndoOutcome(null);
    setLastBulkActions([]);
    const actions: BulkAction[] = [];
    const allResults: BulkResultItem[] = [];
    const allApplied: NonNullable<BulkResponse['applied_ids']> = [];
    let applied = 0;
    let skipped = 0;
    let conflict = 0;
    let processed = 0;
    const entryFor = (c: Candidate): Record<string, unknown> => {
      const entry: Record<string, unknown> = {
        candidate_id: c.candidate_id,
        revision_id: c.revision_id,
        expected_state_version: c.state_version,
        decision,
      };
      if (decision === 'accepted' && c.warnings.length > 0) {
        const wanted = Array.from(new Set(c.warnings));
        const allAcked = wanted.every((w) => acked.has(warningKey(c, w)));
        if (allAcked) entry['ack'] = wanted.slice();
      }
      return entry;
    };
    try {
      // Serverseitige Obergrenze je Aufruf ist 200; größere Markierungen
      // werden in independente, aber vollständig protokollierte Chunks geteilt.
      for (let start = 0; start < items.length; start += BULK_LIMIT) {
        const chunk = items.slice(start, start + BULK_LIMIT);
        const token = await newMutationToken();
        const res = (await studio.call('review.bulk', {
          kind: `review.bulk.${decision}`,
          mutation_token: token,
          items: chunk.map(entryFor),
        })) as BulkResponse;
        if (!mountedRef.current) return;
        applied += res?.counts?.applied ?? 0;
        skipped += res?.counts?.skipped ?? 0;
        conflict += res?.counts?.conflict ?? 0;
        processed += res?.counts?.total ?? chunk.length;
        allResults.push(...(res?.results ?? []));
        allApplied.push(...(res?.applied_ids ?? []));
        const actionId = typeof res?.action_id === 'string' ? res.action_id : '';
        if (actionId && res?.applied_ids?.length) {
          actions.push({ action_id: actionId, applied_ids: res.applied_ids });
        }
      }
      if (!mountedRef.current) return;
      setLastBulk({
        action_id: actions[0]?.action_id ?? null,
        results: allResults,
        counts: { applied, skipped, conflict, total: processed },
        applied_ids: allApplied,
      });
      setLastBulkActions(actions);
      setConfirmDecision(null);
      const failedConflicts = allResults.filter((r) => r.status === 'conflict');
      if (applied === 0 && (skipped > 0 || conflict > 0)) {
        notify(
          `Sammelbewertung nicht übernommen · ${applied} übernommen · ${skipped} übersprungen · ${conflict} Konflikt(e)`,
          'error',
        );
      } else {
        notify(
          `Sammelbewertung: ${applied} übernommen${skipped ? ` · ${skipped} übersprungen` : ''}${conflict ? ` · ${conflict} Konflikt(e)` : ''}`,
        );
      }
      if (failedConflicts.length > 0 && failedConflicts[0]?.code) {
        setBulkError(`Konflikte: ${failedConflicts[0].code}`);
      }
      await loadCandidates();
      await fetchList(offset);
    } catch (err) {
      if (!mountedRef.current) return;
      if (actions.length) {
        setLastBulk({
          action_id: actions[0]?.action_id ?? null,
          results: allResults,
          counts: { applied, skipped, conflict, total: processed },
          applied_ids: allApplied,
        });
        setLastBulkActions(actions);
        setConfirmDecision(null);
        await loadCandidates();
        await fetchList(offset);
      }
      const msg = errorText(err);
      setBulkError(msg);
      notify(`Sammelbewertung fehlgeschlagen: ${msg}`, 'error');
    } finally {
      if (mountedRef.current) setBulkBusy(false);
    }
  }, [studio, confirmDecision, markedCandidates, acked, notify, loadCandidates, fetchList, offset]);

  const canUndo = useMemo(() => lastBulkActions.length > 0, [lastBulkActions]);

  const undoBulk = useCallback(async () => {
    if (!studio || lastBulkActions.length === 0) return;
    const applied = lastBulkActions.flatMap((action) =>
      action.applied_ids.map((entry) => ({ actionId: action.action_id, entry })),
    );
    if (!applied.length) {
      setBulkError('Nichts zum Rückgängigmachen.');
      return;
    }
    setUndoBusy(true);
    setBulkError(null);
    setUndoOutcome(null);
    const outcomes: UndoOutcome[] = [];
    try {
      for (const { actionId, entry } of applied) {
        const candidateId = entry.candidate_id;
        if (!candidateId) continue;
        const known = markedCandidates.find((c) => c.candidate_id === candidateId)
          ?? state.candidates.find((c) => c.candidate_id === candidateId);
        const name = known?.name ?? candidateId.slice(0, 8);
        if (!known) {
          outcomes.push({ candidate_id: candidateId, name, ok: false, code: 'UNKNOWN_CANDIDATE' });
          continue;
        }
        try {
          const fresh = (await studio.call('candidates.detail', { candidate_id: candidateId })) as Candidate;
          const version =
            typeof fresh?.state_version === 'number' ? fresh.state_version : known.state_version;
          const token = await newMutationToken();
          await studio.call('review.undo', {
            action_id: actionId,
            candidate_id: candidateId,
            expected_state_version: version,
            mutation_token: token,
          });
          outcomes.push({ candidate_id: candidateId, name, ok: true });
        } catch (err) {
          outcomes.push({
            candidate_id: candidateId,
            name,
            ok: false,
            code: errorText(err),
          });
        }
      }
      if (!mountedRef.current) return;
      setUndoOutcome(outcomes);
      const okCount = outcomes.filter((o) => o.ok).length;
      const failCount = outcomes.length - okCount;
      notify(
        `Rückgängig: ${okCount} übernommen${failCount ? ` · ${failCount} nicht möglich` : ''}`,
        failCount > 0 && okCount === 0 ? 'error' : 'info',
      );
      await loadCandidates();
      await fetchList(offset);
    } catch (err) {
      if (!mountedRef.current) return;
      setBulkError(errorText(err));
    } finally {
      if (mountedRef.current) setUndoBusy(false);
    }
  }, [studio, lastBulkActions, markedCandidates, state.candidates, notify, loadCandidates, fetchList, offset]);

  const singleDecision = useCallback(
    async (candidate: Candidate, decision: Decision) => {
      try {
        if (decision === 'accepted' && candidate.warnings.length > 0) {
          const missing = candidate.warnings.filter((w) => !acked.has(warningKey(candidate, w)));
          if (missing.length > 0) {
            notify(
              `Warnungen nicht bestätigt: ${missing.map(warningLabel).join(', ')}`,
              'error',
            );
            return;
          }
        }
        const ackList =
          decision === 'accepted' && candidate.warnings.length > 0
            ? Array.from(new Set(candidate.warnings))
            : [];
        await setDecision(candidate, decision, ackList);
        notify(`${decisionLabel(decision)} – ${candidate.name}`);
        await fetchList(offset);
      } catch (err) {
        notify(errorText(err), 'error');
      }
    },
    [acked, setDecision, notify, fetchList, offset],
  );

  const playSequence = useCallback(
    async (loop: boolean) => {
      if (!onSequence) return;
      try {
        // Die Runde beginnt bei der ausgewaehlten Variante, sofern sie zur
        // Spielliste gehoert; sonst bei der ersten. Die Reihenfolge bleibt stabil
        // und sequence_once spielt alle Eintraege der Runde genau einmal.
        const ordered = await resolvePlaylistRef.current();
        if (!mountedRef.current) return;
        if (!ordered.length) {
          notify('Keine abspielbaren Varianten in der aktuellen Auswahl.');
          return;
        }
        onSequence(
          ordered.map((c) => c.artifact_id),
          loop,
          loop ? nextSequenceRound : undefined,
        );
      } catch (err) {
        if (mountedRef.current) notify(errorText(err), 'error');
      }
    },
    [onSequence, nextSequenceRound, notify],
  );

  const playOne = useCallback(
    (c: Candidate) => {
      if (!onSequence) return;
      onSequence([c.artifact_id], false);
    },
    [onSequence],
  );

  const handleSelect = useCallback(
    (c: Candidate) => {
      // Die Variantenliste ist projektweit. Eine Auswahl aus einer anderen
      // Quelle muss die Quelle mitziehen, sonst arbeitet der Editor (z. B.
      // „Vorschläge“) mit Assignment und Track der falschen Quelle.
      if (state.selectedAssignmentId !== c.assignment_id) {
        void selectItem(c.assignment_id);
      }
      selectCandidate(c.candidate_id);
    },
    [state.selectedAssignmentId, selectItem, selectCandidate],
  );

  const canPrev = offset > 0;
  const canNext = offset + PAGE_LIMIT < total;
  const activeId = state.selectedCandidateId;

  const selectedName = useMemo(() => {
    if (!activeId) return null;
    const found =
      visibleItems.find((c) => c.candidate_id === activeId) ??
      state.candidates.find((c) => c.candidate_id === activeId);
    return found?.name ?? null;
  }, [activeId, visibleItems, state.candidates]);

  const scrollRef = useRef<HTMLDivElement | null>(null);
  const markCount = markedCandidates.length;
  // Markierte Varianten gelten filteruebergreifend; Sequenz/Endlos duerfen
  // auch dann nicht gesperrt sein, wenn der aktuelle Filter keine Treffer hat.
  const hasPlayableMarked = markedCandidates.some((c) => c.decision !== 'rejected');

  useEffect(() => {
    setUndoOutcome(null);
  }, [confirmDecision]);

  const renderRow = (c: Candidate) => {
    const active = c.candidate_id === activeId;
    const isMarked = marked.has(c.candidate_id);
    const seconds = c.rate > 0 ? (c.end_frame_exclusive - c.start_frame) / c.rate : 0;
    const ackAll =
      c.warnings.length > 0 && c.warnings.every((w) => acked.has(warningKey(c, w)));
    return (
      <li key={c.candidate_id} className="rr-row">
        <span className="rr-row__mark">
          <input
            type="checkbox"
            checked={isMarked}
            onChange={() => toggleMark(c.candidate_id)}
            aria-label={`Variante ${c.name} markieren`}
          />
        </span>
        <button
          type="button"
          className={`candidate-row ${active ? 'is-active' : ''} ${c.decision === 'rejected' ? 'is-rejected' : ''}`}
          onClick={() => handleSelect(c)}
          aria-pressed={active}
        >
          <span className={`dot dot--${c.decision}`} aria-hidden="true" />
          <span className="candidate-row__name" title={c.name}>
            {c.name}
          </span>
          <span className="candidate-row__time">{seconds.toFixed(2)}s</span>
          <span className="candidate-row__frames">{formatFrameCompact(c.start_frame, c.rate)}</span>
          {c.warnings.length ? (
            <span
              className="candidate-row__warn"
              aria-label={`${c.warnings.length} Warnung(en)`}
              title={c.warnings.map(warningLabel).join(', ')}
            >
              <Icon name="alert" size={12} />
              <span className="rr-warn-count">{c.warnings.length}</span>
            </span>
          ) : null}
        </button>
        <button
          type="button"
          className="rr-play"
          onClick={(e) => {
            e.stopPropagation();
            playOne(c);
          }}
          disabled={!onSequence}
          aria-label={`${c.name} anhören`}
          title={onSequence ? 'Variante anhören' : 'Player nicht verbunden'}
          data-testid={`rr-play-${c.candidate_id}`}
        >
          <Icon name="play" size={12} />
        </button>
        {c.warnings.length > 0 ? (
          <div className="rr-warn-panel">
            <div className="rr-warn-panel__head">
              <span>
                {c.warnings.length} Warnung(en), {c.warnings.filter((w) => acked.has(warningKey(c, w))).length} bestätigt
              </span>
              <label className="rr-ack-all">
                <input
                  type="checkbox"
                  checked={ackAll}
                  onChange={() => {
                    setAcked((prev) => {
                      const next = new Set(prev);
                      if (ackAll) {
                        for (const w of c.warnings) next.delete(warningKey(c, w));
                      } else {
                        for (const w of c.warnings) next.add(warningKey(c, w));
                      }
                      return next;
                    });
                  }}
                  aria-label={`Alle Warnungen von ${c.name} bestätigen`}
                />
                <span>Alle</span>
              </label>
            </div>
            <ul className="rr-warn-list">
              {c.warnings.map((w) => (
                <li key={w}>
                  <label>
                    <input
                      type="checkbox"
                      checked={acked.has(warningKey(c, w))}
                      onChange={() => toggleAck(c, w)}
                      aria-label={`Warnung ${w} für ${c.name} bestätigen`}
                    />
                    <code title={w}>{warningLabel(w)}</code>
                  </label>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
        <div className="rr-row__actions">
          <button
            type="button"
            className="btn btn--sm btn--ghost rr-action rr-action--ok"
            onClick={() => singleDecision(c, 'accepted')}
            disabled={c.warnings.some((w) => !acked.has(warningKey(c, w)))}
            title={
              c.warnings.some((w) => !acked.has(warningKey(c, w)))
                ? 'Warnungen müssen bestätigt sein'
                : 'Variante akzeptieren'
            }
          >
            <Icon name="check" size={12} />
            Annehmen
          </button>
          <button
            type="button"
            className="btn btn--sm btn--ghost rr-action rr-action--bad"
            onClick={(e) => {
              e.stopPropagation();
              void singleDecision(c, 'rejected');
            }}
            title="Variante ablehnen"
          >
            <Icon name="x" size={12} />
            Ablehnen
          </button>
          <button
            type="button"
            className="btn btn--sm btn--ghost rr-action rr-action--neutral"
            onClick={(e) => {
              e.stopPropagation();
              void singleDecision(c, 'deferred');
            }}
            title="Variante zurückstellen"
          >
            <Icon name="pause" size={12} />
            Zurückstellen
          </button>
        </div>
      </li>
    );
  };

  return (
    <aside className="panel panel--right rr-panel" aria-label="Varianten">
      <header className="panel__head">
        <h2>
          <Icon name="chevron" size={14} /> Varianten
        </h2>
        <button
          type="button"
          className="btn btn--sm btn--ghost"
          onClick={() => {
            void loadCandidates();
            void fetchList(offset);
          }}
          disabled={state.candidatesLoading || listLoading}
          aria-label="Varianten aktualisieren"
        >
          <Icon name="refresh" size={12} />
          Aktualisieren
        </button>
      </header>

      <div className="rr-toolbar" role="toolbar" aria-label="Varianten Filter und Wiedergabe">
        <div className="rr-tabs" role="tablist" aria-label="Entscheidungsfilter">
          {DECISION_FILTERS.map((opt) => (
            <button
              key={opt.value}
              type="button"
              role="tab"
              aria-selected={filter === opt.value}
              className={`rr-tab ${filter === opt.value ? 'is-active' : ''}`}
              onClick={() => setFilter(opt.value)}
            >
              {opt.label}
            </button>
          ))}
        </div>
        <div className="rr-toolbar__row">
          <input
            type="search"
            className="rr-search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Suche Name/Quelle…"
            aria-label="Varianten durchsuchen"
          />
          <button
            type="button"
            className="btn btn--sm rr-seqbtn"
            onClick={() => void playSequence(false)}
            disabled={!onSequence || (visibleItems.length === 0 && !hasPlayableMarked)}
            title="Nicht abgelehnte Varianten der aktuellen Ansicht einmal abspielen"
          >
            <Icon name="play" size={12} />
            Sequenz
          </button>
          <button
            type="button"
            className="btn btn--sm rr-seqbtn"
            onClick={() => void playSequence(true)}
            disabled={!onSequence || (visibleItems.length === 0 && !hasPlayableMarked)}
            title="Nicht abgelehnte Varianten der aktuellen Ansicht in Schleife abspielen"
          >
            <Icon name="loop" size={12} />
            Endlos
          </button>
        </div>
        <div className="candidate-stats rr-stats" aria-live="polite">
          <span title="Gesamt">
            {total} gesamt
            {total > PAGE_LIMIT ? ` · Seite ${Math.floor(offset / PAGE_LIMIT) + 1}/${Math.max(1, Math.ceil(total / PAGE_LIMIT))}` : ''}
          </span>
          <span className="candidate-stats__dot candidate-stats__dot--open">{stats.unreviewed} offen</span>
          <span className="candidate-stats__dot candidate-stats__dot--ok">{stats.accepted} akzeptiert</span>
          <span className="candidate-stats__dot candidate-stats__dot--rej">{stats.rejected} abgelehnt</span>
          {stats.deferred > 0 ? (
            <span className="candidate-stats__dot">{stats.deferred} zurückgestellt</span>
          ) : null}
          {stats.withWarnings > 0 ? (
            <span className="candidate-stats__dot candidate-stats__dot--warn">
              {stats.withWarnings} mit Warnung
            </span>
          ) : null}
        </div>
      </div>

      <div className="rr-bulk" role="region" aria-label="Sammelbewertung">
        <div className="rr-bulk__head">
          <span>
            <strong>{markCount}</strong> markiert
            {selectedName ? (
              <span className="rr-selected" title={selectedName}>
                {' '}· aktiv: {selectedName}
              </span>
            ) : null}
          </span>
          <div className="rr-bulk__mark-actions">
            <button
              type="button"
              className="btn btn--sm btn--ghost"
              onClick={() => void markAllFiltered()}
              disabled={total === 0 || state.candidatesLoading || markingScope}
              title="Alle Kandidaten des aktuellen Server-Filters markieren"
            >
              Alle gefilterten
            </button>
            <button
              type="button"
              className="btn btn--sm btn--ghost"
              onClick={clearMarks}
              disabled={markCount === 0}
            >
              Leeren
            </button>
          </div>
        </div>
        <div className="rr-bulk__buttons" role="group" aria-label="Sammelaktion">
          <button
            type="button"
            className="btn btn--sm"
            onClick={() => requestBulk('accepted')}
            disabled={!studio || markCount === 0 || bulkBusy}
            title="Ausgewählte Varianten akzeptieren"
          >
            <Icon name="check" size={12} />
            Annehmen ({markCount})
          </button>
          <button
            type="button"
            className="btn btn--sm"
            onClick={() => requestBulk('rejected')}
            disabled={!studio || markCount === 0 || bulkBusy}
            title="Ausgewählte Varianten ablehnen"
          >
            <Icon name="x" size={12} />
            Ablehnen ({markCount})
          </button>
          <button
            type="button"
            className="btn btn--sm"
            onClick={() => requestBulk('deferred')}
            disabled={!studio || markCount === 0 || bulkBusy}
            title="Ausgewählte Varianten zurückstellen"
          >
            <Icon name="pause" size={12} />
            Zurückstellen ({markCount})
          </button>
          {canUndo ? (
            <button
              type="button"
              className="btn btn--sm"
              onClick={() => void undoBulk()}
              disabled={undoBusy}
              title="Letzte Sammelbewertung rückgängig machen"
              data-testid="rr-undo"
            >
              <Icon name="refresh" size={12} />
              {undoBusy ? 'Rückgängig…' : 'Undo'}
            </button>
          ) : null}
        </div>
        {lastBulk && lastBulk.counts ? (
          <div className="rr-bulk__summary" role="status">
            Zuletzt: {lastBulk.counts.applied ?? 0} übernommen · {lastBulk.counts.skipped ?? 0} übersprungen ·{' '}
            {lastBulk.counts.conflict ?? 0} Konflikt(e) · {lastBulk.counts.total ?? 0} gesamt
          </div>
        ) : null}
        {bulkError ? (
          <div className="inline-error" role="alert">
            <Icon name="alert" size={14} />
            <span>{bulkError}</span>
          </div>
        ) : null}
        {undoOutcome ? (
          <ul className="rr-undo-list" role="list">
            {undoOutcome.map((o) => (
              <li key={o.candidate_id} className={o.ok ? 'rr-undo-ok' : 'rr-undo-fail'}>
                <Icon name={o.ok ? 'check' : 'alert'} size={12} />
                <span title={o.name}>{o.name}</span>
                <span className="rr-undo-code">{o.ok ? 'rückgängig' : o.code ?? 'nicht möglich'}</span>
              </li>
            ))}
          </ul>
        ) : null}
      </div>

      {confirmDecision ? (
        <div
          className="rr-confirm"
          role="dialog"
          aria-modal="false"
          aria-labelledby="rr-confirm-title"
        >
          <div className="rr-confirm__body">
            <h3 id="rr-confirm-title">
              {confirmDecision === 'accepted'
                ? 'Sammelannahme bestätigen'
                : confirmDecision === 'rejected'
                  ? 'Sammelablehnung bestätigen'
                  : 'Sammel-Zurückstellen bestätigen'}
            </h3>
            <p>
              {markCount} markierte Variante(n) werden
              {confirmDecision === 'accepted'
                ? ' angenommen.'
                : confirmDecision === 'rejected'
                  ? ' abgelehnt.'
                  : ' zurückgestellt.'}
            </p>
            {confirmDecision === 'accepted' && missingAcks.length > 0 ? (
              <div className="inline-error" role="alert">
                <Icon name="alert" size={14} />
                <span>
                  {missingAcks.length} offene Warnungsbestätigung(en). Zuerst bestätigen:
                  {' '}
                  {missingAcks.slice(0, 3).map((entry) => {
                    const sep = entry.indexOf(': ');
                    if (sep < 0) return entry;
                    return `${entry.slice(0, sep)}: ${warningLabel(entry.slice(sep + 2))}`;
                  }).join(' · ')}
                  {missingAcks.length > 3 ? ' …' : ''}
                </span>
              </div>
            ) : null}
            <p className="rr-confirm__hint">
              Software behauptet nicht, dass Varianten angehört wurden – die Bestätigung ist
              eine ausdrückliche Nutzerentscheidung.
            </p>
          </div>
          <div className="rr-confirm__foot">
            <button
              type="button"
              className="btn btn--sm btn--ghost"
              onClick={() => setConfirmDecision(null)}
              disabled={bulkBusy}
            >
              Abbrechen
            </button>
            <button
              type="button"
              className="btn btn--sm btn--accent"
              onClick={() => void applyBulk()}
              disabled={
                bulkBusy ||
                markCount === 0 ||
                (confirmDecision === 'accepted' && missingAcks.length > 0)
              }
              data-testid="rr-bulk-confirm"
            >
              {bulkBusy ? 'Übernehme…' : 'Bestätigen'}
            </button>
          </div>
        </div>
      ) : null}

      {state.candidatesLoading || listLoading ? (
        <BusyBar active label="Varianten laden …" />
      ) : listError ? (
        <div className="inline-error" role="alert">
          <Icon name="alert" size={14} />
          <span>{listError}</span>
        </div>
      ) : state.candidatesError ? (
        <div className="inline-error" role="alert">
          <Icon name="alert" size={14} />
          <span>{state.candidatesError}</span>
        </div>
      ) : visibleItems.length === 0 ? (
        <EmptyState
          title="Keine Varianten"
          body={
            total > 0 && filter !== 'all'
              ? 'Keine Varianten im aktuellen Filter. Filter zurücksetzen.'
              : 'Rendere im Editor einen Bereich, um eine Variante zu erzeugen.'
          }
        />
      ) : (
        <div className="rr-scroll" ref={scrollRef}>
          <ul className="candidate-list rr-list" role="list">
            {visibleItems.map(renderRow)}
          </ul>
        </div>
      )}

      <footer className="rr-pager" role="navigation" aria-label="Variantenseiten">
        <button
          type="button"
          className="btn btn--sm btn--ghost"
          onClick={() => setOffset((o) => Math.max(0, o - PAGE_LIMIT))}
          disabled={!canPrev || listLoading}
          aria-label="Vorherige Seite"
        >
          Zurück
        </button>
        <span className="rr-pager__label">
          {total === 0
            ? 'Keine Varianten'
            : `${offset + 1}–${Math.min(offset + visibleItems.length, total)} von ${total}`}
        </span>
        <button
          type="button"
          className="btn btn--sm btn--ghost"
          onClick={() => setOffset((o) => o + PAGE_LIMIT)}
          disabled={!canNext || listLoading}
          aria-label="Nächste Seite"
        >
          Weiter
        </button>
      </footer>
    </aside>
  );
}

export default RightRail;
