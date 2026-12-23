import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import {
  type Candidate,
  type ImportedItem,
  type PeaksResult,
  type Studio,
} from './studio-api';
import { t } from '../i18n/index.ts';
import { describeError } from './errors';
import { loadPeaks } from './peaks';
import { loadPrefs, savePrefs, type ReviewPrefs } from './prefs';
import type { Recipe } from './recipes';
import { useStudio } from './StudioProvider';
import { ackKey, initialSnapshot, type FocusPlay, type StudioSnapshot } from './StudioState';
import { clampSelection } from './timing';

export type Decision = 'accepted' | 'rejected' | 'deferred';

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
  | { type: 'candidates/focus'; item: Candidate; play: FocusPlay }
  | { type: 'candidates/replace'; item: Candidate }
  | { type: 'acks/set'; revisionId: string; codes: readonly string[]; on: boolean }
  | { type: 'undo/count'; count: number }
  | { type: 'peaks/loading' }
  | { type: 'peaks/loaded'; peaks: PeaksResult }
  | { type: 'peaks/error'; message: string }
  | { type: 'selection/set'; start: number; end: number }
  | { type: 'selection/clear' }
  | { type: 'render/done'; candidate: Candidate };

/** Zustand, der an der gewählten Quelle hängt. */
function sourceReset(items: ImportedItem[], id: string | null) {
  const found = items.find((i) => i.assignment_id === id);
  return {
    selectedAssignmentId: id,
    selectedCandidateId: null,
    peaks: null,
    peaksLoading: false,
    peaksError: null,
    selection: found && found.frames > 1 ? { start: 0, end: found.frames } : null,
    lastRender: null,
  };
}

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
    case 'items/loaded':
      return {
        ...state,
        itemsLoading: false,
        itemsError: null,
        items: action.items,
        ...sourceReset(action.items, action.selected),
      };
    case 'items/error':
      return { ...state, itemsLoading: false, itemsError: action.message };
    case 'items/select':
      return { ...state, ...sourceReset(state.items, action.id) };
    case 'candidates/loading':
      return { ...state, candidatesLoading: true, candidatesError: null };
    case 'candidates/loaded': {
      // Eine Entscheidung während des Ladens ist neuer als die Antwort.
      const known = new Map(state.candidates.map((c) => [c.candidate_id, c]));
      const candidates = action.items.map((c) => {
        const old = known.get(c.candidate_id);
        return old && old.state_version > c.state_version ? old : c;
      });
      return { ...state, candidatesLoading: false, candidatesError: null, candidates };
    }
    case 'candidates/error':
      return { ...state, candidatesLoading: false, candidatesError: action.message };
    case 'candidates/select':
      return { ...state, selectedCandidateId: action.id };
    case 'candidates/focus': {
      const c = action.item;
      const moved = c.assignment_id !== state.selectedAssignmentId;
      const known = state.candidates.some((x) => x.candidate_id === c.candidate_id);
      return {
        ...state,
        ...(moved ? sourceReset(state.items, c.assignment_id) : {}),
        candidates: known ? state.candidates : [...state.candidates, c],
        selectedCandidateId: c.candidate_id,
        selection: { start: c.start_frame, end: c.end_frame_exclusive },
        focus: {
          nonce: (state.focus?.nonce ?? 0) + 1,
          start: c.start_frame,
          end: c.end_frame_exclusive,
          play: action.play,
        },
      };
    }
    case 'candidates/replace': {
      const existing = state.candidates.some((c) => c.candidate_id === action.item.candidate_id);
      const candidates = existing
        ? state.candidates.map((c) => (c.candidate_id === action.item.candidate_id ? action.item : c))
        : [...state.candidates, action.item];
      return { ...state, candidates };
    }
    case 'acks/set': {
      const acks: Record<string, true> = { ...state.acks };
      for (const code of action.codes) {
        const key = ackKey(action.revisionId, code);
        if (action.on) acks[key] = true;
        else delete acks[key];
      }
      return { ...state, acks };
    }
    case 'undo/count':
      return { ...state, undoCount: action.count };
    case 'peaks/loading':
      return { ...state, peaksLoading: true, peaksError: null };
    case 'peaks/loaded':
      return { ...state, peaksLoading: false, peaksError: null, peaks: action.peaks };
    case 'peaks/error':
      return { ...state, peaksLoading: false, peaksError: action.message };
    case 'selection/set':
      return { ...state, selection: { start: action.start, end: action.end } };
    case 'selection/clear':
      return { ...state, selection: null };
    case 'render/done':
      return { ...state, lastRender: action.candidate };
    default:
      return state;
  }
}

interface VisibleList {
  items: Candidate[];
  /** Blättert in der Liste weiter; true, wenn es eine weitere Seite gibt. */
  page(direction: 1 | -1): boolean;
}

export interface StudioStoreValue {
  state: StudioSnapshot;
  /** Aktueller Stand, auch nach einem await. */
  getState(): StudioSnapshot;
  prefs: ReviewPrefs;
  setPrefs(patch: Partial<ReviewPrefs>): void;
  openProject(result: { project_id?: string; name?: string; root?: string }): Promise<void>;
  closeProject(): Promise<void>;
  refreshItems(assignSelect?: string | null): Promise<void>;
  selectItem(id: string): Promise<void>;
  loadCandidates(): Promise<void>;
  setSelection(start: number, end: number): void;
  clearSelection(): void;
  commitRender(args: {
    assignmentId: string;
    trackId: string;
    start: number;
    end: number;
    prefix?: string;
    baseName?: string;
    recipe: Recipe;
  }): Promise<Candidate>;
  /** Rendert den Schnitt neu und macht ihn sofort zur aktuellen Fassung. */
  updateClip(candidate: Candidate, start: number, end: number, recipe: Recipe): Promise<Candidate>;
  /** Entscheidet, meldet das Ergebnis und geht je nach Einstellung weiter. */
  decide(candidate: Candidate, decision: Decision): Promise<boolean>;
  undoLast(): Promise<void>;
  recordUndo(actionId: string, candidateIds: string[]): void;
  dropUndo(actionIds: string[]): void;
  hasUndo(actionId: string): boolean;
  isAcked(candidate: Pick<Candidate, 'revision_id'>, code: string): boolean;
  setAcks(candidate: Pick<Candidate, 'revision_id'>, codes: readonly string[], on: boolean): void;
  /** Wählt eine Variante samt Quelle, Bereich und Ansicht. */
  focusCandidate(candidate: Candidate, play?: FocusPlay): void;
  selectCandidate(id: string | null): void;
  /** Bewegt die Auswahl in der sichtbaren Reihenfolge der Liste. */
  moveSelection(direction: 1 | -1): boolean;
  setVisibleList(list: VisibleList): void;
  /** Während einer Sequenz folgt die Auswahl der Wiedergabe. */
  setFollowing(on: boolean): void;
  refreshItemsAndCandidates(assignSelect?: string | null): Promise<void>;
}

const Ctx = createContext<StudioStoreValue | null>(null);

function errorText(err: unknown): string {
  if (err instanceof Error) return err.message;
  return String(err);
}

export function newMutationToken(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

const PAGE_LIMIT = 200;
const MAX_PAGES = 100;
const OVERVIEW_BINS = 2400;

async function fetchAllPages<T>(
  studio: Studio,
  method: 'tracks.list' | 'candidates.list',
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
    offset += PAGE_LIMIT;
  }
  return collected;
}

export function StudioStoreProvider({ children }: { children: ReactNode }): JSX.Element {
  const { studio, notify, notifyError } = useStudio();
  const [state, setState] = useState(initialSnapshot);
  const stateRef = useRef(state);
  // Der Ref ist sofort aktuell: Code nach einem await oder dispatch sieht nie
  // einen veralteten Stand.
  const dispatch = useCallback((action: Action) => {
    stateRef.current = reducer(stateRef.current, action);
    setState(stateRef.current);
  }, []);
  const getState = useCallback(() => stateRef.current, []);

  const [prefs, setPrefsState] = useState(loadPrefs);
  const prefsRef = useRef(prefs);
  const setPrefs = useCallback((patch: Partial<ReviewPrefs>) => {
    prefsRef.current = { ...prefsRef.current, ...patch };
    savePrefs(prefsRef.current);
    setPrefsState(prefsRef.current);
  }, []);

  const itemsSeq = useRef(0);
  const candidatesSeq = useRef(0);
  const peaksSeq = useRef(0);
  const visibleRef = useRef<VisibleList>({ items: [], page: () => false });
  const followingRef = useRef(false);
  const undoRef = useRef<Array<{ actionId: string; candidateIds: string[] }>>([]);
  const undoBusy = useRef(false);
  const deciding = useRef(new Map<string, Promise<unknown>>());

  const loadOverview = useCallback(
    async (assignmentId: string | null) => {
      peaksSeq.current += 1;
      const seq = peaksSeq.current;
      const item = stateRef.current.items.find((i) => i.assignment_id === assignmentId);
      if (!studio || !item) return;
      const frames = Math.floor(Number(item.frames));
      if (!Number.isFinite(frames) || frames <= 0) {
        dispatch({ type: 'peaks/error', message: t('common.badSourceLength') });
        return;
      }
      dispatch({ type: 'peaks/loading' });
      try {
        const peaks = await loadPeaks(studio, item.artifact_id, 0, frames, Math.min(frames, OVERVIEW_BINS));
        if (seq === peaksSeq.current) dispatch({ type: 'peaks/loaded', peaks });
      } catch (err) {
        if (seq === peaksSeq.current) dispatch({ type: 'peaks/error', message: errorText(err) });
      }
    },
    [studio, dispatch],
  );

  const refreshItems = useCallback(
    async (assignSelect?: string | null) => {
      if (!studio) return;
      itemsSeq.current += 1;
      const seq = itemsSeq.current;
      dispatch({ type: 'items/loading' });
      try {
        const items = await fetchAllPages<ImportedItem>(studio, 'tracks.list');
        if (seq !== itemsSeq.current) return;
        const wanted = items.find((i) => i.assignment_id === assignSelect) ?? items[0];
        const selected = wanted?.assignment_id ?? null;
        dispatch({ type: 'items/loaded', items, selected });
        await loadOverview(selected);
      } catch (err) {
        if (seq === itemsSeq.current) dispatch({ type: 'items/error', message: errorText(err) });
      }
    },
    [studio, dispatch, loadOverview],
  );

  const loadCandidates = useCallback(async () => {
    if (!studio) return;
    candidatesSeq.current += 1;
    const seq = candidatesSeq.current;
    dispatch({ type: 'candidates/loading' });
    try {
      const items = await fetchAllPages<Candidate>(studio, 'candidates.list');
      if (seq === candidatesSeq.current) dispatch({ type: 'candidates/loaded', items });
    } catch (err) {
      if (seq === candidatesSeq.current) dispatch({ type: 'candidates/error', message: errorText(err) });
    }
  }, [studio, dispatch]);

  const selectItem = useCallback(
    async (id: string) => {
      if (stateRef.current.selectedAssignmentId === id) return;
      dispatch({ type: 'items/select', id });
      await loadOverview(id);
    },
    [dispatch, loadOverview],
  );

  const setSelection = useCallback(
    (start: number, end: number) => {
      const { items, selectedAssignmentId } = stateRef.current;
      const item = items.find((i) => i.assignment_id === selectedAssignmentId);
      dispatch({ type: 'selection/set', ...clampSelection(start, end, item?.frames ?? 0) });
    },
    [dispatch],
  );

  const clearSelection = useCallback(() => dispatch({ type: 'selection/clear' }), [dispatch]);

  const focusCandidate = useCallback(
    (candidate: Candidate, play: FocusPlay = 'auto') => {
      const before = stateRef.current;
      const item = before.candidates.find((c) => c.candidate_id === candidate.candidate_id);
      const fresh = item && item.state_version >= candidate.state_version ? item : candidate;
      const moved = before.selectedAssignmentId !== fresh.assignment_id;
      dispatch({ type: 'candidates/focus', item: fresh, play });
      if (moved) void loadOverview(fresh.assignment_id);
    },
    [dispatch, loadOverview],
  );

  const selectCandidate = useCallback(
    (id: string | null) => {
      const found = stateRef.current.candidates.find((c) => c.candidate_id === id);
      if (found) focusCandidate(found, 'none');
      else dispatch({ type: 'candidates/select', id });
    },
    [dispatch, focusCandidate],
  );

  const moveSelection = useCallback(
    (direction: 1 | -1): boolean => {
      const { items, page } = visibleRef.current;
      const index = items.findIndex((c) => c.candidate_id === stateRef.current.selectedCandidateId);
      const next = index < 0 ? items[0] : items[index + direction];
      if (next) {
        focusCandidate(next);
        return true;
      }
      return index >= 0 && page(direction);
    },
    [focusCandidate],
  );

  const setVisibleList = useCallback((list: VisibleList) => {
    visibleRef.current = list;
  }, []);
  const setFollowing = useCallback((on: boolean) => {
    followingRef.current = on;
  }, []);

  const isAcked = useCallback(
    (candidate: Pick<Candidate, 'revision_id'>, code: string) =>
      state.acks[ackKey(candidate.revision_id, code)] === true,
    [state.acks],
  );
  const setAcks = useCallback(
    (candidate: Pick<Candidate, 'revision_id'>, codes: readonly string[], on: boolean) =>
      dispatch({ type: 'acks/set', revisionId: candidate.revision_id, codes, on }),
    [dispatch],
  );

  const recordUndo = useCallback(
    (actionId: string, candidateIds: string[]) => {
      undoRef.current = [...undoRef.current, { actionId, candidateIds }].slice(-100);
      dispatch({ type: 'undo/count', count: undoRef.current.length });
    },
    [dispatch],
  );
  const dropUndo = useCallback(
    (actionIds: string[]) => {
      undoRef.current = undoRef.current.filter((e) => !actionIds.includes(e.actionId));
      dispatch({ type: 'undo/count', count: undoRef.current.length });
    },
    [dispatch],
  );

  const hasUndo = useCallback(
    (actionId: string) => undoRef.current.some((e) => e.actionId === actionId),
    [],
  );

  const commitRender = useCallback<StudioStoreValue['commitRender']>(
    async (args) => {
      if (!studio) throw new Error('CONTROLLER_UNAVAILABLE');
      const params: Record<string, unknown> = {
        assignment_id: args.assignmentId,
        track_id: args.trackId,
        start_frame: args.start,
        end_frame_exclusive: args.end,
        recipe: args.recipe,
        mutation_token: newMutationToken(),
      };
      if (args.prefix) params['prefix'] = args.prefix;
      if (args.baseName) params['base_name'] = args.baseName;
      const res = { ...((await studio.call('editor.commit', params)) as Candidate), recipe: args.recipe };
      dispatch({ type: 'render/done', candidate: res });
      dispatch({ type: 'candidates/replace', item: res });
      return res;
    },
    [studio, dispatch],
  );

  const updateClip = useCallback<StudioStoreValue['updateClip']>(
    async (candidate, start, end, recipe) => {
      if (!studio) throw new Error('CONTROLLER_UNAVAILABLE');
      const committed = (await studio.call('editor.commit', {
        assignment_id: candidate.assignment_id,
        track_id: candidate.track_id,
        start_frame: start,
        end_frame_exclusive: end,
        mode: 'existing',
        origin: 'editor',
        candidate_id: candidate.candidate_id,
        base_revision_id: candidate.revision_id,
        expected_state_version: candidate.state_version,
        recipe,
        mutation_token: newMutationToken(),
      })) as Candidate;
      let adopted: Candidate;
      try {
        const res = (await studio.call('proposal.adopt', {
          proposal_id: committed.proposal_id,
          expected_state_version: committed.state_version,
          mutation_token: newMutationToken(),
        })) as Candidate;
        adopted = { ...res, recipe };
      } catch (err) {
        void loadCandidates();
        throw new Error(
          t('common.cutNotApplied', { reason: describeError(err) }),
        );
      }
      dispatch({ type: 'candidates/replace', item: adopted });
      return adopted;
    },
    [studio, dispatch, loadCandidates],
  );

  const decide = useCallback<StudioStoreValue['decide']>(
    async (given, decision) => {
      const id = given.candidate_id;
      if (!studio || deciding.current.has(id)) return false;
      const known = stateRef.current.candidates.find((c) => c.candidate_id === id);
      const candidate = known && known.state_version >= given.state_version ? known : given;
      const codes = Array.from(new Set(candidate.warnings));
      if (
        decision === 'accepted' &&
        codes.some((code) => !stateRef.current.acks[ackKey(candidate.revision_id, code)])
      ) {
        notify(t('common.confirmWarningsFirst'));
        return false;
      }
      const advance = () => {
        // Sofort weiter, ohne auf die Antwort zu warten. Während einer Sequenz
        // bestimmt die Wiedergabe die Auswahl.
        const listed = visibleRef.current.items.some((c) => c.candidate_id === id);
        if (
          prefsRef.current.advance &&
          !followingRef.current &&
          listed &&
          stateRef.current.selectedCandidateId === id
        ) {
          moveSelection(1);
        }
      };
      if (candidate.decision === decision) {
        advance();
        return true;
      }
      const run = async (): Promise<boolean> => {
        try {
          // review.bulk statt review.set: nur eine Sammelaktion hat eine
          // action_id, und ohne sie gäbe es kein Rückgängig.
          const res = (await studio.call('review.bulk', {
            kind: `review.single.${decision}`,
            items: [
              {
                candidate_id: id,
                revision_id: candidate.revision_id,
                expected_state_version: candidate.state_version,
                decision,
                ...(decision === 'accepted' && codes.length ? { ack: codes } : {}),
              },
            ],
            mutation_token: newMutationToken(),
          })) as {
            action_id?: string | null;
            results?: Array<{ status?: string; code?: string; state_version?: number }>;
          };
          const result = res?.results?.[0];
          if (result?.status !== 'applied') throw new Error(result?.code ?? 'BAD_RESULT');
          const latest = stateRef.current.candidates.find((c) => c.candidate_id === id) ?? candidate;
          dispatch({
            type: 'candidates/replace',
            item: { ...latest, decision, state_version: result.state_version ?? latest.state_version },
          });
          if (res.action_id) recordUndo(res.action_id, [id]);
          notify(t(`common.decided.${decision}`, { name: candidate.name }));
          return true;
        } catch (err) {
          notifyError(err, `${candidate.name}:`);
          void loadCandidates();
          return false;
        }
      };
      const pending = run();
      deciding.current.set(id, pending);
      advance();
      try {
        return await pending;
      } finally {
        deciding.current.delete(id);
      }
    },
    [studio, dispatch, notify, notifyError, moveSelection, recordUndo, loadCandidates],
  );

  const undoLast = useCallback(async () => {
    if (!studio || undoBusy.current) return;
    undoBusy.current = true;
    try {
      // Eine noch laufende Entscheidung ist die letzte und muss zuerst ankommen.
      await Promise.allSettled(deciding.current.values());
      const entry = undoRef.current.at(-1);
      if (!entry) {
        notify(t('common.nothingToUndo'));
        return;
      }
      dropUndo([entry.actionId]);
      let undone = 0;
      let failure: unknown = null;
      for (const candidateId of entry.candidateIds) {
        try {
          const fresh = (await studio.call('candidates.detail', { candidate_id: candidateId })) as Candidate;
          await studio.call('review.undo', {
            action_id: entry.actionId,
            candidate_id: candidateId,
            expected_state_version: fresh.state_version,
            mutation_token: newMutationToken(),
          });
          undone += 1;
        } catch (err) {
          failure = err;
        }
      }
      await loadCandidates();
      if (failure !== null) notifyError(failure, t('common.undoFailed'));
      if (!undone) return;
      const first = stateRef.current.candidates.find((c) => c.candidate_id === entry.candidateIds[0]);
      if (entry.candidateIds.length === 1 && first) {
        if (!followingRef.current) focusCandidate(first, 'none');
        notify(t('common.undone', { name: first.name }));
      } else {
        notify(t('common.undoneCount', { count: undone }));
      }
    } finally {
      undoBusy.current = false;
    }
  }, [studio, notify, notifyError, dropUndo, loadCandidates, focusCandidate]);

  const forgetProject = useCallback(() => {
    itemsSeq.current += 1;
    candidatesSeq.current += 1;
    peaksSeq.current += 1;
    undoRef.current = [];
  }, []);

  const refreshItemsAndCandidates = useCallback(
    async (assignSelect?: string | null) => {
      await refreshItems(assignSelect);
      await loadCandidates();
    },
    [refreshItems, loadCandidates],
  );

  const openProject = useCallback(
    async (result: { project_id?: string; name?: string; root?: string }) => {
      forgetProject();
      dispatch({
        type: 'project/open',
        id: String(result.project_id ?? ''),
        name: String(result.name ?? ''),
        root: String(result.root ?? ''),
      });
      await refreshItemsAndCandidates(null);
    },
    [forgetProject, dispatch, refreshItemsAndCandidates],
  );

  const closeProject = useCallback(async () => {
    // Fehler nicht verschlucken: Bei ungewissem Ergebnis bleibt das Projekt
    // geoeffnet; der Aufrufer meldet den Fehler und kehrt nicht zum Start
    // zurueck. Ein falsches "geschlossen" wuerde einen weiterhin offenen
    // Controller-Zustand verschleiern.
    if (studio) await studio.call('project.close', {});
    forgetProject();
    dispatch({ type: 'project/clear' });
  }, [studio, forgetProject, dispatch]);

  const value = useMemo<StudioStoreValue>(
    () => ({
      state,
      getState,
      prefs,
      setPrefs,
      openProject,
      closeProject,
      refreshItems,
      selectItem,
      loadCandidates,
      setSelection,
      clearSelection,
      commitRender,
      updateClip,
      decide,
      undoLast,
      recordUndo,
      dropUndo,
      hasUndo,
      isAcked,
      setAcks,
      focusCandidate,
      selectCandidate,
      moveSelection,
      setVisibleList,
      setFollowing,
      refreshItemsAndCandidates,
    }),
    [
      state,
      getState,
      prefs,
      setPrefs,
      openProject,
      closeProject,
      refreshItems,
      selectItem,
      loadCandidates,
      setSelection,
      clearSelection,
      commitRender,
      updateClip,
      decide,
      undoLast,
      recordUndo,
      dropUndo,
      hasUndo,
      isAcked,
      setAcks,
      focusCandidate,
      selectCandidate,
      moveSelection,
      setVisibleList,
      setFollowing,
      refreshItemsAndCandidates,
    ],
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useStudioStore(): StudioStoreValue {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error('useStudioStore must be used within StudioStoreProvider');
  return ctx;
}
