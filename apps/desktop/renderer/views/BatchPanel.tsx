import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useEscapeClose } from '../state/useEscapeClose';
import { useStudio } from '../state/StudioProvider';
import { newMutationToken } from '../state/StudioStore';
import type { ImportedItem } from '../state/studio-api';
import { formatTime } from '../state/timing';
import { Icon } from '../components/Icon';
import {
  batchFollower,
  failureCount,
  foundNothing,
  isTerminal,
  loadProfile,
  profileOptions,
  saveProfile,
  shownState,
  useBatchFollow,
  variantCount,
  type BatchState,
  type BatchStatusItem,
  type BatchStatusResult,
  type Profile,
} from './batchFollow';
import { InlineError } from '../components/InlineError';
import { describeError } from '../state/errors';
import { codeProps, rawCode, rawError } from './panelBridge';
import { hasKey, t } from '../i18n/index.ts';
import './batch.css';

interface BatchSummary {
  batch_id: string;
  state: BatchState;
  total: number;
  succeeded: number;
  failed: number;
}

interface BatchListResult {
  batches: BatchSummary[];
  total: number;
}

export interface BatchPanelProps {
  onChange?: () => void | Promise<void>;
}

const PAGE_SIZE = 8;
const MAX_CREATE = 500;
const TRACKS_PAGE_LIMIT = 200;
const BATCH_PAGE_LIMIT = 50;

function finishedText(status: BatchStatusResult): string {
  const key =
    status.state === 'cancelled'
      ? 'batch.finishedCancelled'
      : status.state === 'interrupted'
        ? 'batch.finishedInterrupted'
        : 'batch.finishedCompleted';
  const empty = status.items.filter(foundNothing).length;
  const failed = failureCount(status);
  return [
    t(key, {
      clips: t('batch.clips', { count: variantCount(status) }),
      sources: t('batch.sources', { count: status.succeeded }),
    }),
    empty ? t('batch.withoutSounds', { count: empty }) : null,
    failed ? t('batch.failedCount', { count: failed }) : null,
    status.items.some((it) => it.error_code === 'EVENTS_TRUNCATED') ? t('batch.truncated') : null,
  ]
    .filter(Boolean)
    .join(', ');
}

function stateLabel(state: BatchState): string {
  const key = `batch.state.${state}`;
  return hasKey(key) ? t(key) : t('batch.stateUnknown');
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
  const key = `batch.itemState.${state}`;
  return hasKey(key) ? t(key) : '—';
}

export function BatchPanel({ onChange }: BatchPanelProps): JSX.Element {
  const { studio, notify } = useStudio();
  const follow = useBatchFollow();
  const [open, setOpen] = useState(false);

  const [tracks, setTracks] = useState<ImportedItem[]>([]);
  const [tracksLoading, setTracksLoading] = useState(false);
  const [tracksError, setTracksError] = useState<string | null>(null);
  const [page, setPage] = useState(0);
  const [selected, setSelected] = useState<string[]>([]);
  const [profile, setProfile] = useState<Profile>(loadProfile);

  const [performing, setPerforming] = useState(false);
  const performingRef = useRef(false);
  const [actionError, setActionError] = useState<string | null>(null);
  /** Ein beendeter Stapel aus dem Verlauf; sonst gilt der verfolgte. */
  const [viewed, setViewed] = useState<BatchStatusResult | null>(null);
  const [batches, setBatches] = useState<BatchSummary[]>([]);
  const [batchOffset, setBatchOffset] = useState(0);
  const [batchTotal, setBatchTotal] = useState(0);
  /** Echte Fehler je Stapel des Verlaufs. */
  const [realFailures, setRealFailures] = useState<Record<string, number>>({});
  const [batchesError, setBatchesError] = useState<string | null>(null);
  const [summary, setSummary] = useState<BatchStatusResult | null>(null);

  const mountedRef = useRef(true);
  const tracksSeq = useRef(0);
  const listSeq = useRef(0);
  const viewSeq = useRef(0);
  const openRef = useRef(open);
  openRef.current = open;

  const status = viewed ?? follow.status;
  const activeBatchId = status?.batch_id ?? null;
  const tracksById = useMemo(() => {
    const map = new Map<string, ImportedItem>();
    for (const track of tracks) map.set(track.assignment_id, track);
    return map;
  }, [tracks]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const loadTracks = useCallback(async () => {
    if (!studio) return;
    tracksSeq.current += 1;
    const seq = tracksSeq.current;
    const current = () => mountedRef.current && seq === tracksSeq.current;
    setTracksLoading(true);
    setTracksError(null);
    try {
      const collected: ImportedItem[] = [];
      const seen = new Set<string>();
      let offset = 0;
      let total: number | null = null;
      for (;;) {
        const res = (await studio.call('tracks.list', {
          limit: TRACKS_PAGE_LIMIT,
          offset,
        })) as { items?: ImportedItem[] };
        const batch = Array.isArray(res?.items) ? res.items : [];
        for (const item of batch) {
          if (!seen.has(item.assignment_id)) {
            seen.add(item.assignment_id);
            collected.push(item);
          }
        }
        if (typeof (res as { total?: unknown })?.total === 'number') {
          total = (res as { total: number }).total;
        }
        offset += batch.length;
        if (batch.length < TRACKS_PAGE_LIMIT) break;
        if (total != null && collected.length >= total) break;
      }
      if (!current()) return;
      setTracks(collected);
      const allowed = new Set(collected.map((i) => i.assignment_id));
      setSelected((prev) => prev.filter((id) => allowed.has(id)));
      const maxPage = Math.max(0, Math.ceil(collected.length / PAGE_SIZE) - 1);
      setPage((prev) => Math.min(prev, maxPage));
    } catch (err) {
      if (current()) setTracksError(rawError(err));
    } finally {
      if (current()) setTracksLoading(false);
    }
  }, [studio]);

  const loadBatchList = useCallback(async (nextOffset: number) => {
    if (!studio) return;
    listSeq.current += 1;
    const seq = listSeq.current;
    const current = () => mountedRef.current && seq === listSeq.current;
    try {
      const res = (await studio.call('batch.list', {
        limit: BATCH_PAGE_LIMIT,
        offset: nextOffset,
      })) as BatchListResult;
      const list = Array.isArray(res?.batches) ? res.batches : [];
      if (!current()) return;
      setBatches(list);
      setBatchOffset(nextOffset);
      setBatchTotal(typeof res?.total === 'number' ? res.total : list.length);
      setBatchesError(null);
      // Die Liste zählt „nichts gefunden“ als fehlgeschlagen; was es war, steht im Stapel.
      for (const b of list) {
        if (b.failed === 0) continue;
        const full = (await studio.call('batch.status', { batch_id: b.batch_id })) as BatchStatusResult;
        if (!current()) return;
        setRealFailures((prev) => ({ ...prev, [b.batch_id]: failureCount(full) }));
      }
    } catch (err) {
      if (current()) setBatchesError(rawError(err));
    }
  }, [studio]);

  // Die Verfolgung hängt am Projekt, nicht am Dialog: Varianten und die
  // Abschlussmeldung kommen auch bei geschlossenem Dialog.
  const hooksRef = useRef({ onChange, notify, loadBatchList });
  hooksRef.current = { onChange, notify, loadBatchList };
  useEffect(() => {
    if (!studio) return undefined;
    return batchFollower.attach(studio, {
      onVariants: async () => {
        await hooksRef.current.onChange?.();
      },
      onFinished: (done) => {
        const clean = shownState(done) === 'completed';
        hooksRef.current.notify(finishedText(done), clean ? 'info' : 'error');
        if (clean || done.state === 'completed_with_issues') setSummary(done);
        if (openRef.current) void hooksRef.current.loadBatchList(0);
      },
      onLost: (err) =>
        hooksRef.current.notify(t('batch.statusLost', { error: describeError(err) }), 'error', rawCode(err)),
    });
  }, [studio]);

  const selectBatch = useCallback(
    async (batchId: string) => {
      if (!studio) return;
      viewSeq.current += 1;
      const seq = viewSeq.current;
      setActionError(null);
      try {
        const res = (await studio.call('batch.status', { batch_id: batchId })) as BatchStatusResult;
        if (!mountedRef.current || seq !== viewSeq.current) return;
        if (isTerminal(res.state) || res.state === 'draft') {
          setViewed(res);
          setSummary(res.state === 'completed' || res.state === 'completed_with_issues' ? res : null);
        } else {
          setViewed(null);
          setSummary(null);
          batchFollower.follow(batchId);
        }
      } catch (err) {
        if (mountedRef.current && seq === viewSeq.current) setActionError(rawError(err));
      }
    },
    [studio],
  );

  useEffect(() => {
    if (!open) return;
    setProfile(loadProfile());
    void loadTracks();
    void loadBatchList(0);
  }, [open, loadTracks, loadBatchList]);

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

  /** Eine Aktion zur Zeit; ein zweiter Klick vor dem Neuzeichnen zählt nicht. */
  const perform = useCallback(async (action: () => Promise<void>) => {
    if (performingRef.current) return;
    performingRef.current = true;
    setPerforming(true);
    setActionError(null);
    try {
      await action();
    } catch (err) {
      if (mountedRef.current) setActionError(rawError(err));
    } finally {
      performingRef.current = false;
      if (mountedRef.current) setPerforming(false);
    }
  }, []);

  const showFollowed = useCallback(() => {
    viewSeq.current += 1;
    setViewed(null);
    setSummary(null);
  }, []);

  const runCreate = useCallback(() => {
    if (!studio || selected.length === 0) return;
    void perform(async () => {
      try {
        await batchFollower.start(studio, selected.slice(0, MAX_CREATE), profile);
        if (!mountedRef.current) return;
        showFollowed();
        setSelected([]);
      } finally {
        if (mountedRef.current) await loadBatchList(0);
      }
    });
  }, [studio, selected, profile, perform, showFollowed, loadBatchList]);

  const runControl = useCallback(
    (method: 'batch.start' | 'batch.pause' | 'batch.resume' | 'batch.cancel' | 'batch.retry') => {
      if (!studio || !activeBatchId) return;
      void perform(async () => {
        if (method === 'batch.start') await batchFollower.launch(studio, activeBatchId);
        else {
          await studio.call(method, { batch_id: activeBatchId, mutation_token: newMutationToken() });
          if (mountedRef.current) batchFollower.follow(activeBatchId);
        }
        if (!mountedRef.current) return;
        showFollowed();
        await loadBatchList(batchOffset);
      });
    },
    [studio, activeBatchId, perform, showFollowed, loadBatchList, batchOffset],
  );

  const close = useCallback(() => setOpen(false), []);
  useEscapeClose(open, close);

  const pageCount = Math.max(1, Math.ceil(tracks.length / PAGE_SIZE));
  const pageSafe = Math.min(page, pageCount - 1);
  const pageItems = tracks.slice(pageSafe * PAGE_SIZE, pageSafe * PAGE_SIZE + PAGE_SIZE);
  const pageIds = pageItems.map((item) => item.assignment_id);
  const pageAllSelected = pageIds.length > 0 && pageIds.every((id) => selected.includes(id));
  const selectedOverLimit = selected.length >= MAX_CREATE;

  const failedItems = useMemo(
    () => (status ? status.items.filter((it) => it.state === 'failed' && !foundNothing(it)) : []),
    [status],
  );

  const summaryCounts = useMemo(() => {
    if (!summary) return null;
    return {
      candidates: variantCount(summary),
      noEvents: summary.items.filter(foundNothing).length,
      failed: failureCount(summary),
    };
  }, [summary]);

  const canPause = status != null && (status.state === 'running' || status.state === 'queued');
  const canResume = status != null && status.state === 'paused';
  const canCancel =
    status != null &&
    (status.state === 'running' ||
      status.state === 'queued' ||
      status.state === 'paused' ||
      status.state === 'pausing');
  // Abgebrochene Stapel sind endgueltig; die Engine verweigert dafuer
  // batch.retry (BATCH_STATE) und der Plan verbietet Retry von cancelled.
  const canRetry =
    status != null &&
    (status.state === 'interrupted' ||
      status.state === 'completed_with_issues' ||
      status.state === 'paused');

  const failures = status ? failureCount(status) : 0;
  const running = follow.status && !isTerminal(follow.status.state) ? follow.status : null;

  const renderSourceLabel = (it: BatchStatusItem): string => {
    const found = tracksById.get(it.assignment_id);
    if (found) return found.basename;
    return t('batch.removedSource');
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
        {t('batch.button')}
        {running ? (
          <span className="badge" data-testid="batch-progress" title={t('batch.progressTitle')}>
            {running.succeeded + running.failed}/{running.total}
          </span>
        ) : null}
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
                <Icon name="render" size={16} /> {t('batch.title')}
              </h2>
              <button type="button" className="btn btn--icon" onClick={close} aria-label={t('batch.closeDialog')}>
                <Icon name="close" size={14} />
              </button>
            </header>

            <div className="bt-body">
              {summary && summaryCounts ? (
                <div className="bt-summary" role="status" aria-live="polite" aria-label={t('batch.summaryRegion')}>
                  <div className="bt-status__head">
                    <span className={`bt-state bt-state--${stateTone(shownState(summary))}`} title={summary.batch_id}>
                      {stateLabel(shownState(summary))}
                    </span>
                    <button
                      type="button"
                      className="btn btn--icon"
                      onClick={() => setSummary(null)}
                      aria-label={t('batch.closeSummary')}
                    >
                      <Icon name="close" size={12} />
                    </button>
                  </div>
                  <div className="bt-metrics">
                    <span>
                      {t('batch.total')} <strong>{summary.total}</strong>
                    </span>
                    <span className="bt-metric--ok">
                      {t('batch.succeeded')} <strong>{summary.succeeded}</strong>
                    </span>
                    <span className="bt-metric--bad">
                      {t('batch.failed')} <strong>{summaryCounts.failed}</strong>
                    </span>
                    <span>
                      {t('batch.noSeparateSounds')} <strong>{summaryCounts.noEvents}</strong>
                    </span>
                    <span>
                      {t('batch.clipsLabel')} <strong>{summaryCounts.candidates}</strong>
                    </span>
                  </div>
                </div>
              ) : null}
              {!studio ? (
                <div className="inline-error" role="alert">
                  <Icon name="alert" size={14} />
                  <span>{t('batch.noBridge')}</span>
                </div>
              ) : null}

              <section className="bt-section" aria-labelledby="bt-create-title">
                <h3 id="bt-create-title" className="bt-section-title">
                  {t('batch.newBatch')}
                </h3>

                <div className="bt-profile">
                  <span className="field__label">{t('batch.profileLabel')}</span>
                  <div className="bt-seg" role="radiogroup" aria-label={t('batch.profileGroup')}>
                    {profileOptions().map((opt) => (
                      <button
                        key={opt.value}
                        type="button"
                        role="radio"
                        aria-checked={profile === opt.value}
                        className={`bt-seg__btn ${profile === opt.value ? 'is-active' : ''}`}
                        onClick={() => {
                          setProfile(opt.value);
                          saveProfile(opt.value);
                        }}
                        disabled={performing}
                        title={opt.hint}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                  <p className="bt-profile__hint" data-testid="batch-profile-hint">
                    {profileOptions().find((o) => o.value === profile)?.hint}
                  </p>
                </div>

                <div className="bt-tracks">
                  <div className="bt-tracks__head">
                    <span>
                      {tracks.length > 0
                        ? t('batch.sourcesHeadingCount', { total: tracks.length })
                        : t('batch.sourcesHeading')}{' '}
                      · <strong>{selected.length}</strong> {t('batch.selected')}
                      {selectedOverLimit ? ` · ${t('batch.max', { max: MAX_CREATE })}` : ''}
                    </span>
                    <div className="bt-tracks__nav">
                      <button
                        type="button"
                        className="btn btn--sm btn--ghost"
                        onClick={() => void loadTracks()}
                        disabled={tracksLoading}
                      >
                        <Icon name="refresh" size={12} />
                        {t('batch.reload')}
                      </button>
                      <button
                        type="button"
                        className="btn btn--sm btn--ghost"
                        onClick={() => {
                          setSelected((prev) => {
                            const next = [...prev];
                            for (const track of tracks) {
                              if (next.length >= MAX_CREATE) break;
                              if (!next.includes(track.assignment_id)) next.push(track.assignment_id);
                            }
                            return next;
                          });
                        }}
                        disabled={tracks.length === 0 || tracks.length > MAX_CREATE || performing}
                        title={
                          tracks.length > MAX_CREATE
                            ? t('batch.selectAllLimit', { max: MAX_CREATE })
                            : t('batch.selectAllTitle')
                        }
                      >
                        {t('batch.selectAll')}
                      </button>
                      <button
                        type="button"
                        className="btn btn--sm btn--ghost"
                        onClick={() => setSelected([])}
                        disabled={selected.length === 0 || performing}
                      >
                        {t('batch.clearSelection')}
                      </button>
                    </div>
                  </div>

                  {tracksLoading ? (
                    <div className="bt-busy" role="status" aria-live="polite">
                      <span className="busybar__dot" />
                      <span>{t('batch.loadingSources')}</span>
                    </div>
                  ) : tracksError ? (
                    <InlineError error={tracksError} />
                  ) : tracks.length === 0 ? (
                    <div className="bt-empty">{t('batch.noSources')}</div>
                  ) : (
                    <>
                      <div className="bt-list" role="group" aria-label={t('batch.sourceList')}>
                        <div className="bt-row bt-row--head">
                          <span className="bt-row__check">
                            <input
                              type="checkbox"
                              checked={pageAllSelected}
                              onChange={(e) => toggleAllPage(pageIds, e.target.checked)}
                              aria-label={t('batch.selectPage')}
                              disabled={performing}
                            />
                          </span>
                          <span className="bt-row__name">{t('batch.columnSource')}</span>
                          <span className="bt-row__meta">{t('batch.columnDetails')}</span>
                        </div>
                        {pageItems.map((item) => {
                          const checked = selected.includes(item.assignment_id);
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
                                  aria-label={t('batch.selectSource', { name: item.basename })}
                                />
                              </span>
                              <span className="bt-row__name" title={item.basename}>
                                {item.basename}
                              </span>
                              <span className="bt-row__meta">
                                {item.channels === 1 ? t('batch.mono') : t('batch.stereo')} · {formatTime(item.frames, item.rate)}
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
                          aria-label={t('batch.previousPage')}
                        >
                          {t('batch.back')}
                        </button>
                        <span className="bt-pager__label">
                          {t('batch.pageOf', { page: pageSafe + 1, pages: pageCount })}
                        </span>
                        <button
                          type="button"
                          className="btn btn--sm btn--ghost"
                          onClick={() => setPage(Math.min(pageCount - 1, pageSafe + 1))}
                          disabled={pageSafe >= pageCount - 1}
                          aria-label={t('batch.nextPage')}
                        >
                          {t('batch.next')}
                        </button>
                      </div>
                    </>
                  )}
                </div>

                <div className="bt-actions">
                  <button
                    type="button"
                    className="btn btn--accent"
                    onClick={runCreate}
                    disabled={selected.length === 0 || performing || !studio}
                    data-testid="batch-start"
                  >
                    <Icon name="play" size={14} />
                    {performing ? t('batch.starting') : t('batch.startBatch', { number: selected.length })}
                  </button>
                  <span className="bt-hint">
                    {t('batch.backgroundHint')}
                  </span>
                </div>
              </section>

              <section className="bt-section" aria-labelledby="bt-active-title">
                <h3 id="bt-active-title" className="bt-section-title">
                  {t('batch.activeBatch')}
                </h3>
                {status ? (
                  <div className="bt-status">
                    <div className="bt-status__head">
                      <span className={`bt-state bt-state--${stateTone(shownState(status))}`} title={status.batch_id}>
                        {stateLabel(shownState(status))}
                      </span>
                      {!viewed && follow.error ? (
                        <span className="bt-hint" {...codeProps(follow.error)}>
                          {describeError(follow.error)}
                        </span>
                      ) : null}
                    </div>
                    <div className="bt-progress" role="progressbar" aria-valuemin={0} aria-valuemax={status.total} aria-valuenow={status.succeeded + status.failed} aria-label={t('batch.progress')}>
                      <span
                        className="bt-progress__ok"
                        style={{ width: `${status.total > 0 ? (status.succeeded / status.total) * 100 : 0}%` }}
                      />
                      <span
                        className="bt-progress__bad"
                        style={{ width: `${status.total > 0 ? (failures / status.total) * 100 : 0}%` }}
                      />
                    </div>
                    <div className="bt-metrics">
                      <span>
                        {t('batch.total')} <strong>{status.total}</strong>
                      </span>
                      <span className="bt-metric--ok">
                        {t('batch.succeeded')} <strong>{status.succeeded}</strong>
                      </span>
                      <span className="bt-metric--bad">
                        {t('batch.failed')} <strong>{failures}</strong>
                      </span>
                    </div>

                    <div className="bt-controls" role="toolbar" aria-label={t('batch.controls')}>
                      {status.state === 'draft' ? (
                        <button
                          type="button"
                          className="btn btn--sm btn--accent"
                          onClick={() => runControl('batch.start')}
                          disabled={performing}
                        >
                          <Icon name="play" size={12} />
                          {t('batch.start')}
                        </button>
                      ) : null}
                      <button
                        type="button"
                        className="btn btn--sm"
                        onClick={() => runControl('batch.pause')}
                        disabled={!canPause || performing}
                      >
                        <Icon name="pause" size={12} />
                        {t('batch.pause')}
                      </button>
                      <button
                        type="button"
                        className="btn btn--sm"
                        onClick={() => runControl('batch.resume')}
                        disabled={!canResume || performing}
                      >
                        <Icon name="play" size={12} />
                        {t('batch.resume')}
                      </button>
                      <button
                        type="button"
                        className="btn btn--sm"
                        onClick={() => runControl('batch.cancel')}
                        disabled={!canCancel || performing}
                      >
                        <Icon name="x" size={12} />
                        {t('batch.cancel')}
                      </button>
                      <button
                        type="button"
                        className="btn btn--sm"
                        onClick={() => runControl('batch.retry')}
                        disabled={!canRetry || performing}
                      >
                        <Icon name="refresh" size={12} />
                        {t('batch.retry')}
                      </button>
                    </div>

                    {status.items.length > 0 ? (
                      <ul className="bt-items" role="list">
                        {status.items.map((it) => (
                          <li
                            key={it.assignment_id}
                            className={`bt-item bt-item--${foundNothing(it) ? 'empty' : it.state}`}
                          >
                            <span className={`bt-dot bt-dot--${foundNothing(it) ? 'cancelled' : it.state}`} aria-hidden="true" />
                            <span className="bt-item__name" title={it.assignment_id}>
                              {renderSourceLabel(it)}
                            </span>
                            <span className="bt-item__state">{foundNothing(it) ? t('batch.itemDone') : itemStateLabel(it.state)}</span>
                            <span className="bt-item__cand">{t('batch.clips', { count: it.candidate_count })}</span>
                            {it.error_code ? (
                              <span
                                className="bt-item__err"
                                {...codeProps(it.error_code)}
                                title={describeError(it.error_code)}
                              >
                                {describeError(it.error_code)}
                              </span>
                            ) : null}
                          </li>
                        ))}
                      </ul>
                    ) : null}

                    {failedItems.length > 0 ? (
                      <div className="bt-errors" role="alert">
                        <strong>{t('batch.errorsInBatch', { count: failedItems.length })}</strong>
                        <ul>
                          {failedItems.map((it) => (
                            <li key={it.assignment_id} {...codeProps(it.error_code)}>
                              {renderSourceLabel(it)}: {describeError(it.error_code)}
                            </li>
                          ))}
                        </ul>
                      </div>
                    ) : null}

                    {isTerminal(status.state) ? (
                      <div className="bt-complete" role="status">
                        <Icon name={failures === 0 ? 'check' : 'alert'} size={14} />
                        <span>
                          {failures === 0
                            ? t('batch.completeClean')
                            : t('batch.completeWithErrors', { count: failures })}
                        </span>
                      </div>
                    ) : null}
                  </div>
                ) : (
                  <div className="bt-empty">{t('batch.noActive')}</div>
                )}
              </section>

              <section className="bt-section" aria-labelledby="bt-history-title">
                <div className="bt-history-head">
                  <h3 id="bt-history-title" className="bt-section-title">
                    {t('batch.history')}
                  </h3>
                  <button
                    type="button"
                    className="btn btn--sm btn--ghost"
                    onClick={() => void loadBatchList(batchOffset)}
                  >
                    <Icon name="refresh" size={12} />
                    {t('batch.refresh')}
                  </button>
                </div>
                {batchesError ? (
                  <InlineError error={batchesError} />
                ) : batches.length === 0 ? (
                  <div className="bt-empty">{t('batch.noHistory')}</div>
                ) : (
                  <ul className="bt-history" role="list">
                    {batches.map((b, i) => {
                      const failed = Math.min(b.failed, realFailures[b.batch_id] ?? 0);
                      const empty = b.failed - failed;
                      const shown = b.state === 'completed_with_issues' && failed === 0 ? 'completed' : b.state;
                      return (
                      <li key={b.batch_id}>
                        <button
                          type="button"
                          className={`bt-history__row ${b.batch_id === activeBatchId ? 'is-active' : ''}`}
                          onClick={() => void selectBatch(b.batch_id)}
                          aria-pressed={b.batch_id === activeBatchId}
                          title={b.batch_id}
                        >
                          <span className={`bt-state bt-state--${stateTone(shown)}`}>{stateLabel(shown)}</span>
                          <span className="bt-history__id">{t('batch.historyNumber', { number: batchTotal - batchOffset - i })}</span>
                          <span className="bt-history__metric">
                            {t('batch.historySources', { done: b.succeeded, count: b.total })}
                            {empty > 0 ? ` · ${t('batch.withoutSounds', { count: empty })}` : ''}
                            {failed > 0 ? ` · ${t('batch.failedCount', { count: failed })}` : ''}
                          </span>
                        </button>
                      </li>
                      );
                    })}
                  </ul>
                )}
                {batchTotal > BATCH_PAGE_LIMIT ? (
                  <div className="bt-tracks__nav" role="navigation" aria-label={t('batch.historyPages')}>
                    <button
                      type="button"
                      className="btn btn--sm btn--ghost"
                      onClick={() => void loadBatchList(Math.max(0, batchOffset - BATCH_PAGE_LIMIT))}
                      disabled={batchOffset <= 0}
                    >
                      {t('batch.back')}
                    </button>
                    <span className="bt-pager__label">
                      {t('batch.pageOf', {
                        page: Math.floor(batchOffset / BATCH_PAGE_LIMIT) + 1,
                        pages: Math.max(1, Math.ceil(batchTotal / BATCH_PAGE_LIMIT)),
                      })}
                    </span>
                    <button
                      type="button"
                      className="btn btn--sm btn--ghost"
                      onClick={() => void loadBatchList(batchOffset + BATCH_PAGE_LIMIT)}
                      disabled={batchOffset + BATCH_PAGE_LIMIT >= batchTotal}
                    >
                      {t('batch.next')}
                    </button>
                  </div>
                ) : null}
              </section>

              {actionError ? (
                <InlineError error={actionError} />
              ) : null}
            </div>

            <footer className="bt-foot">
              <button type="button" className="btn btn--ghost" onClick={close}>
                {t('batch.close')}
              </button>
            </footer>
          </div>
        </div>
      ) : null}
    </div>
  );
}

export default BatchPanel;
