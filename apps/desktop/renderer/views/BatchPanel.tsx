import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { readStudio, type ImportedItem } from '../state/studio-api';
import { Icon } from '../components/Icon';
import './batch.css';

type Profile = 'general' | 'event' | 'impulse' | 'texture';

type BatchState =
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

interface BatchSummary {
  batch_id: string;
  state: BatchState;
  total: number;
  succeeded: number;
  failed: number;
}

interface BatchStatusItem {
  assignment_id: string;
  state: 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled' | 'interrupted';
  error_code: string | null;
  candidate_ids: string[];
}

interface BatchStatusResult {
  batch_id: string;
  state: BatchState;
  total: number;
  succeeded: number;
  failed: number;
  items: BatchStatusItem[];
}

interface BatchListResult {
  batches: BatchSummary[];
}

interface BatchIdState {
  batch_id: string;
  state: BatchState;
}

interface TracksListResult {
  items?: ImportedItem[];
}

export interface BatchPanelProps {
  onChange?: () => void | Promise<void>;
}

const PROFILE_OPTIONS: ReadonlyArray<{ value: Profile; label: string }> = [
  { value: 'general', label: 'Allgemein' },
  { value: 'event', label: 'Ereignis' },
  { value: 'impulse', label: 'Impuls' },
  { value: 'texture', label: 'Textur' },
];

const PAGE_SIZE = 8;
const MAX_CREATE = 32;

const TERMINAL_STATES: ReadonlySet<BatchState> = new Set([
  'completed',
  'completed_with_issues',
  'cancelled',
  'interrupted',
]);

function isTerminal(state: BatchState): boolean {
  return TERMINAL_STATES.has(state);
}

function stateLabel(state: BatchState): string {
  switch (state) {
    case 'draft':
      return 'Entwurf';
    case 'queued':
      return 'In Warteschlange';
    case 'running':
      return 'Läuft';
    case 'paused':
      return 'Pausiert';
    case 'pausing':
      return 'Wird pausiert';
    case 'cancelling':
      return 'Wird abgebrochen';
    case 'completed':
      return 'Abgeschlossen';
    case 'completed_with_issues':
      return 'Abgeschlossen mit Problemen';
    case 'cancelled':
      return 'Abgebrochen';
    case 'interrupted':
      return 'Unterbrochen';
    default:
      return 'Unbekannt';
  }
}

function stateTone(state: BatchState): 'ok' | 'warn' | 'bad' | 'muted' {
  switch (state) {
    case 'completed':
      return 'ok';
    case 'completed_with_issues':
    case 'paused':
    case 'pausing':
    case 'cancelling':
    case 'interrupted':
      return 'warn';
    case 'cancelled':
      return 'bad';
    case 'queued':
    case 'running':
      return 'muted';
    case 'draft':
    default:
      return 'muted';
  }
}

function itemStateLabel(state: BatchStatusItem['state']): string {
  switch (state) {
    case 'queued':
      return 'Wartet';
    case 'running':
      return 'Läuft';
    case 'succeeded':
      return 'Erfolgreich';
    case 'failed':
      return 'Fehlgeschlagen';
    case 'cancelled':
      return 'Abgebrochen';
    case 'interrupted':
      return 'Unterbrochen';
    default:
      return '—';
  }
}

function errorText(err: unknown): string {
  if (err instanceof Error) return err.message;
  if (typeof err === 'string') return err;
  return 'Unbekannter Fehler';
}

async function newMutationToken(): Promise<string> {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

export function BatchPanel({ onChange }: BatchPanelProps): JSX.Element {
  const studio = useMemo(() => readStudio(), []);
  const [open, setOpen] = useState(false);

  const [tracks, setTracks] = useState<ImportedItem[]>([]);
  const [tracksLoading, setTracksLoading] = useState(false);
  const [tracksError, setTracksError] = useState<string | null>(null);
  const [page, setPage] = useState(0);
  const [selected, setSelected] = useState<string[]>([]);
  const [profile, setProfile] = useState<Profile>('general');

  const [performing, setPerforming] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [activeBatchId, setActiveBatchId] = useState<string | null>(null);
  const [status, setStatus] = useState<BatchStatusResult | null>(null);
  const [batches, setBatches] = useState<BatchSummary[]>([]);
  const [batchesError, setBatchesError] = useState<string | null>(null);

  const statusTimer = useRef<number | null>(null);
  const mountedRef = useRef(true);
  const tracksById = useMemo(() => {
    const map = new Map<string, ImportedItem>();
    for (const t of tracks) map.set(t.assignment_id, t);
    return map;
  }, [tracks]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      if (statusTimer.current != null) {
        window.clearTimeout(statusTimer.current);
        statusTimer.current = null;
      }
    };
  }, []);

  const notifyChange = useCallback(async () => {
    if (!onChange) return;
    try {
      await onChange();
    } catch {
      /* der Aufrufer meldet eigene Fehler */
    }
  }, [onChange]);

  const loadTracks = useCallback(async () => {
    if (!studio) {
      setTracksError('Desktop-Brücke nicht verfügbar.');
      return;
    }
    setTracksLoading(true);
    setTracksError(null);
    try {
      const res = (await studio.call('tracks.list', {})) as TracksListResult;
      const items = Array.isArray(res?.items) ? res.items : [];
      if (!mountedRef.current) return;
      setTracks(items);
      const allowed = new Set(items.map((i) => i.assignment_id));
      setSelected((prev) => prev.filter((id) => allowed.has(id)));
      const maxPage = Math.max(0, Math.ceil(items.length / PAGE_SIZE) - 1);
      setPage((prev) => Math.min(prev, maxPage));
    } catch (err) {
      if (!mountedRef.current) return;
      setTracksError(errorText(err));
    } finally {
      if (mountedRef.current) setTracksLoading(false);
    }
  }, [studio]);

  const loadBatchList = useCallback(async () => {
    if (!studio) return;
    try {
      const res = (await studio.call('batch.list', {})) as BatchListResult;
      const list = Array.isArray(res?.batches) ? res.batches : [];
      if (!mountedRef.current) return;
      setBatches(list);
      setBatchesError(null);
    } catch (err) {
      if (!mountedRef.current) return;
      setBatchesError(errorText(err));
    }
  }, [studio]);

  const cancelPoll = useCallback(() => {
    if (statusTimer.current != null) {
      window.clearTimeout(statusTimer.current);
      statusTimer.current = null;
    }
  }, []);

  const pollStatus = useCallback(
    async (batchId: string) => {
      if (!studio) return;
      try {
        const res = (await studio.call('batch.status', { batch_id: batchId })) as BatchStatusResult;
        if (!mountedRef.current) return;
        setStatus(res);
        if (isTerminal(res.state)) {
          cancelPoll();
          setBatches((prev) => {
            const exists = prev.some((b) => b.batch_id === res.batch_id);
            const next: BatchSummary = {
              batch_id: res.batch_id,
              state: res.state,
              total: res.total,
              succeeded: res.succeeded,
              failed: res.failed,
            };
            return exists ? prev.map((b) => (b.batch_id === res.batch_id ? next : b)) : [next, ...prev];
          });
          await loadBatchList();
          await notifyChange();
          return;
        }
        if (statusTimer.current != null) window.clearTimeout(statusTimer.current);
        statusTimer.current = window.setTimeout(() => {
          void pollStatus(batchId);
        }, 1200);
      } catch (err) {
        if (!mountedRef.current) return;
        setActionError(errorText(err));
        cancelPoll();
      }
    },
    [studio, cancelPoll, loadBatchList, notifyChange],
  );

  const startPolling = useCallback(
    (batchId: string) => {
      cancelPoll();
      void pollStatus(batchId);
    },
    [cancelPoll, pollStatus],
  );

  const selectBatch = useCallback(
    async (batchId: string) => {
      if (!studio) return;
      setActiveBatchId(batchId);
      setActionError(null);
      try {
        const res = (await studio.call('batch.status', { batch_id: batchId })) as BatchStatusResult;
        if (!mountedRef.current) return;
        setStatus(res);
        if (isTerminal(res.state)) {
          cancelPoll();
        } else {
          startPolling(batchId);
        }
      } catch (err) {
        if (!mountedRef.current) return;
        setStatus(null);
        setActionError(errorText(err));
      }
    },
    [studio, cancelPoll, startPolling],
  );

  useEffect(() => {
    if (!open) return undefined;
    void loadTracks();
    void loadBatchList();
    return undefined;
  }, [open, loadTracks, loadBatchList]);

  useEffect(() => {
    return () => {
      cancelPoll();
    };
  }, [cancelPoll]);

  const toggleSelect = useCallback((id: string) => {
    setSelected((prev) => {
      if (prev.includes(id)) return prev.filter((x) => x !== id);
      if (prev.length >= MAX_CREATE) return prev;
      return [...prev, id];
    });
  }, []);

  const toggleAllPage = useCallback(
    (ids: string[], check: boolean) => {
      setSelected((prev) => {
        if (check) {
          const next = [...prev];
          for (const id of ids) {
            if (!next.includes(id) && next.length < MAX_CREATE) next.push(id);
          }
          return next;
        }
        return prev.filter((id) => !ids.includes(id));
      });
    },
    [],
  );

  const runCreate = useCallback(async () => {
    if (!studio || selected.length === 0 || performing) return;
    setPerforming(true);
    setActionError(null);
    try {
      const token = await newMutationToken();
      const created = (await studio.call('batch.create', {
        assignment_ids: selected.slice(0, MAX_CREATE),
        profile,
        mutation_token: token,
      })) as BatchIdState;
      const startToken = await newMutationToken();
      const started = (await studio.call('batch.start', {
        batch_id: created.batch_id,
        mutation_token: startToken,
      })) as BatchIdState;
      if (!mountedRef.current) return;
      setActiveBatchId(started.batch_id);
      setSelected([]);
      await loadBatchList();
      await notifyChange();
      await selectBatch(started.batch_id);
    } catch (err) {
      if (!mountedRef.current) return;
      setActionError(errorText(err));
    } finally {
      if (mountedRef.current) setPerforming(false);
    }
  }, [studio, selected, performing, profile, loadBatchList, notifyChange, selectBatch]);

  const runControl = useCallback(
    async (kind: 'pause' | 'resume' | 'cancel' | 'retry') => {
      if (!studio || !activeBatchId || performing) return;
      setPerforming(true);
      setActionError(null);
      try {
        const token = await newMutationToken();
        const method =
          kind === 'pause'
            ? 'batch.pause'
            : kind === 'resume'
              ? 'batch.resume'
              : kind === 'cancel'
                ? 'batch.cancel'
                : 'batch.retry';
        const res = (await studio.call(method, {
          batch_id: activeBatchId,
          mutation_token: token,
        })) as BatchIdState;
        if (!mountedRef.current) return;
        setStatus((prev) => (prev ? { ...prev, state: res.state } : prev));
        await loadBatchList();
        await notifyChange();
        if (kind === 'retry' || !isTerminal(res.state)) {
          startPolling(activeBatchId);
        }
      } catch (err) {
        if (!mountedRef.current) return;
        setActionError(errorText(err));
      } finally {
        if (mountedRef.current) setPerforming(false);
      }
    },
    [studio, activeBatchId, performing, loadBatchList, notifyChange, startPolling],
  );

  const close = useCallback(() => {
    cancelPoll();
    setOpen(false);
  }, [cancelPoll]);

  const pageCount = Math.max(1, Math.ceil(tracks.length / PAGE_SIZE));
  const pageSafe = Math.min(page, pageCount - 1);
  const pageItems = tracks.slice(pageSafe * PAGE_SIZE, pageSafe * PAGE_SIZE + PAGE_SIZE);
  const pageIds = pageItems.map((t) => t.assignment_id);
  const pageAllSelected = pageIds.length > 0 && pageIds.every((id) => selected.includes(id));
  const selectedOverLimit = selected.length >= MAX_CREATE;

  const failedItems = useMemo(
    () => (status ? status.items.filter((it) => it.state === 'failed') : []),
    [status],
  );

  const canPause = status != null && (status.state === 'running' || status.state === 'queued');
  const canResume = status != null && status.state === 'paused';
  const canCancel =
    status != null &&
    (status.state === 'running' ||
      status.state === 'queued' ||
      status.state === 'paused' ||
      status.state === 'pausing');
  const canRetry =
    status != null &&
    (status.state === 'interrupted' ||
      status.state === 'completed_with_issues' ||
      status.state === 'cancelled' ||
      status.state === 'paused');

  const renderSourceLabel = (it: BatchStatusItem): string => {
    const found = tracksById.get(it.assignment_id);
    if (found) return found.basename;
    return it.assignment_id.slice(0, 8);
  };

  return (
    <div className="bt-root">
      <button
        type="button"
        className="btn btn--ghost"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="dialog"
        aria-expanded={open}
        data-testid="batch-trigger"
      >
        <Icon name="render" size={14} />
        Stapel
      </button>

      {open ? (
        <div
          className="bt-backdrop"
          role="presentation"
          onClick={(e) => {
            if (e.target === e.currentTarget) close();
          }}
        >
          <div
            className="bt-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="bt-title"
            tabIndex={-1}
          >
            <header className="bt-head">
              <h2 id="bt-title">
                <Icon name="render" size={16} /> Stapelverarbeitung
              </h2>
              <button type="button" className="btn btn--icon" onClick={close} aria-label="Stapel schließen">
                <Icon name="close" size={14} />
              </button>
            </header>

            <div className="bt-body">
              {!studio ? (
                <div className="inline-error" role="alert">
                  <Icon name="alert" size={14} />
                  <span>Desktop-Brücke nicht verfügbar.</span>
                </div>
              ) : null}

              <section className="bt-section" aria-labelledby="bt-create-title">
                <h3 id="bt-create-title" className="bt-section-title">
                  Neuen Stapel anlegen
                </h3>

                <div className="bt-profile">
                  <span className="field__label">Profil</span>
                  <div className="bt-seg" role="radiogroup" aria-label="Stapelprofil">
                    {PROFILE_OPTIONS.map((opt) => (
                      <button
                        key={opt.value}
                        type="button"
                        role="radio"
                        aria-checked={profile === opt.value}
                        className={`bt-seg__btn ${profile === opt.value ? 'is-active' : ''}`}
                        onClick={() => setProfile(opt.value)}
                        disabled={performing}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="bt-tracks">
                  <div className="bt-tracks__head">
                    <span>
                      Quellen {tracks.length > 0 ? `(${tracks.length})` : ''} ·{' '}
                      <strong>{selected.length}</strong> ausgewählt
                      {selectedOverLimit ? ` · max. ${MAX_CREATE}` : ''}
                    </span>
                    <div className="bt-tracks__nav">
                      <button
                        type="button"
                        className="btn btn--sm btn--ghost"
                        onClick={() => void loadTracks()}
                        disabled={tracksLoading}
                      >
                        <Icon name="refresh" size={12} />
                        Neu laden
                      </button>
                      <button
                        type="button"
                        className="btn btn--sm btn--ghost"
                        onClick={() => setSelected([])}
                        disabled={selected.length === 0 || performing}
                      >
                        Auswahl leeren
                      </button>
                    </div>
                  </div>

                  {tracksLoading ? (
                    <div className="bt-busy" role="status" aria-live="polite">
                      <span className="busybar__dot" />
                      <span>Quellen laden …</span>
                    </div>
                  ) : tracksError ? (
                    <div className="inline-error" role="alert">
                      <Icon name="alert" size={14} />
                      <span>{tracksError}</span>
                    </div>
                  ) : tracks.length === 0 ? (
                    <div className="bt-empty">Noch keine Quellen importiert.</div>
                  ) : (
                    <>
                      <div className="bt-list" role="group" aria-label="Quellen für Stapel">
                        <div className="bt-row bt-row--head">
                          <span className="bt-row__check">
                            <input
                              type="checkbox"
                              checked={pageAllSelected}
                              onChange={(e) => toggleAllPage(pageIds, e.target.checked)}
                              aria-label="Alle Quellen dieser Seite auswählen"
                              disabled={performing}
                            />
                          </span>
                          <span className="bt-row__name">Quelle</span>
                          <span className="bt-row__meta">Details</span>
                        </div>
                        {pageItems.map((item) => {
                          const checked = selected.includes(item.assignment_id);
                          const secs = item.rate > 0 ? (item.frames / item.rate).toFixed(2) : '—';
                          return (
                            <label
                              key={item.assignment_id}
                              className={`bt-row ${checked ? 'is-checked' : ''}`}
                            >
                              <span className="bt-row__check">
                                <input
                                  type="checkbox"
                                  checked={checked}
                                  onChange={() => toggleSelect(item.assignment_id)}
                                  disabled={performing || (!checked && selectedOverLimit)}
                                  aria-label={`Quelle ${item.basename} auswählen`}
                                />
                              </span>
                              <span className="bt-row__name" title={item.basename}>
                                {item.basename}
                              </span>
                              <span className="bt-row__meta">
                                {item.channels}ch · {secs}s
                              </span>
                            </label>
                          );
                        })}
                      </div>
                      <div className="bt-pager">
                        <button
                          type="button"
                          className="btn btn--sm btn--ghost"
                          onClick={() => setPage(Math.max(0, pageSafe - 1))}
                          disabled={pageSafe <= 0}
                          aria-label="Vorherige Seite"
                        >
                          Zurück
                        </button>
                        <span className="bt-pager__label">
                          Seite {pageSafe + 1} von {pageCount}
                        </span>
                        <button
                          type="button"
                          className="btn btn--sm btn--ghost"
                          onClick={() => setPage(Math.min(pageCount - 1, pageSafe + 1))}
                          disabled={pageSafe >= pageCount - 1}
                          aria-label="Nächste Seite"
                        >
                          Weiter
                        </button>
                      </div>
                    </>
                  )}
                </div>

                <div className="bt-actions">
                  <button
                    type="button"
                    className="btn btn--accent"
                    onClick={() => void runCreate()}
                    disabled={selected.length === 0 || performing || !studio}
                    data-testid="batch-start"
                  >
                    <Icon name="play" size={14} />
                    {performing ? 'Starte …' : `Stapel starten (${selected.length})`}
                  </button>
                  <span className="bt-hint">
                    Läuft ohne Unterbrechung; Ergebnis erscheint im Dashboard.
                  </span>
                </div>
              </section>

              <section className="bt-section" aria-labelledby="bt-active-title">
                <h3 id="bt-active-title" className="bt-section-title">
                  Aktiver Stapel
                </h3>
                {status ? (
                  <div className="bt-status">
                    <div className="bt-status__head">
                      <span className={`bt-state bt-state--${stateTone(status.state)}`}>
                        {stateLabel(status.state)}
                      </span>
                      <span className="bt-status__id" title={status.batch_id}>
                        #{status.batch_id.slice(0, 8)}
                      </span>
                    </div>
                    <div className="bt-progress" role="progressbar" aria-valuemin={0} aria-valuemax={status.total} aria-valuenow={status.succeeded + status.failed} aria-label="Fortschritt Stapel">
                      <span
                        className="bt-progress__ok"
                        style={{ width: `${status.total > 0 ? (status.succeeded / status.total) * 100 : 0}%` }}
                      />
                      <span
                        className="bt-progress__bad"
                        style={{ width: `${status.total > 0 ? (status.failed / status.total) * 100 : 0}%` }}
                      />
                    </div>
                    <div className="bt-metrics">
                      <span>
                        Gesamt <strong>{status.total}</strong>
                      </span>
                      <span className="bt-metric--ok">
                        Erfolgreich <strong>{status.succeeded}</strong>
                      </span>
                      <span className="bt-metric--bad">
                        Fehlgeschlagen <strong>{status.failed}</strong>
                      </span>
                    </div>

                    <div className="bt-controls" role="toolbar" aria-label="Stapelsteuerung">
                      <button
                        type="button"
                        className="btn btn--sm"
                        onClick={() => void runControl('pause')}
                        disabled={!canPause || performing}
                      >
                        <Icon name="pause" size={12} />
                        Pausieren
                      </button>
                      <button
                        type="button"
                        className="btn btn--sm"
                        onClick={() => void runControl('resume')}
                        disabled={!canResume || performing}
                      >
                        <Icon name="play" size={12} />
                        Fortsetzen
                      </button>
                      <button
                        type="button"
                        className="btn btn--sm"
                        onClick={() => void runControl('cancel')}
                        disabled={!canCancel || performing}
                      >
                        <Icon name="x" size={12} />
                        Abbrechen
                      </button>
                      <button
                        type="button"
                        className="btn btn--sm"
                        onClick={() => void runControl('retry')}
                        disabled={!canRetry || performing}
                      >
                        <Icon name="refresh" size={12} />
                        Wiederholen
                      </button>
                    </div>

                    {status.items.length > 0 ? (
                      <ul className="bt-items" role="list">
                        {status.items.map((it) => (
                          <li
                            key={it.assignment_id}
                            className={`bt-item bt-item--${it.state}`}
                          >
                            <span className={`bt-dot bt-dot--${it.state}`} aria-hidden="true" />
                            <span className="bt-item__name" title={it.assignment_id}>
                              {renderSourceLabel(it)}
                            </span>
                            <span className="bt-item__state">{itemStateLabel(it.state)}</span>
                            <span className="bt-item__cand">{it.candidate_ids.length} Kandidaten</span>
                            {it.error_code ? (
                              <span className="bt-item__err" title={it.error_code}>
                                {it.error_code}
                              </span>
                            ) : null}
                          </li>
                        ))}
                      </ul>
                    ) : null}

                    {failedItems.length > 0 ? (
                      <div className="bt-errors" role="alert">
                        <strong>{failedItems.length} Fehler im Stapel</strong>
                        <ul>
                          {failedItems.map((it) => (
                            <li key={it.assignment_id}>
                              {renderSourceLabel(it)}: {it.error_code ?? 'Unbekannter Fehler'}
                            </li>
                          ))}
                        </ul>
                      </div>
                    ) : null}

                    {isTerminal(status.state) ? (
                      <div className="bt-complete" role="status">
                        <Icon name={status.failed === 0 ? 'check' : 'alert'} size={14} />
                        <span>
                          {status.failed === 0
                            ? 'Stapel abgeschlossen.'
                            : `Stapel beendet mit ${status.failed} Fehler(n).`}
                        </span>
                      </div>
                    ) : null}
                  </div>
                ) : (
                  <div className="bt-empty">Kein Stapel aktiv. Wähle unten einen Eintrag aus der Liste.</div>
                )}
              </section>

              <section className="bt-section" aria-labelledby="bt-history-title">
                <div className="bt-history-head">
                  <h3 id="bt-history-title" className="bt-section-title">
                    Stapelverlauf
                  </h3>
                  <button
                    type="button"
                    className="btn btn--sm btn--ghost"
                    onClick={() => void loadBatchList()}
                  >
                    <Icon name="refresh" size={12} />
                    Aktualisieren
                  </button>
                </div>
                {batchesError ? (
                  <div className="inline-error" role="alert">
                    <Icon name="alert" size={14} />
                    <span>{batchesError}</span>
                  </div>
                ) : batches.length === 0 ? (
                  <div className="bt-empty">Noch keine Stapel.</div>
                ) : (
                  <ul className="bt-history" role="list">
                    {batches.map((b) => (
                      <li key={b.batch_id}>
                        <button
                          type="button"
                          className={`bt-history__row ${b.batch_id === activeBatchId ? 'is-active' : ''}`}
                          onClick={() => void selectBatch(b.batch_id)}
                          aria-pressed={b.batch_id === activeBatchId}
                        >
                          <span className={`bt-state bt-state--${stateTone(b.state)}`}>
                            {stateLabel(b.state)}
                          </span>
                          <span className="bt-history__id">#{b.batch_id.slice(0, 8)}</span>
                          <span className="bt-history__metric">
                            {b.succeeded}/{b.total}
                            {b.failed > 0 ? ` · ${b.failed} Fehler` : ''}
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              {actionError ? (
                <div className="inline-error" role="alert">
                  <Icon name="alert" size={14} />
                  <span>{actionError}</span>
                </div>
              ) : null}
            </div>

            <footer className="bt-foot">
              <button type="button" className="btn btn--ghost" onClick={close}>
                Schließen
              </button>
            </footer>
          </div>
        </div>
      ) : null}
    </div>
  );
}

export default BatchPanel;
