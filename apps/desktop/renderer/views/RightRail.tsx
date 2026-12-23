import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useEscapeClose } from '../state/useEscapeClose';
import { useStudio } from '../state/StudioProvider';
import { newMutationToken, useStudioStore, type Decision } from '../state/StudioStore';
import { type Candidate } from '../state/studio-api';
import { describeError, describeWarning } from '../state/errors';
import { t } from '../i18n/index.ts';
import { useLang } from '../i18n/useLang.ts';
import { Icon } from '../components/Icon';
import { BusyBar, EmptyState } from '../components/Busy';
import { InlineError } from '../components/InlineError';
import { CandidateRow } from './CandidateRow';
import type { PlaySequence } from './CenterView';
import './review.css';

export interface RightRailProps {
  onSequence?: PlaySequence;
}

type FilterDecision = 'all' | 'unreviewed' | 'accepted' | 'rejected' | 'deferred' | 'warnings';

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
// Beschriftung: review.filter.<wert>
const DECISION_FILTERS: readonly FilterDecision[] = [
  'all',
  'unreviewed',
  'accepted',
  'rejected',
  'deferred',
  'warnings',
];

function errorText(err: unknown): string {
  if (err instanceof Error) return err.message;
  return t('review.unknownError');
}

export function RightRail({ onSequence }: RightRailProps): JSX.Element {
  const lang = useLang();
  const { studio, notify, notifyError } = useStudio();
  const {
    state,
    prefs,
    setPrefs,
    loadCandidates,
    decide,
    undoLast,
    recordUndo,
    dropUndo,
    hasUndo,
    isAcked,
    setAcks,
    focusCandidate,
    setVisibleList,
  } = useStudioStore();

  const [filter, setFilter] = useState<FilterDecision>('all');
  const [search, setSearch] = useState('');
  const [offset, setOffset] = useState(0);
  const [filtered, setFiltered] = useState<Candidate[]>([]);
  const [total, setTotal] = useState(0);
  const [loadedOffset, setLoadedOffset] = useState(0);
  const [counts, setCounts] = useState<ScopeCounts | null>(null);
  const [listLoading, setListLoading] = useState(false);
  const [listError, setListError] = useState<string | null>(null);

  const [marked, setMarked] = useState<Set<string>>(() => new Set());
  const [markingScope, setMarkingScope] = useState(false);
  const [bulkBusy, setBulkBusy] = useState(false);
  const [bulkError, setBulkError] = useState<string | null>(null);
  const [confirmDecision, setConfirmDecision] = useState<Decision | null>(null);
  const [lastBulk, setLastBulk] = useState<BulkResponse | null>(null);
  const [lastBulkActions, setLastBulkActions] = useState<BulkAction[]>([]);
  const [undoBusy, setUndoBusy] = useState(false);
  const [undoOutcome, setUndoOutcome] = useState<UndoOutcome[] | null>(null);

  useEscapeClose(confirmDecision !== null, () => setConfirmDecision(null), bulkBusy);

  const requestIdRef = useRef(0);
  /** Nach dem Blättern per Pfeiltaste zu wählende Zeile der neuen Seite. */
  const edgeRef = useRef<'first' | 'last' | null>(null);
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
        setLoadedOffset(nextOffset);
        setTotal(typeof res?.total === 'number' ? res.total : 0);
        setCounts(res?.counts && typeof res.counts.total === 'number' ? res.counts : null);
      } catch (err) {
        if (!mountedRef.current || requestIdRef.current !== reqId) return;
        edgeRef.current = null;
        setListError(errorText(err));
      } finally {
        if (mountedRef.current && requestIdRef.current === reqId) setListLoading(false);
      }
    },
    [studio, decisionParam, trimmedSearch, filter],
  );

  const fetchListRef = useRef(fetchList);
  fetchListRef.current = fetchList;
  const offsetRef = useRef(offset);
  offsetRef.current = offset;
  const refetch = useCallback(() => fetchListRef.current(offsetRef.current), []);

  useEffect(() => {
    void fetchList(offset);
  }, [fetchList, offset]);

  // Schnell aufeinanderfolgende Entscheidungen lösen nur eine Abfrage aus.
  useEffect(() => {
    const timer = window.setTimeout(() => void refetch(), 120);
    return () => window.clearTimeout(timer);
  }, [state.candidates, refetch]);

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

  // Der Store kennt Entscheidungen und neue Fassungen vor der Listenabfrage;
  // je Variante gilt der neuere Stand.
  const latest = useMemo(
    () => new Map(state.candidates.map((c) => [c.candidate_id, c])),
    [state.candidates],
  );
  const visibleItems = useMemo(
    () =>
      filtered.map((c) => {
        const known = latest.get(c.candidate_id);
        return known && known.state_version > c.state_version ? known : c;
      }),
    [filtered, latest],
  );

  const sourceArtifacts = useMemo(
    () => new Map(state.items.map((i) => [i.track_id, i.artifact_id])),
    [state.items],
  );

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
    for (const c of visibleItems) known.set(c.candidate_id, c);
    const out: Candidate[] = [];
    for (const id of marked) {
      const c = known.get(id);
      if (c) out.push(c);
    }
    return out;
  }, [marked, state.candidates, visibleItems]);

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
    if (!items.length) notify(t('review.sequenceEnded'));
    return items;
  }, [notify]);

  const clearMarks = useCallback(() => {
    setMarked(new Set());
  }, []);

  const missingAcks = useMemo<string[]>(() => {
    if (confirmDecision !== 'accepted') return [];
    const missing: string[] = [];
    for (const c of markedCandidates) {
      for (const w of c.warnings) {
        if (!isAcked(c, w)) {
          missing.push(`${c.name || c.candidate_id.slice(0, 8)}: ${describeWarning(w)}`);
        }
      }
    }
    return missing;
    // `lang`: die Liste enthält übersetzte Warnungstexte.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [confirmDecision, markedCandidates, isAcked, lang]);

  const requestBulk = useCallback(
    (decision: Decision) => {
      setBulkError(null);
      setUndoOutcome(null);
      if (!markedCandidates.length) {
        setBulkError(t('review.noneMarked'));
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
      setBulkError(t('review.noneMarked'));
      return;
    }
    if (decision === 'accepted') {
      for (const c of items) {
        if (c.warnings.some((w) => !isAcked(c, w))) {
          setBulkError(t('review.acksRequired'));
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
        const allAcked = wanted.every((w) => isAcked(c, w));
        if (allAcked) entry['ack'] = wanted.slice();
      }
      return entry;
    };
    try {
      // Serverseitige Obergrenze je Aufruf ist 200; größere Markierungen
      // werden in independente, aber vollständig protokollierte Chunks geteilt.
      for (let start = 0; start < items.length; start += BULK_LIMIT) {
        const chunk = items.slice(start, start + BULK_LIMIT);
        const token = newMutationToken();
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
          const ids = res.applied_ids.flatMap((e) => (e.candidate_id ? [e.candidate_id] : []));
          recordUndo(actionId, ids);
          // Erledigte Markierungen lösen; Konflikte bleiben markiert.
          setMarked((prev) => new Set([...prev].filter((id) => !ids.includes(id))));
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
          t('review.bulkNotApplied', {
            details: [
              t('review.countApplied', { count: applied }),
              t('review.countSkipped', { count: skipped }),
              t('review.countConflicts', { count: conflict }),
            ].join(' · '),
          }),
          'error',
        );
      } else {
        notify(
          t('review.bulkDone', {
            details: [
              t('review.countApplied', { count: applied }),
              ...(skipped ? [t('review.countSkipped', { count: skipped })] : []),
              ...(conflict ? [t('review.countConflicts', { count: conflict })] : []),
            ].join(' · '),
          }),
        );
      }
      if (failedConflicts.length > 0 && failedConflicts[0]?.code) {
        setBulkError(failedConflicts[0].code);
      }
      await loadCandidates();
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
      }
      const msg = errorText(err);
      setBulkError(msg);
      notifyError(msg, t('review.bulkFailedPrefix'));
    } finally {
      if (mountedRef.current) setBulkBusy(false);
    }
  }, [studio, confirmDecision, markedCandidates, isAcked, notify, notifyError, recordUndo, loadCandidates]);

  // Strg+Z kann die Sammelaktion schon zurückgenommen haben.
  const canUndo = useMemo(
    () => lastBulkActions.some((action) => hasUndo(action.action_id)),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [lastBulkActions, state.undoCount, hasUndo],
  );

  const undoBulk = useCallback(async () => {
    if (!studio || lastBulkActions.length === 0) return;
    const applied = lastBulkActions.flatMap((action) =>
      action.applied_ids.map((entry) => ({ actionId: action.action_id, entry })),
    );
    if (!applied.length) {
      setBulkError(t('review.nothingToUndo'));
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
          await studio.call('review.undo', {
            action_id: actionId,
            candidate_id: candidateId,
            expected_state_version: version,
            mutation_token: newMutationToken(),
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
      setLastBulkActions([]);
      dropUndo(lastBulkActions.map((action) => action.action_id));
      const okCount = outcomes.filter((o) => o.ok).length;
      const failCount = outcomes.length - okCount;
      notify(
        t('review.undoDone', {
          details: [
            t('review.countApplied', { count: okCount }),
            ...(failCount ? [t('review.countFailed', { count: failCount })] : []),
          ].join(' · '),
        }),
        failCount > 0 && okCount === 0 ? 'error' : 'info',
      );
      await loadCandidates();
    } catch (err) {
      if (!mountedRef.current) return;
      setBulkError(errorText(err));
    } finally {
      if (mountedRef.current) setUndoBusy(false);
    }
  }, [studio, lastBulkActions, markedCandidates, state.candidates, notify, dropUndo, loadCandidates]);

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
          notify(t('review.nothingPlayable'));
          return;
        }
        onSequence(
          ordered,
          loop,
          loop ? nextSequenceRound : undefined,
        );
      } catch (err) {
        if (mountedRef.current) notifyError(err);
      }
    },
    [onSequence, nextSequenceRound, notify, notifyError],
  );

  const handlePlay = useCallback((c: Candidate) => focusCandidate(c, 'force'), [focusCandidate]);
  const handleSelect = useCallback((c: Candidate) => focusCandidate(c), [focusCandidate]);
  const handleDecide = useCallback(
    (c: Candidate, decision: Decision) => void decide(c, decision),
    [decide],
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

  // Pfeiltasten und „Nach Entscheidung weiter“ folgen genau dieser Reihenfolge,
  // auch über den Seitenrand hinaus.
  useEffect(() => {
    setVisibleList({
      items: visibleItems,
      page: (direction) => {
        const next = offset + direction * PAGE_LIMIT;
        if (next < 0 || next >= total) return false;
        edgeRef.current = direction > 0 ? 'first' : 'last';
        setOffset(next);
        return true;
      },
    });
  }, [visibleItems, offset, total, setVisibleList]);
  useEffect(() => {
    const edge = edgeRef.current;
    if (!edge || loadedOffset !== offset) return;
    edgeRef.current = null;
    const target = edge === 'first' ? visibleItems[0] : visibleItems.at(-1);
    if (target) focusCandidate(target);
  }, [visibleItems, loadedOffset, offset, focusCandidate]);

  // Nur bei neuer Auswahl nachführen; sonst bleibt die Scrollposition stehen.
  useEffect(() => {
    if (!activeId) return;
    scrollRef.current
      ?.querySelector(`[data-candidate-id="${CSS.escape(activeId)}"]`)
      ?.scrollIntoView({ block: 'nearest' });
  }, [activeId, loadedOffset]);

  const markCount = markedCandidates.length;
  // Markierte Varianten gelten filteruebergreifend; Sequenz/Endlos duerfen
  // auch dann nicht gesperrt sein, wenn der aktuelle Filter keine Treffer hat.
  const hasPlayableMarked = markedCandidates.some((c) => c.decision !== 'rejected');

  useEffect(() => {
    setUndoOutcome(null);
  }, [confirmDecision]);

  return (
    <aside className="panel panel--right rr-panel" aria-label={t('review.title')}>
      <header className="panel__head">
        <h2>
          <Icon name="chevron" size={14} /> {t('review.title')}
        </h2>
        <button
          type="button"
          className="btn btn--sm btn--ghost"
          onClick={() => {
            void loadCandidates();
            void refetch();
          }}
          disabled={state.candidatesLoading || listLoading}
          aria-label={t('review.refreshAria')}
        >
          <Icon name="refresh" size={12} />
          {t('review.refresh')}
        </button>
      </header>

      <div className="rr-toolbar" role="toolbar" aria-label={t('review.toolbarAria')}>
        <div className="rr-tabs" role="tablist" aria-label={t('review.filterAria')}>
          {DECISION_FILTERS.map((value) => (
            <button
              key={value}
              type="button"
              role="tab"
              aria-selected={filter === value}
              className={`rr-tab ${filter === value ? 'is-active' : ''}`}
              onClick={() => setFilter(value)}
            >
              {t(`review.filter.${value}`)}
            </button>
          ))}
        </div>
        <div className="rr-toolbar__row">
          <input
            type="search"
            className="rr-search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t('review.searchPlaceholder')}
            aria-label={t('review.searchAria')}
          />
          <button
            type="button"
            className="btn btn--sm rr-seqbtn"
            onClick={() => void playSequence(false)}
            disabled={!onSequence || (visibleItems.length === 0 && !hasPlayableMarked)}
            title={t('review.sequenceTitle')}
          >
            <Icon name="play" size={12} />
            {t('review.sequence')}
          </button>
          <button
            type="button"
            className="btn btn--sm rr-seqbtn"
            onClick={() => void playSequence(true)}
            disabled={!onSequence || (visibleItems.length === 0 && !hasPlayableMarked)}
            title={t('review.endlessTitle')}
          >
            <Icon name="loop" size={12} />
            {t('review.endless')}
          </button>
        </div>
        <div className="rr-options">
          <label title={t('review.autoPlayTitle')}>
            <input
              type="checkbox"
              checked={prefs.autoPlay}
              onChange={(e) => setPrefs({ autoPlay: e.target.checked })}
              data-testid="pref-autoplay"
            />
            {t('review.autoPlay')}
          </label>
          <label title={t('review.advanceTitle')}>
            <input
              type="checkbox"
              checked={prefs.advance}
              onChange={(e) => setPrefs({ advance: e.target.checked })}
              data-testid="pref-advance"
            />
            {t('review.advance')}
          </label>
          <button
            type="button"
            className="btn btn--sm btn--ghost"
            onClick={() => void undoLast()}
            disabled={state.undoCount === 0}
            title={t('review.undoLastTitle')}
            data-testid="undo-decision"
          >
            {t('review.undoLast')}
          </button>
        </div>
        <div className="candidate-stats rr-stats" aria-live="polite">
          <span title={t('review.statTotalTitle')}>
            {total > PAGE_LIMIT
              ? t('review.statTotalPaged', {
                  count: total,
                  page: Math.floor(offset / PAGE_LIMIT) + 1,
                  pages: Math.max(1, Math.ceil(total / PAGE_LIMIT)),
                })
              : t('review.statTotal', { count: total })}
          </span>
          <span className="candidate-stats__dot candidate-stats__dot--open">{t('review.statOpen', { count: stats.unreviewed })}</span>
          <span className="candidate-stats__dot candidate-stats__dot--ok">{t('review.statAccepted', { count: stats.accepted })}</span>
          <span className="candidate-stats__dot candidate-stats__dot--rej">{t('review.statRejected', { count: stats.rejected })}</span>
          {stats.deferred > 0 ? (
            <span className="candidate-stats__dot">{t('review.statDeferred', { count: stats.deferred })}</span>
          ) : null}
          {stats.withWarnings > 0 ? (
            <span className="candidate-stats__dot candidate-stats__dot--warn">
              {t('review.statWarnings', { count: stats.withWarnings })}
            </span>
          ) : null}
        </div>
      </div>

      <div className="rr-bulk" role="region" aria-label={t('review.bulkAria')}>
        <div className="rr-bulk__head">
          <span>
            <strong>{markCount}</strong> {t('review.markedSuffix')}
            {selectedName ? (
              <span className="rr-selected" title={selectedName}>
                {' '}{t('review.activeClip', { name: selectedName })}
              </span>
            ) : null}
          </span>
          <div className="rr-bulk__mark-actions">
            <button
              type="button"
              className="btn btn--sm btn--ghost"
              onClick={() => void markAllFiltered()}
              disabled={total === 0 || state.candidatesLoading || markingScope}
              title={t('review.markFilteredTitle')}
            >
              {t('review.markFiltered')}
            </button>
            <button
              type="button"
              className="btn btn--sm btn--ghost"
              onClick={clearMarks}
              disabled={markCount === 0}
            >
              {t('review.clearMarks')}
            </button>
          </div>
        </div>
        <div className="rr-bulk__buttons" role="group" aria-label={t('review.bulkActionsAria')}>
          <button
            type="button"
            className="btn btn--sm"
            onClick={() => requestBulk('accepted')}
            disabled={!studio || markCount === 0 || bulkBusy}
            title={t('review.bulkAcceptTitle')}
          >
            <Icon name="check" size={12} />
            {t('review.bulkAccept', { count: markCount })}
          </button>
          <button
            type="button"
            className="btn btn--sm"
            onClick={() => requestBulk('rejected')}
            disabled={!studio || markCount === 0 || bulkBusy}
            title={t('review.bulkRejectTitle')}
          >
            <Icon name="x" size={12} />
            {t('review.bulkReject', { count: markCount })}
          </button>
          <button
            type="button"
            className="btn btn--sm"
            onClick={() => requestBulk('deferred')}
            disabled={!studio || markCount === 0 || bulkBusy}
            title={t('review.bulkDeferTitle')}
          >
            <Icon name="pause" size={12} />
            {t('review.bulkDefer', { count: markCount })}
          </button>
          {canUndo ? (
            <button
              type="button"
              className="btn btn--sm"
              onClick={() => void undoBulk()}
              disabled={undoBusy}
              title={t('review.bulkUndoTitle')}
              data-testid="rr-undo"
            >
              <Icon name="refresh" size={12} />
              {undoBusy ? t('review.bulkUndoBusy') : t('review.bulkUndo')}
            </button>
          ) : null}
        </div>
        {lastBulk && lastBulk.counts ? (
          <div className="rr-bulk__summary" role="status">
            {t('review.bulkSummary', {
              applied: lastBulk.counts.applied ?? 0,
              skipped: lastBulk.counts.skipped ?? 0,
              count: lastBulk.counts.conflict ?? 0,
              total: lastBulk.counts.total ?? 0,
            })}
          </div>
        ) : null}
        {bulkError ? <InlineError error={bulkError} /> : null}
        {undoOutcome ? (
          <ul className="rr-undo-list" role="list">
            {undoOutcome.map((o) => (
              <li key={o.candidate_id} className={o.ok ? 'rr-undo-ok' : 'rr-undo-fail'}>
                <Icon name={o.ok ? 'check' : 'alert'} size={12} />
                <span title={o.name}>{o.name}</span>
                <span className="rr-undo-code" title={o.code}>
                  {o.ok ? t('review.undone') : o.code ? describeError(o.code) : t('review.notPossible')}
                </span>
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
              {t(`review.confirmTitle.${confirmDecision}`)}
            </h3>
            <p>
              {t(`review.confirmBody.${confirmDecision}`, { count: markCount })}
            </p>
            {confirmDecision === 'accepted' && missingAcks.length > 0 ? (
              <div className="inline-error" role="alert">
                <Icon name="alert" size={14} />
                <span>
                  {t('review.missingAcks', {
                    count: missingAcks.length,
                    list: missingAcks.slice(0, 3).join(' · ') + (missingAcks.length > 3 ? ' …' : ''),
                  })}
                </span>
              </div>
            ) : null}
            <p className="rr-confirm__hint">
              {t('review.confirmHint')}
            </p>
          </div>
          <div className="rr-confirm__foot">
            <button
              type="button"
              className="btn btn--sm btn--ghost"
              onClick={() => setConfirmDecision(null)}
              disabled={bulkBusy}
            >
              {t('review.cancel')}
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
              {bulkBusy ? t('review.confirmBusy') : t('review.confirm')}
            </button>
          </div>
        </div>
      ) : null}

      {/* Die Liste bleibt beim Nachladen stehen; der Hinweis liegt darüber. */}
      <div className="rr-loading">
        <BusyBar active={state.candidatesLoading || listLoading} label={t('review.loading')} />
      </div>
      {listError ?? state.candidatesError ? (
        <InlineError error={(listError ?? state.candidatesError)!} />
      ) : null}
      <div className="rr-scroll" ref={scrollRef}>
        {visibleItems.length > 0 ? (
          <ul className="candidate-list rr-list" role="list">
            {visibleItems.map((c) => (
              <CandidateRow
                key={c.candidate_id}
                candidate={c}
                active={c.candidate_id === activeId}
                marked={marked.has(c.candidate_id)}
                acks={state.acks}
                studio={studio}
                sourceArtifactId={sourceArtifacts.get(c.track_id) ?? null}
                onSelect={handleSelect}
                onPlay={handlePlay}
                onMark={toggleMark}
                onAck={setAcks}
                onDecide={handleDecide}
              />
            ))}
          </ul>
        ) : listLoading || state.candidatesLoading || listError || state.candidatesError ? null : (
          <EmptyState
            title={t('review.emptyTitle')}
            body={
              filter !== 'all' || trimmedSearch
                ? t('review.emptyFiltered')
                : t('review.emptyBody')
            }
          />
        )}
      </div>

      <footer className="rr-pager" role="navigation" aria-label={t('review.pagerAria')}>
        <button
          type="button"
          className="btn btn--sm btn--ghost"
          onClick={() => setOffset((o) => Math.max(0, o - PAGE_LIMIT))}
          disabled={!canPrev || listLoading}
          aria-label={t('review.prevAria')}
        >
          {t('review.prev')}
        </button>
        <span className="rr-pager__label">
          {total === 0
            ? t('review.emptyTitle')
            : t('review.pageRange', {
                from: offset + 1,
                to: Math.min(offset + visibleItems.length, total),
                total,
              })}
        </span>
        <button
          type="button"
          className="btn btn--sm btn--ghost"
          onClick={() => setOffset((o) => o + PAGE_LIMIT)}
          disabled={!canNext || listLoading}
          aria-label={t('review.nextAria')}
        >
          {t('review.next')}
        </button>
      </footer>
    </aside>
  );
}

export default RightRail;
