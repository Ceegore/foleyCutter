import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useStudio } from '../state/StudioProvider';
import { newMutationToken, useStudioStore } from '../state/StudioStore';
import { describeError, describeImportWarning } from '../state/errors';
import type { ImportedItem } from '../state/studio-api';
import { formatTime } from '../state/timing';
import { Icon } from '../components/Icon';
import { BusyBar, EmptyState } from '../components/Busy';
import { t } from '../i18n/index.ts';
import '../styles/import.css';
import {
  batchFollower,
  isTerminal,
  loadProfile,
  profileOptions,
  saveProfile,
  useBatchFollow,
  variantCount,
  type Profile,
} from './batchFollow';
import { InlineError } from '../components/InlineError';
import {
  codeProps,
  rawCode, rawError,
  readLocal,
  writeLocal,
} from './panelBridge';

interface AudioStream {
  index: number;
  codec: string;
  channels: number;
  sample_rate: number;
  language: string | null;
  title: string | null;
}

interface FileError {
  basename?: string;
  code?: string;
}

interface CommitResult {
  items?: ImportedItem[];
  errors?: FileError[];
}

interface PreviewItem {
  basename: string;
  size_bytes: number;
  /** Platz in der Dateiliste des Main-Prozesses; Schlüssel für die Tonspur. */
  ref?: number;
  duration_seconds?: number | null;
  selected_stream_index?: number;
  audio_streams?: AudioStream[];
  warnings?: string[];
}

interface PreviewResult {
  items?: PreviewItem[];
  errors?: FileError[];
}

type SourceKind = 'files' | 'folder';

interface SourceEntry {
  key: string;
  token: string;
  kind: SourceKind;
  names: string[];
}

interface PreviewEntry extends SourceEntry {
  busy: boolean;
  items: PreviewItem[];
  warnings: PreviewProblem[];
  errors: PreviewProblem[];
  failed: string | null;
}

interface PreviewProblem {
  name: string;
  text: string;
  code: string | null;
}

/** Gilt für jede Quelle und sagt nichts über diese eine aus. */
const QUIET_WARNINGS = new Set(['SEMANTIC_QUALITY_NOT_CHECKED']);

function warningTexts(codes: string[] | undefined): Array<{ code: string; text: string }> {
  return (codes ?? [])
    .filter((code) => !QUIET_WARNINGS.has(code))
    .map((code) => ({ code, text: describeImportWarning(code) }));
}

function problemsOf(errors: FileError[]): PreviewProblem[] {
  // In Ordnern liegt oft anderes neben den Medien; das ist eine Zeile wert, nicht hundert.
  const other = errors.filter((e) => e.code === 'UNSUPPORTED_SOURCE_FORMAT');
  const rest = other.length > 3 ? errors.filter((e) => e.code !== 'UNSUPPORTED_SOURCE_FORMAT') : errors;
  const problems = rest.map((e) => ({
    name: e.basename || t('import.unnamedSource'),
    text: describeError(e.code ?? ''),
    code: e.code ?? null,
  }));
  if (other.length > 3) {
    problems.push({
      name: t('import.files', { count: other.length }),
      text: t('import.otherFormat'),
      code: 'UNSUPPORTED_SOURCE_FORMAT',
    });
  }
  return problems;
}

function sizeLabel(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return '—';
  if (bytes < 1024) return `${bytes} B`;
  const units = ['KB', 'MB', 'GB', 'TB'];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(value >= 10 ? 0 : 1)} ${units[unit]}`;
}

function channelLabel(channels: number): string {
  if (channels === 1) return t('import.mono');
  if (channels === 2) return t('import.stereo');
  return t('import.channels', { count: channels });
}

function streamLabel(stream: AudioStream, position: number): string {
  return [
    t('import.track', { number: position + 1 }),
    stream.title,
    stream.language,
    channelLabel(stream.channels),
    stream.sample_rate ? `${stream.sample_rate / 1000} kHz` : null,
    stream.codec,
  ]
    .filter(Boolean)
    .join(' · ');
}

function countDuplicates(items: PreviewItem[]): number {
  return items.length - new Set(items.map((it) => it.basename.normalize('NFKC').toLowerCase())).size;
}

const COPY_KEY = 'foley.import.copyMode';
const PREFLIGHT_KEY = 'foley.import.preview';
const SHOWN_PROBLEMS = 20;

export function ImportPanel(): JSX.Element {
  const { studio, notify } = useStudio();
  const { state, getState, refreshItemsAndCandidates, selectItem } = useStudioStore();
  const follow = useBatchFollow();

  const [busyScope, setBusyScope] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [lastImport, setLastImport] = useState<{ count: number; errors: number } | null>(null);
  const [lastProblems, setLastProblems] = useState<{ errors: PreviewProblem[]; warnings: PreviewProblem[] }>({
    errors: [],
    warnings: [],
  });
  const [copyMode, setCopyMode] = useState<'copy' | 'reference'>(() =>
    readLocal(COPY_KEY) === 'reference' ? 'reference' : 'copy',
  );
  const [preflight, setPreflight] = useState(() => readLocal(PREFLIGHT_KEY) !== 'off');
  const [preview, setPreview] = useState<PreviewEntry | null>(null);
  const [streams, setStreams] = useState<Record<number, number>>({});
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);
  /** Frisch importierte Quellen, für die noch keine Erkennung lief. */
  const [fresh, setFresh] = useState<string[]>([]);
  const [profile, setProfile] = useState<Profile>(loadProfile);
  const [detecting, setDetecting] = useState(false);

  const detectRef = useRef(false);
  const busyRef = useRef(false);
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  /** Eine Import-Aktion zur Zeit, auch bei zwei Klicks vor dem Neuzeichnen. */
  const exclusive = useCallback(async (scope: string, action: () => Promise<void>) => {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusyScope(scope);
    setError(null);
    try {
      await action();
    } catch (err) {
      if (mountedRef.current) setError(rawError(err));
    } finally {
      busyRef.current = false;
      if (mountedRef.current) {
        setBusyScope(null);
        setProgress(null);
      }
    }
  }, []);

  const commit = useCallback(
    async (entry: SourceEntry, chosen: Record<number, number>) => {
      if (!studio) return;
      setLastProblems({ errors: [], warnings: [] });
      try {
        const res = (await studio.call('import.commit', {
          path_token: entry.token,
          kind: entry.kind,
          copy_mode: copyMode,
          recurse: entry.kind === 'folder',
          mutation_token: newMutationToken(),
          ...(Object.keys(chosen).length ? { streams: chosen } : {}),
        })) as CommitResult;
        if (!mountedRef.current) return;
        const items = Array.isArray(res?.items) ? res.items : [];
        const errs = Array.isArray(res?.errors) ? res.errors : [];
        const warnings = items.flatMap((it) =>
          warningTexts(it.warnings).map(({ code, text }) => ({ name: it.basename, text, code })),
        );
        setLastImport({ count: items.length, errors: errs.length });
        setLastProblems({ errors: problemsOf(errs), warnings });
        setPreview(null);
        setFresh(Array.from(new Set(items.map((it) => it.assignment_id))));
        const summary = t('import.toast', { count: items.length });
        notify(
          errs.length ? `${summary}, ${t('import.errorCount', { count: errs.length })}` : summary,
          errs.length ? 'error' : 'info',
        );
        // Ordnet neue Quellen eindeutig passenden Aufträgen zu, damit die
        // Erkennung ihre Varianten gleich nach dem Auftrag benennt.
        await studio.call('request.list', { limit: 1, offset: 0 }).catch((err: unknown) => {
          notify(t('import.requestsNotAssigned', { error: describeError(err) }), 'error', rawCode(err));
        });
        const firstId = items[0]?.assignment_id ?? null;
        await refreshItemsAndCandidates(firstId);
        if (firstId && mountedRef.current) await selectItem(firstId);
      } catch (err) {
        // Was schon importiert ist, gehört in die Liste, auch wenn der Rest scheiterte.
        if (mountedRef.current && ['IMPORT_PARTIAL', 'STATUS_UNKNOWN'].includes(rawCode(err))) {
          setPreview(null);
          await refreshItemsAndCandidates(getState().selectedAssignmentId);
        }
        throw err;
      }
    },
    [studio, copyMode, notify, getState, refreshItemsAndCandidates, selectItem],
  );

  const runPreview = useCallback(
    async (entry: SourceEntry) => {
      if (!studio) return;
      setLastProblems({ errors: [], warnings: [] });
      setStreams({});
      const base: PreviewEntry = { ...entry, busy: true, items: [], warnings: [], errors: [], failed: null };
      setPreview(base);
      try {
        const res = (await studio.call('import.preview', {
          path_token: entry.token,
          kind: entry.kind,
          recurse: entry.kind === 'folder',
        })) as PreviewResult;
        if (!mountedRef.current) return;
        const items = (Array.isArray(res?.items) ? res.items : []).filter((it) => typeof it?.basename === 'string');
        const duplicates = countDuplicates(items);
        setPreview({
          ...base,
          busy: false,
          items,
          errors: problemsOf(Array.isArray(res?.errors) ? res.errors : []),
          warnings: duplicates
            ? [
                {
                  name: t('import.files', { count: duplicates }),
                  text: t('import.duplicateName'),
                  code: null,
                },
              ]
            : [],
        });
      } catch (err) {
        if (mountedRef.current) setPreview({ ...base, busy: false, failed: rawError(err) });
      }
    },
    [studio],
  );

  const startFromEntry = useCallback(
    async (kind: SourceKind, choice: { token: string; names?: string[] }) => {
      const entry: SourceEntry = {
        key: `${kind}:${choice.token}`,
        token: choice.token,
        kind,
        names: choice.names ?? [],
      };
      setBusyScope(entry.key);
      setFresh([]);
      setLastImport(null);
      if (preflight) await runPreview(entry);
      else {
        setPreview(null);
        await commit(entry, {});
      }
    },
    [preflight, runPreview, commit],
  );

  const pick = useCallback(
    (kind: SourceKind) => {
      if (!studio) return;
      void exclusive('choose', async () => {
        const choice = await studio.choose(kind);
        if (choice) await startFromEntry(kind, choice);
      });
    },
    [studio, exclusive, startFromEntry],
  );

  const onDrop = useCallback(
    (files: File[]) => {
      if (!studio || files.length === 0) return;
      if (busyRef.current) {
        notify(t('import.alreadyRunning'), 'error');
        return;
      }
      void exclusive('drop', async () => {
        const res = await studio.drop(files);
        await startFromEntry(res.kind, res);
      });
    },
    [studio, exclusive, startFromEntry, notify],
  );

  // Das ganze Fenster nimmt Dateien und Ordner an, außer ein Dialog ist offen.
  const dropRef = useRef(onDrop);
  dropRef.current = onDrop;
  useEffect(() => {
    const hasFiles = (e: DragEvent) => Array.from(e.dataTransfer?.types ?? []).includes('Files');
    const blocked = () => document.querySelector('[aria-modal="true"]') !== null;
    const over = (e: DragEvent) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      if (e.dataTransfer) e.dataTransfer.dropEffect = blocked() ? 'none' : 'copy';
      setDragOver(!blocked());
    };
    const leave = (e: DragEvent) => {
      if (e.relatedTarget === null) setDragOver(false);
    };
    const drop = (e: DragEvent) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      setDragOver(false);
      if (!blocked()) dropRef.current(Array.from(e.dataTransfer?.files ?? []));
    };
    window.addEventListener('dragover', over);
    window.addEventListener('dragleave', leave);
    window.addEventListener('drop', drop);
    return () => {
      window.removeEventListener('dragover', over);
      window.removeEventListener('dragleave', leave);
      window.removeEventListener('drop', drop);
    };
  }, []);

  const confirmPreview = useCallback(() => {
    if (!preview || preview.busy) return;
    void exclusive(preview.key, () => commit(preview, streams));
  }, [preview, streams, exclusive, commit]);

  const cancelPreview = useCallback(() => {
    if (!busyRef.current) setPreview(null);
  }, []);

  // Bei vielen oder großen Dateien arbeitet Main paketweise und nennt den Stand.
  useEffect(() => {
    const read = studio?.importProgress;
    if (busyScope === null || busyScope === 'choose' || !read) return undefined;
    let live = true;
    const timer = window.setInterval(() => {
      read().then(
        (next) => {
          if (live) setProgress(next);
        },
        () => undefined, // nur Anzeige; der Import meldet seine Fehler selbst
      );
    }, 700);
    return () => {
      live = false;
      window.clearInterval(timer);
    };
  }, [studio, busyScope]);

  const detect = useCallback(async () => {
    if (!studio || detectRef.current || fresh.length === 0) return;
    detectRef.current = true;
    setDetecting(true);
    setError(null);
    try {
      await batchFollower.start(studio, fresh, profile);
      if (mountedRef.current) setFresh([]);
    } catch (err) {
      if (mountedRef.current) setError(rawError(err));
    } finally {
      detectRef.current = false;
      if (mountedRef.current) setDetecting(false);
    }
  }, [studio, fresh, profile]);

  const running = follow.status && !isTerminal(follow.status.state) ? follow.status : null;
  const nameCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const it of state.items) counts.set(it.basename, (counts.get(it.basename) ?? 0) + 1);
    return counts;
  }, [state.items]);

  const busy = busyScope !== null;
  const counted = progress && progress.total > 1 ? progress : null;
  const previewLabel = counted
    ? t('import.previewRunningProgress', { done: counted.done, total: counted.total })
    : t('import.previewRunning');
  const importLabel = counted
    ? t('import.importRunningProgress', { done: counted.done, total: counted.total })
    : t('import.importRunning');
  // Dateien mit Tonspurwahl oder Hinweis zuerst, damit keine davon untergeht.
  const previewItems = useMemo(() => {
    const items = preview?.items ?? [];
    const special = (it: PreviewItem) =>
      (it.audio_streams?.length ?? 0) > 1 || warningTexts(it.warnings).length > 0;
    return [...items.filter(special), ...items.filter((it) => !special(it))].slice(0, 100);
  }, [preview]);
  const previewBytes = useMemo(
    () => (preview?.items ?? []).reduce((sum, it) => sum + (Number(it.size_bytes) || 0), 0),
    [preview],
  );

  return (
    <section className="panel panel--import" aria-label={t('import.title')}>
      <header className="panel__head">
        <h2>
          <Icon name="import" size={16} /> {t('import.title')}
        </h2>
        <div className="import-panel__actions">
          <button
            type="button"
            className="btn btn--accent btn--sm"
            onClick={() => pick('files')}
            disabled={busy || !studio}
            data-testid="import-files"
          >
            {t('import.chooseFiles')}
          </button>
          <button
            type="button"
            className="btn btn--sm"
            onClick={() => pick('folder')}
            disabled={busy || !studio}
            data-testid="import-folder"
            title={t('import.chooseFolderTitle')}
          >
            {t('import.chooseFolder')}
          </button>
        </div>
      </header>

      <div className={`dropzone ${dragOver ? 'dropzone--over' : ''}`}>
        <Icon name="import" size={22} />
        <div>
          <strong>{t('import.dropHere')}</strong>
          <span>{t('import.dropOr')}</span>
        </div>
      </div>

      <div className="import-options" role="group" aria-label={t('import.options')}>
        <label className="import-option">
          <input
            type="checkbox"
            checked={copyMode === 'reference'}
            onChange={(e) => {
              const next = e.target.checked ? 'reference' : 'copy';
              setCopyMode(next);
              writeLocal(COPY_KEY, next);
            }}
            disabled={busy}
            data-testid="import-copy-mode"
          />
          <span>{t('import.referenceOnly')}</span>
          <small>
            {copyMode === 'reference'
              ? t('import.referenceHint')
              : t('import.copyHint')}
          </small>
        </label>
        <label className="import-option">
          <input
            type="checkbox"
            checked={preflight}
            onChange={(e) => {
              setPreflight(e.target.checked);
              writeLocal(PREFLIGHT_KEY, e.target.checked ? 'on' : 'off');
            }}
            disabled={busy}
            data-testid="import-preflight"
          />
          <span>{t('import.showPreview')}</span>
          <small>{t('import.showPreviewHint')}</small>
        </label>
      </div>

      <BusyBar
        active={busy && busyScope !== 'choose'}
        label={preview?.busy ? previewLabel : importLabel}
      />
      {lastImport ? (
        <div className="import-summary" role="status">
          <span>{t('import.imported', { count: lastImport.count })}</span>
          {lastImport.errors ? <span className="badge badge--warn">{t('import.errorCount', { count: lastImport.errors })}</span> : null}
        </div>
      ) : null}
      {error ? <InlineError error={error} /> : null}
      <ProblemList tone="error" label={t('import.errorsBySource')} problems={lastProblems.errors} />
      <ProblemList tone="warn" label={t('import.notesBySource')} problems={lastProblems.warnings} />

      {fresh.length > 0 && !running ? (
        <div className="import-next" role="region" aria-label={t('import.nextStepRegion')}>
          <strong>{t('import.nextStep')}</strong>
          <label className="import-next__profile">
            <span>{t('import.profile')}</span>
            <select
              value={profile}
              onChange={(e) => {
                const next = e.target.value as Profile;
                setProfile(next);
                saveProfile(next);
              }}
              disabled={detecting}
              data-testid="import-detect-profile"
            >
              {profileOptions().map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          </label>
          <small>{profileOptions().find((o) => o.value === profile)?.hint}</small>
          <button
            type="button"
            className="btn btn--accent btn--sm"
            onClick={() => void detect()}
            disabled={detecting || busy}
            data-testid="import-detect"
          >
            <Icon name="play" size={12} />
            {detecting ? t('import.starting') : t('import.detect', { number: fresh.length })}
          </button>
        </div>
      ) : null}
      {running ? (
        <div className="import-next" role="status" data-testid="import-detect-status">
          <span>
            {t(running.state === 'paused' ? 'import.detectPaused' : 'import.detectRunning', {
              count: running.total,
              done: running.succeeded + running.failed,
              clips: t('import.clips', { count: variantCount(running) }),
            })}
          </span>
        </div>
      ) : null}

      {preview ? (
        <div className="import-preview" role="region" aria-label={t('import.previewRegion')}>
          <div className="import-preview__head">
            <strong>{t('import.preview')}</strong>
            <span className="import-preview__meta">
              {preview.kind === 'folder' ? t('import.kindFolder') : t('import.kindFiles')}
              {preview.names.length ? ` · ${preview.names.slice(0, 2).join(', ')}${preview.names.length > 2 ? ' …' : ''}` : ''}
            </span>
          </div>
          {preview.failed ? (
            <InlineError error={preview.failed} prefix={t('import.previewFailed')} />
          ) : !preview.busy ? (
            <>
              <div className="import-preview__stats">
                <span>
                  <strong>{preview.items.length}</strong> {t('import.fileNoun', { count: preview.items.length })}
                </span>
                <span>
                  {t('import.size')} <strong>{sizeLabel(previewBytes)}</strong>
                </span>
                <span className={preview.errors.length ? 'import-preview__bad' : ''}>
                  <strong>{preview.errors.length}</strong> {t('import.errorNoun', { count: preview.errors.length })}
                </span>
              </div>
              <ProblemList tone="warn" label={t('import.notes')} problems={preview.warnings} />
              <ProblemList tone="error" label={t('import.previewErrors')} problems={preview.errors} />
              {previewItems.length > 0 ? (
                <ul className="import-preview__list" aria-label={t('import.detectedSources')}>
                  {previewItems.map((it, i) => (
                    <li key={it.ref ?? `${it.basename}-${i}`}>
                      <span className="import-preview__name" title={it.basename}>
                        {it.basename}
                      </span>
                      <span className="import-preview__size">
                        {typeof it.duration_seconds === 'number' ? `${formatTime(it.duration_seconds, 1)} · ` : ''}
                        {sizeLabel(Number(it.size_bytes) || 0)}
                      </span>
                      {it.ref !== undefined && (it.audio_streams?.length ?? 0) > 1 ? (
                        <select
                          className="import-preview__stream"
                          value={streams[it.ref] ?? it.selected_stream_index}
                          onChange={(e) => {
                            const ref = it.ref!;
                            const index = Number(e.target.value);
                            setStreams((prev) => ({ ...prev, [ref]: index }));
                          }}
                          disabled={busy}
                          aria-label={t('import.trackFor', { name: it.basename })}
                          data-testid="import-stream"
                        >
                          {it.audio_streams!.map((stream, position) => (
                            <option key={stream.index} value={stream.index}>
                              {streamLabel(stream, position)}
                            </option>
                          ))}
                        </select>
                      ) : null}
                      {warningTexts(it.warnings)
                        // Die Auswahl daneben sagt es schon.
                        .filter((w) => w.code !== 'FIRST_AUDIO_STREAM_USED' || it.ref === undefined)
                        .map((w) => (
                          <span key={w.code} className="import-preview__warn" title={w.code}>
                            {w.text}
                          </span>
                        ))}
                    </li>
                  ))}
                  {preview.items.length > previewItems.length ? (
                    <li className="import-preview__more">
                      {t('import.more', { number: preview.items.length - previewItems.length })}
                    </li>
                  ) : null}
                </ul>
              ) : null}
              <div className="import-preview__actions">
                <button
                  type="button"
                  className="btn btn--accent btn--sm"
                  onClick={confirmPreview}
                  disabled={busy || preview.items.length === 0}
                  data-testid="import-confirm"
                >
                  {t(copyMode === 'reference' ? 'import.confirmReference' : 'import.confirmImport', {
                    number: preview.items.length,
                  })}
                </button>
                <button
                  type="button"
                  className="btn btn--sm"
                  onClick={cancelPreview}
                  disabled={busy}
                  data-testid="import-cancel"
                >
                  {t('import.cancel')}
                </button>
              </div>
            </>
          ) : (
            <BusyBar active label={t('import.previewRunning')} />
          )}
        </div>
      ) : null}

      <div className="panel__section-head" aria-hidden="true">
        <span>{t('import.sources')}</span>
        <span>{state.items.length}</span>
      </div>
      {state.itemsLoading ? (
        <BusyBar active label={t('import.loadingSources')} />
      ) : state.itemsError ? (
        <InlineError error={state.itemsError} />
      ) : state.items.length === 0 ? (
        <EmptyState
          title={t('import.emptyTitle')}
          body={t('import.emptyBody')}
        />
      ) : (
        <ul className="source-list" role="list">
          {state.items.map((item) => {
            const isActive = item.assignment_id === state.selectedAssignmentId;
            // Gleichnamige Quellen sind verschiedene Tonspuren oder Fassungen.
            const twin = (nameCounts.get(item.basename) ?? 0) > 1;
            const detail = !twin
              ? ''
              : (item.versions ?? 1) > 1
                ? ` · ${t('import.revision', { number: item.version ?? '' })}`
                : item.stream_index !== undefined
                  ? ` · ${t('import.streamNumber', { number: item.stream_index })}`
                  : '';
            const notes = warningTexts(item.warnings);
            return (
              <li key={item.assignment_id}>
                <button
                  type="button"
                  className={`source-row ${isActive ? 'is-active' : ''}`}
                  onClick={() => void selectItem(item.assignment_id)}
                  aria-pressed={isActive}
                  aria-label={t('import.sourceRow', { name: item.basename })}
                >
                  <Icon name="wave" size={16} />
                  <span className="source-row__name" title={item.basename}>
                    {item.basename}
                  </span>
                  <span className="source-row__meta">
                    {channelLabel(item.channels)} · {formatTime(item.frames, item.rate)}
                    {detail}
                    {notes.length ? (
                      <span className="source-row__warn" title={notes.map((n) => n.text).join('\n')}>
                        <Icon name="alert" size={12} />
                      </span>
                    ) : null}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

function ProblemList({
  tone,
  label,
  problems,
}: {
  tone: 'error' | 'warn';
  label: string;
  problems: PreviewProblem[];
}): JSX.Element | null {
  if (problems.length === 0) return null;
  return (
    <ul className={`import-problems import-problems--${tone}`} aria-label={label}>
      {problems.slice(0, SHOWN_PROBLEMS).map((p, i) => (
        <li key={`${p.name}-${i}`} {...codeProps(p.code ?? '')}>
          <Icon name="alert" size={12} />
          <span>
            <strong>{p.name}</strong>: {p.text}
          </span>
        </li>
      ))}
      {problems.length > SHOWN_PROBLEMS ? <li>{t('import.more', { number: problems.length - SHOWN_PROBLEMS })}</li> : null}
    </ul>
  );
}
