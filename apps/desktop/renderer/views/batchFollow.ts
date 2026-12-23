// Verfolgt den laufenden Stapel unabhängig davon, ob der Stapeldialog offen ist.
// BatchPanel ist im Kopfbereich dauerhaft montiert und bindet die Rückrufe;
// der Import startet Stapel über dieselbe Stelle.
import { useSyncExternalStore } from 'react';
import { t } from '../i18n/index.ts';
import { newMutationToken } from '../state/StudioStore';
import type { Studio } from '../state/studio-api';
import { rawCode, rawError, readLocal, writeLocal } from './panelBridge';

export type Profile = 'general' | 'event' | 'impulse' | 'texture';

const PROFILES: ReadonlyArray<Profile> = ['general', 'event', 'impulse', 'texture'];

/** Als Funktion, damit die Texte der gerade gewählten Sprache folgen. */
export function profileOptions(): ReadonlyArray<{ value: Profile; label: string; hint: string }> {
  return PROFILES.map((value) => ({
    value,
    label: t(`batch.profile.${value}.label`),
    hint: t(`batch.profile.${value}.hint`),
  }));
}

const PROFILE_KEY = 'foley.profile';
export function loadProfile(): Profile {
  const raw = readLocal(PROFILE_KEY);
  return PROFILES.find((value) => value === raw) ?? 'general';
}
export function saveProfile(profile: Profile): void {
  writeLocal(PROFILE_KEY, profile);
}

export type BatchState =
  | 'draft'
  | 'queued'
  | 'running'
  | 'paused'
  | 'pausing'
  | 'cancelling'
  | 'completed'
  | 'completed_with_issues'
  | 'cancelled'
  | 'interrupted';

export interface BatchStatusItem {
  assignment_id: string;
  state: 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled' | 'interrupted';
  error_code: string | null;
  candidate_ids: string[];
  candidate_count: number;
}

export interface BatchStatusResult {
  batch_id: string;
  state: BatchState;
  total: number;
  succeeded: number;
  failed: number;
  items: BatchStatusItem[];
}

const TERMINAL: ReadonlySet<BatchState> = new Set([
  'completed',
  'completed_with_issues',
  'cancelled',
  'interrupted',
]);
export function isTerminal(state: BatchState): boolean {
  return TERMINAL.has(state);
}

export function variantCount(status: BatchStatusResult): number {
  return status.items.reduce((sum, it) => sum + it.candidate_count, 0);
}

/** „Nichts gefunden“ ist ein Ergebnis, kein Fehler. */
export function foundNothing(item: BatchStatusItem): boolean {
  return item.state === 'failed' && (item.error_code === 'NO_EVENTS' || item.error_code === 'NO_VALID_EVENTS');
}

export function failureCount(status: BatchStatusResult): number {
  return Math.max(0, status.failed - status.items.filter(foundNothing).length);
}

/** Zustand für die Anzeige: ohne echte Fehler ist der Stapel sauber fertig. */
export function shownState(status: BatchStatusResult): BatchState {
  return status.state === 'completed_with_issues' && failureCount(status) === 0 ? 'completed' : status.state;
}

export interface FollowSnapshot {
  /** Stapel, dessen Fortschritt verfolgt wird oder zuletzt verfolgt wurde. */
  status: BatchStatusResult | null;
  /** Rohcode, wenn der Stand vorübergehend nicht abrufbar ist. */
  error: string | null;
}

export interface FollowHooks {
  /** Neue Varianten sind da. */
  onVariants(): Promise<void>;
  onFinished(status: BatchStatusResult): void;
  onLost(err: unknown): void;
}

const POLL_MS = 1200;
const RETRY_MS = 4000;
const MAX_FAILURES = 5;
/** Der Stand kommt danach nicht wieder; weiteres Fragen ist zwecklos. */
const GONE = new Set([
  'BATCH_NOT_FOUND',
  'NO_PROJECT',
  'CONTROLLER_UNAVAILABLE',
  'CONTROLLER_CLOSED',
  'IPC_FAILED',
]);

class BatchFollower {
  private snapshot: FollowSnapshot = { status: null, error: null };
  private listeners = new Set<() => void>();
  private hooks: FollowHooks | null = null;
  private studio: Studio | null = null;
  private generation = 0;
  private timer = 0;
  private failures = 0;
  private seenVariants = 0;
  private refreshing = false;
  private nextRefresh = 0;

  getSnapshot = (): FollowSnapshot => this.snapshot;
  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };
  private set(next: FollowSnapshot): void {
    this.snapshot = next;
    for (const listener of this.listeners) listener();
  }

  /** Bindet ans offene Projekt und nimmt einen noch laufenden Stapel wieder auf. */
  attach(studio: Studio, hooks: FollowHooks): () => void {
    this.studio = studio;
    this.hooks = hooks;
    const generation = ++this.generation;
    void this.resume(studio, generation);
    return () => {
      this.stop();
      this.hooks = null;
      this.studio = null;
      this.set({ status: null, error: null });
    };
  }

  private async resume(studio: Studio, generation: number): Promise<void> {
    try {
      const res = (await studio.call('batch.list', { limit: 50, offset: 0 })) as {
        batches?: Array<{ batch_id: string; state: BatchState }>;
      };
      const open = res?.batches?.find((b) => b.state !== 'draft' && !isTerminal(b.state));
      if (open && generation === this.generation) this.follow(open.batch_id);
    } catch {
      /* Der Dialog lädt die Liste selbst und zeigt den Fehler. */
    }
  }

  private stop(): void {
    this.generation += 1;
    window.clearTimeout(this.timer);
  }

  follow(batchId: string): void {
    this.stop();
    this.failures = 0;
    this.seenVariants = 0;
    if (this.snapshot.status?.batch_id !== batchId) this.set({ status: null, error: null });
    void this.poll(batchId, this.generation);
  }

  private async poll(batchId: string, generation: number): Promise<void> {
    const { studio } = this;
    if (!studio) return;
    let delay = POLL_MS;
    try {
      const status = (await studio.call('batch.status', { batch_id: batchId })) as BatchStatusResult;
      if (generation !== this.generation) return;
      this.failures = 0;
      this.set({ status, error: null });
      if (isTerminal(status.state)) {
        // Auch ohne neue Zählung einmal laden: danach stimmt die Liste sicher.
        await this.hooks?.onVariants().catch(() => undefined);
        if (generation === this.generation) this.hooks?.onFinished(status);
        return;
      }
      this.refreshVariants(variantCount(status));
    } catch (err) {
      if (generation !== this.generation) return;
      const code = rawCode(err);
      this.failures += 1;
      this.set({ ...this.snapshot, error: rawError(err) });
      if (GONE.has(code) || this.failures >= MAX_FAILURES) {
        this.hooks?.onLost(err);
        return;
      }
      delay = RETRY_MS;
    }
    this.timer = window.setTimeout(() => void this.poll(batchId, generation), delay);
  }

  /** Lädt neue Varianten nach, bei großen Listen entsprechend seltener. */
  private refreshVariants(count: number): void {
    if (count <= this.seenVariants || this.refreshing || Date.now() < this.nextRefresh) return;
    this.seenVariants = count;
    this.refreshing = true;
    const started = Date.now();
    void (this.hooks?.onVariants() ?? Promise.resolve())
      .catch(() => undefined)
      .finally(() => {
        this.refreshing = false;
        this.nextRefresh = Date.now() + Math.min(30000, (Date.now() - started) * 5);
      });
  }

  /** Legt einen Stapel an, startet ihn und verfolgt ihn. */
  async start(studio: Studio, assignmentIds: string[], profile: Profile): Promise<string> {
    const created = (await studio.call('batch.create', {
      assignment_ids: assignmentIds,
      profile,
      mutation_token: newMutationToken(),
    })) as { batch_id: string };
    await this.launch(studio, created.batch_id);
    return created.batch_id;
  }

  async launch(studio: Studio, batchId: string): Promise<void> {
    await studio.call('batch.start', { batch_id: batchId, mutation_token: newMutationToken() });
    if (this.studio) this.follow(batchId);
  }
}

export const batchFollower = new BatchFollower();

export function useBatchFollow(): FollowSnapshot {
  return useSyncExternalStore(batchFollower.subscribe, batchFollower.getSnapshot);
}
