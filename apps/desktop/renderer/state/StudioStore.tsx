import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useReducer,
  useRef,
  type ReactNode,
} from 'react';
import {
  RpcError,
  type Candidate,
  type ImportedItem,
  type PeaksResult,
  type Studio,
} from './studio-api';
import { useStudio } from './StudioProvider';
import { initialSnapshot, type SessionSummary, type StudioSnapshot } from './StudioState';

type Action =
  | { type: 'project/open'; id: string; name: string; root: string }
  | { type: 'project/clear' }
  | { type: 'items/loading' }
  | { type: 'items/loaded'; items: ImportedItem[]; selected: string | null }
  | { type: 'items/error'; message: string }
  | { type: 'items/select'; id: string }
  | { type: 'candidates/loading' }
  | { type: 'candidates/loaded'; items: Candidate[] }
  | { type: 'candidates/error'; message: string }
  | { type: 'candidates/select'; id: string | null }
  | { type: 'candidates/replace'; item: Candidate }
  | { type: 'peaks/loading' }
  | { type: 'peaks/loaded'; peaks: PeaksResult }
  | { type: 'peaks/error'; message: string }
  | { type: 'playhead/set'; frame: number | null }
  | { type: 'selection/set'; start: number; end: number } | { type: 'selection/clear' }
  | { type: 'render/done'; candidate: Candidate }
  | { type: 'candidates/total'; total: number }
  | { type: 'import/summary'; summary: SessionSummary };

function reducer(state: StudioSnapshot, action: Action): StudioSnapshot {
  switch (action.type) {
    case 'project/open':
      return {
        ...initialSnapshot,
        projectId: action.id,
        projectName: action.name,
        projectRoot: action.root,
      };
    case 'project/clear':
      return { ...initialSnapshot };
    case 'items/loading':
      return { ...state, itemsLoading: true, itemsError: null };
    case 'items/loaded': {
      const found = action.selected
        ? action.items.find((i) => i.assignment_id === action.selected)
        : undefined;
      return {
        ...state,
        itemsLoading: false,
        itemsError: null,
        items: action.items,
        selectedAssignmentId: action.selected,
        candidates: [],
        selectedCandidateId: null,
        peaks: null,
        selection: found && found.frames > 1 ? { start: 0, end: found.frames } : null,
        playheadFrame: null,
      };
    }
    case 'items/error':
      return { ...state, itemsLoading: false, itemsError: action.message };
    case 'items/select': {
      const found = state.items.find((i) => i.assignment_id === action.id);
      return {
        ...state,
        selectedAssignmentId: action.id,
        candidates: [],
        selectedCandidateId: null,
        peaks: null,
        peaksError: null,
        selection: found && found.frames > 1 ? { start: 0, end: found.frames } : null,
        playheadFrame: null,
        lastRender: null,
      };
    }
    case 'candidates/loading':
      return { ...state, candidatesLoading: true, candidatesError: null };
    case 'candidates/loaded':
      return { ...state, candidatesLoading: false, candidatesError: null, candidates: action.items };
    case 'candidates/total':
      return { ...state };
    case 'candidates/error':
      return { ...state, candidatesLoading: false, candidatesError: action.message };
    case 'candidates/select':
      return { ...state, selectedCandidateId: action.id };
    case 'candidates/replace': {
      const existing = state.candidates.some((c) => c.candidate_id === action.item.candidate_id);
      const items = existing
        ? state.candidates.map((c) => (c.candidate_id === action.item.candidate_id ? action.item : c))
        : [...state.candidates, action.item];
      return { ...state, candidates: items };
    }
    case 'peaks/loading':
      return { ...state, peaksLoading: true, peaksError: null };
    case 'peaks/loaded':
      return { ...state, peaksLoading: false, peaksError: null, peaks: action.peaks };
    case 'peaks/error':
      return { ...state, peaksLoading: false, peaksError: action.message };
    case 'playhead/set':
      return { ...state, playheadFrame: action.frame };
    case 'selection/set':
      return { ...state, selection: { start: action.start, end: action.end } };
    case 'selection/clear':
      return { ...state, selection: null };
    case 'render/done':
      return { ...state, lastRender: action.candidate };
    case 'import/summary':
      return { ...state, lastImport: action.summary };
    default:
      return state;
  }
}

export interface StudioStoreValue {
  state: StudioSnapshot;
  openProject(result: { project_id?: string; name?: string; root?: string }): Promise<void>;
  closeProject(): Promise<void>;
  refreshItems(assignSelect?: string | null): Promise<void>;
  selectItem(id: string): Promise<void>;
  loadCandidates(): Promise<void>;
  loadPeaks(artifact_id: string, assignmentId: string, frames?: number): Promise<void>;
  setSelection(start: number, end: number): void;
  clearSelection(): void;
  setPlayhead(frame: number | null): void;
  refreshPeaks(assignmentId: string, artifactId: string, frames?: number): Promise<void>;
  commitRender(args: {
    assignmentId: string;
    trackId: string;
    start: number;
    end: number;
    prefix?: string;
    baseName?: string;
    candidateId?: string;
    baseRevisionId?: string;
    expectedStateVersion?: number;
    recipe?: Record<string, unknown>;
  }): Promise<Candidate>;
  setDecision(
    candidate: Candidate,
    decision: 'accepted' | 'rejected' | 'deferred',
    ack?: string[],
  ): Promise<Candidate>;
  selectCandidate(id: string | null): void;
  refreshItemsAndCandidates(assignSelect?: string | null): Promise<void>;
}

const Ctx = createContext<StudioStoreValue | null>(null);

function errorText(err: unknown): string {
  if (err instanceof RpcError) return err.message;
  if (err instanceof Error) return err.message;
  return String(err);
}

async function newMutationToken(): Promise<string> {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

const PAGE_LIMIT = 200;
const MAX_PAGES = 100;

async function fetchAllPages<T>(
  studio: Studio,
  method: 'tracks.list' | 'candidates.list',
  unwrap?: (items: T[], total: number | null) => T[],
): Promise<T[]> {
  const collected: T[] = [];
  let offset = 0;
  for (let page = 0; page < MAX_PAGES; page += 1) {
    const res = (await studio.call(method, { limit: PAGE_LIMIT, offset })) as {
      items?: T[];
      total?: number;
    };
    const items = Array.isArray(res?.items) ? res.items : [];
    collected.push(...items);
    const total = typeof res?.total === 'number' ? res.total : null;
    if (items.length < PAGE_LIMIT) break;
    if (total !== null && collected.length >= total) break;
    if (items.length === 0) break;
    offset += PAGE_LIMIT;
  }
  return unwrap ? unwrap(collected, null) : collected;
}

export function StudioStoreProvider({ children }: { children: ReactNode }): JSX.Element {
  const { studio } = useStudio();
  const [state, dispatch] = useReducer(reducer, initialSnapshot);
  const stateRef = useRef(state);
  useEffect(() => {
    stateRef.current = state;
  }, [state]);
  const peaksAbort = useRef<AbortController | null>(null);

  const refreshItems = useCallback(
    async (assignSelect?: string | null) => {
      if (!studio) return;
      dispatch({ type: 'items/loading' });
      try {
        const items = await fetchAllPages<ImportedItem>(studio, 'tracks.list');
        let selected = assignSelect ?? null;
        if (selected && !items.some((i) => i.assignment_id === selected)) selected = null;
        if (!selected && items.length) selected = items[0]!.assignment_id;
        dispatch({ type: 'items/loaded', items, selected });
        if (selected) {
          const found = items.find((i) => i.assignment_id === selected);
          if (found) await loadPeaksInternal(found.artifact_id, found.assignment_id, found.frames);
        }
      } catch (err) {
        dispatch({ type: 'items/error', message: errorText(err) });
      }
    },
    [studio],
  );

  const loadPeaksInternal = useCallback(
    async (artifact_id: string, assignmentId: string, frames: number) => {
      if (!studio) return;
      const totalFrames = Math.floor(Number(frames));
      if (!Number.isFinite(totalFrames) || totalFrames <= 0) {
        dispatch({ type: 'peaks/error', message: 'Ungültige Länge der Quelle' });
        return;
      }
      peaksAbort.current?.abort();
      const ctrl = new AbortController();
      peaksAbort.current = ctrl;
      dispatch({ type: 'peaks/loading' });
      try {
        const bins = Math.max(1, Math.min(totalFrames, 2400));
        const res = (await studio.call(
          'media.peaks',
          { artifact_id, start_frame: 0, end_frame_exclusive: totalFrames, bins },
          { signal: ctrl.signal },
        )) as PeaksResult;
        if (ctrl.signal.aborted) return;
        if (stateRef.current.selectedAssignmentId !== assignmentId) return;
        dispatch({ type: 'peaks/loaded', peaks: res });
      } catch (err) {
        if (ctrl.signal.aborted) return;
        dispatch({ type: 'peaks/error', message: errorText(err) });
      }
    },
    [studio],
  );

  const loadPeaks = useCallback(
    async (artifact_id: string, assignmentId: string) => {
      const item = stateRef.current.items.find((i) => i.assignment_id === assignmentId);
      const frames = item?.frames ?? stateRef.current.peaks?.frames ?? 0;
      await loadPeaksInternal(artifact_id, assignmentId, frames);
    },
    [loadPeaksInternal],
  );

  const loadCandidates = useCallback(async () => {
    if (!studio) return;
    dispatch({ type: 'candidates/loading' });
    try {
      const items = await fetchAllPages<Candidate>(studio, 'candidates.list');
      dispatch({ type: 'candidates/loaded', items });
      dispatch({ type: 'candidates/total', total: items.length });
    } catch (err) {
      dispatch({ type: 'candidates/error', message: errorText(err) });
    }
  }, [studio]);

  const selectItem = useCallback(
    async (id: string) => {
      const current = stateRef.current;
      if (current.selectedAssignmentId === id) return;
      const item = current.items.find((i) => i.assignment_id === id);
      dispatch({ type: 'items/select', id });
      if (item) await loadPeaksInternal(item.artifact_id, id, item.frames);
      // Der Review-Bestand ist projektweit. Der Reducer leert beim
      // Quellenwechsel die Kandidatenliste; ohne Neuladen blieben Zähler und
      // Editor-Detail dauerhaft leer.
      await loadCandidates();
    },
    [loadPeaksInternal, loadCandidates],
  );

  const setSelection = useCallback((start: number, end: number) => {
    const clampedStart = Math.max(0, Math.floor(start));
    const clampedEnd = Math.max(clampedStart + 1, Math.ceil(end));
    const active = stateRef.current;
    const item = active.items.find((i) => i.assignment_id === active.selectedAssignmentId);
    const maxFrames = item && item.frames > 0 ? item.frames : Number.MAX_SAFE_INTEGER;
    dispatch({
      type: 'selection/set',
      start: Math.min(clampedStart, maxFrames - 1),
      end: Math.min(clampedEnd, maxFrames),
    });
  }, []);

  const clearSelection = useCallback(() => {
    dispatch({ type: 'selection/clear' });
  }, []);

  const setPlayhead = useCallback((frame: number | null) => {
    dispatch({ type: 'playhead/set', frame });
  }, []);

  const refreshPeaks = useCallback(
    async (assignmentId: string, artifactId: string, frames?: number) => {
      const item = stateRef.current.items.find((i) => i.assignment_id === assignmentId);
      const total = frames ?? item?.frames ?? stateRef.current.peaks?.frames ?? 0;
      await loadPeaksInternal(artifactId, assignmentId, total);
    },
    [loadPeaksInternal],
  );

  const commitRender = useCallback(
    async (args: {
      assignmentId: string;
      trackId: string;
      start: number;
      end: number;
      prefix?: string;
      baseName?: string;
      candidateId?: string;
      baseRevisionId?: string;
      expectedStateVersion?: number;
      recipe?: Record<string, unknown>;
    }) => {
      if (!studio) throw new Error('Kein Controller');
      const token = await newMutationToken();
      const params: Record<string, unknown> = {
        assignment_id: args.assignmentId,
        track_id: args.trackId,
        start_frame: args.start,
        end_frame_exclusive: args.end,
        mutation_token: token,
      };
      if (args.prefix) params['prefix'] = args.prefix;
      if (args.baseName) params['base_name'] = args.baseName;
      if (args.candidateId) params['candidate_id'] = args.candidateId;
      if (args.baseRevisionId) params['base_revision_id'] = args.baseRevisionId;
      if (typeof args.expectedStateVersion === 'number')
        params['expected_state_version'] = args.expectedStateVersion;
      if (args.recipe) params['recipe'] = args.recipe;
      const res = (await studio.call('editor.commit', params)) as Candidate;
      dispatch({ type: 'render/done', candidate: res });
      dispatch({ type: 'candidates/replace', item: res });
      return res;
    },
    [studio],
  );

  const setDecision = useCallback(
    async (
      candidate: Candidate,
      decision: 'accepted' | 'rejected' | 'deferred',
      ack: string[] = [],
    ) => {
      if (!studio) throw new Error('Kein Controller');
      if (decision === 'accepted' && candidate.warnings.length > 0) {
        const wanted = new Set(candidate.warnings);
        for (const w of wanted) {
          if (!ack.includes(w)) throw new Error('Warnungen müssen bestätigt werden');
        }
      }
      const token = await newMutationToken();
      const params: Record<string, unknown> = {
        candidate_id: candidate.candidate_id,
        revision_id: candidate.revision_id,
        expected_state_version: candidate.state_version,
        decision,
        mutation_token: token,
      };
      if (decision === 'accepted' && ack.length) params['ack'] = ack.slice();
      await studio.call('review.set', params);
      // Nach jeder Entscheidung Liste neu laden, um serverseitige
      // state_version und decision zu übernehmen.
      const items = await fetchAllPages<Candidate>(studio, 'candidates.list');
      dispatch({ type: 'candidates/loaded', items });
      const refreshed =
        items.find((c) => c.candidate_id === candidate.candidate_id) ?? candidate;
      return refreshed;
    },
    [studio],
  );

  const selectCandidate = useCallback((id: string | null) => {
    dispatch({ type: 'candidates/select', id });
  }, []);

  const openProject = useCallback(
    async (result: { project_id?: string; name?: string; root?: string }) => {
      dispatch({
        type: 'project/open',
        id: String(result.project_id ?? ''),
        name: String(result.name ?? ''),
        root: String(result.root ?? ''),
      });
      await refreshItems(null);
      await loadCandidates();
    },
    [refreshItems, loadCandidates],
  );

  const closeProject = useCallback(async () => {
    if (!studio) {
      dispatch({ type: 'project/clear' });
      return;
    }
    // Fehler nicht verschlucken: Bei ungewissem Ergebnis bleibt das Projekt
    // geoeffnet; der Aufrufer meldet den Fehler und kehrt nicht zum Start
    // zurueck. Ein falsches "geschlossen" wuerde einen weiterhin offenen
    // Controller-Zustand verschleiern.
    await studio.call('project.close', {});
    peaksAbort.current?.abort();
    dispatch({ type: 'project/clear' });
  }, [studio]);

  const refreshItemsAndCandidates = useCallback(
    async (assignSelect?: string | null) => {
      await refreshItems(assignSelect);
      await loadCandidates();
    },
    [refreshItems, loadCandidates],
  );

  const value = useMemo<StudioStoreValue>(
    () => ({
      state,
      openProject,
      closeProject,
      refreshItems,
      selectItem,
      loadCandidates,
      loadPeaks,
      setSelection,
      clearSelection,
      setPlayhead,
      refreshPeaks,
      commitRender,
      setDecision,
      selectCandidate,
      refreshItemsAndCandidates,
    }),
    [
      state,
      openProject,
      closeProject,
      refreshItems,
      selectItem,
      loadCandidates,
      loadPeaks,
      setSelection,
      clearSelection,
      setPlayhead,
      refreshPeaks,
      commitRender,
      setDecision,
      selectCandidate,
      refreshItemsAndCandidates,
    ],
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useStudioStore(): StudioStoreValue {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error('useStudioStore benötigt StudioStoreProvider');
  return ctx;
}
