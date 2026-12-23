import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useStudio } from '../state/StudioProvider';
import { newMutationToken, useStudioStore } from '../state/StudioStore';
import { useEscapeClose } from '../state/useEscapeClose';
import { describeError, describeExportReason, describeWarning } from '../state/errors';
import { hasKey, t } from '../i18n/index.ts';
import type { ChooseResult } from '../state/studio-api';
import { Icon } from '../components/Icon';
import { InlineError } from '../components/InlineError';
import { rawCode, rawError, readLocal, writeLocal } from './panelBridge';
import './export.css';

interface PreviewItem {
  candidate_id?: string;
  name?: string;
  action?: string;
  reason?: string;
  recipe_replay?: string;
  before?: { audio_path?: string; state?: string } | null;
}

interface BlockReason {
  code?: string;
  name?: string;
  other?: string;
  warning_id?: string;
  warning_ids?: string[];
}

interface BlockedItem {
  candidate_id?: string;
  code?: string;
  reasons?: BlockReason[];
}

interface Problem {
  code: string;
  message?: string;
  name?: string;
  suggestion?: string;
}

interface PreviewResult {
  preview_hash: string;
  count: number;
  items: PreviewItem[];
  blocked: BlockedItem[];
  items_total?: number;
  blocked_total?: number;
  unchanged_count?: number;
  withdrawn_count?: number;
  work_root_remembered?: boolean;
  problems?: Problem[];
}

type ExportKind = 'folder' | 'zip' | 'managed';
type ExportMode = 'full' | 'delta';
type Phase = 'idle' | 'previewing' | 'ready' | 'exporting' | 'done';

interface StartResult {
  count: number;
  verified: boolean;
  name: string | null;
  status: 'ok' | 'no_changes';
  withdrawn?: number;
}

interface RecoveryResult {
  action?: string;
  recovered?: boolean;
  entries?: number;
  status?: string;
  foreign?: string[];
  not_restored?: string[];
}

interface VerifyRow {
  code: string;
  name?: string;
}

interface VerifyResult {
  status: 'ok' | 'invalid';
  entries?: number;
  issues?: VerifyRow[];
  warnings?: VerifyRow[];
  issues_total?: number;
  warnings_total?: number;
  /** Geprüfter Ordner oder ZIP-Name (vom Main-Prozess ergänzt). */
  checked?: string;
}

const KIND_KEY = 'foley.export.kind';
const MODE_KEY = 'foley.export.mode';
/** Die erste Prüfung kostet je Clip zwei Programmstarts; so bleibt ein Aufruf kurz. */
const CHECK_CHUNK = 20;

const KINDS: readonly ExportKind[] = ['folder', 'zip', 'managed'];
const MODES: readonly ExportMode[] = ['full', 'delta'];

/** Text zu einem Code aus einer Tabelle; undefined bei unbekanntem Code. */
function codeText(table: 'action' | 'withdraw', code: string | undefined): string | undefined {
  const key = `export.${table}.${code ?? ''}`;
  return hasKey(key) ? t(key) : undefined;
}

// Spiegelt die Engine-Regel _ZIP_NAME_RE plus die Ablehnung fuehrender Punkte.
// So kann die UI ungueltige Namen bereits vor dem Preview-Aufruf sperren.
function zipNameIssueFor(raw: string): string | null {
  if (!raw) return t('export.zipMissing');
  if (!/\.zip$/i.test(raw)) return t('export.zipExtension');
  if (raw.startsWith('.')) return t('export.zipLeadingDot');
  const stem = raw.slice(0, -4);
  if (stem.length < 1) return t('export.zipEmptyStem');
  if (stem.length > 251) return t('export.zipTooLong');
  if (/[\\/:*?"<>|\x00-\x1f]/.test(stem)) {
    return t('export.zipForbidden');
  }
  return null;
}

function loadKind(): ExportKind {
  const raw = readLocal(KIND_KEY);
  return KINDS.find((k) => k === raw) ?? 'folder';
}

export function ExportDialog({ onClose }: { onClose(): void }): JSX.Element {
  const { studio, notify } = useStudio();
  const { state } = useStudioStore();
  const [kind, setKind] = useState<ExportKind>(loadKind);
  const [mode, setMode] = useState<ExportMode>(() => (readLocal(MODE_KEY) === 'delta' ? 'delta' : 'full'));
  const [target, setTarget] = useState<ChooseResult | null>(null);
  const [workTarget, setWorkTarget] = useState<ChooseResult | null>(null);
  const [workRemembered, setWorkRemembered] = useState(false);
  const [zipName, setZipName] = useState('export.zip');
  const [preview, setPreview] = useState<PreviewResult | null>(null);
  const [checked, setChecked] = useState(0);
  const [loadingMore, setLoadingMore] = useState(false);
  const [phase, setPhase] = useState<Phase>('idle');
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState<{ code: string; prefix?: string } | null>(null);
  const [result, setResult] = useState<StartResult | null>(null);
  const [managedAck, setManagedAck] = useState(false);
  const [recoveryPending, setRecoveryPending] = useState(false);
  const [recoveryBusy, setRecoveryBusy] = useState(false);
  const [recoveryInfo, setRecoveryInfo] = useState<string | null>(null);
  // Fuer Ordner/ZIP wird ein ausdruecklicher Abbruch erst angeboten, wenn sich
  // der Lauf nicht von selbst aufloesen liess.
  const [recoveryRollbackOffer, setRecoveryRollbackOffer] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [verified, setVerified] = useState<VerifyResult | null>(null);

  const dialogRef = useRef<HTMLDivElement | null>(null);
  const mountedRef = useRef(true);
  /** Sperrt den zweiten Klick, bevor neu gezeichnet ist. */
  const actionRef = useRef(false);
  const touchedRef = useRef(false);
  // Jede Einstellungsaenderung erhoeht die Sequenz. Antworten einer alten
  // Vorschau werden dann ignoriert und koennen die neuen Einstellungen nicht
  // als "bereit" markieren.
  const previewSeqRef = useRef(0);

  const acceptedIds = useMemo(
    () => state.candidates.filter((c) => c.decision === 'accepted').map((c) => c.candidate_id),
    [state.candidates],
  );
  const names = useMemo(() => new Map(state.candidates.map((c) => [c.candidate_id, c.name])), [state.candidates]);
  const locked = phase === 'exporting' || recoveryBusy;
  const controlsLocked = locked || verifying;

  useEffect(() => {
    mountedRef.current = true;
    dialogRef.current?.focus();
    return () => {
      mountedRef.current = false;
      previewSeqRef.current += 1;
    };
  }, []);
  useEscapeClose(true, onClose, locked);
  const close = () => {
    if (!locked) onClose();
  };

  const invalidatePreview = useCallback(() => {
    previewSeqRef.current += 1;
    setPreview(null);
    setManagedAck(false);
    setError(null);
    setVerified(null);
    setLoadingMore(false);
    // Auch eine laufende Vorschau oder eine alte Erfolgsmeldung gilt fuer die
    // geaenderten Einstellungen nicht mehr. Ein laufender Export bleibt in
    // seinem eigenen Zustand; seine Einstellungen sind waehrenddessen gesperrt.
    setPhase((prev) => (prev === 'exporting' ? prev : 'idle'));
  }, []);

  // Eine geänderte Freigabe macht die Vorschau ungültig.
  const acceptedKey = acceptedIds.join();
  const lastAccepted = useRef(acceptedKey);
  useEffect(() => {
    if (lastAccepted.current === acceptedKey) return;
    lastAccepted.current = acceptedKey;
    if (phase === 'previewing' || phase === 'ready') invalidatePreview();
  }, [acceptedKey, phase, invalidatePreview]);

  // Letztes Ziel dieses Projekts vorschlagen, solange nichts gewählt wurde.
  useEffect(() => {
    const read = studio?.exportMemory;
    if (!read) return;
    read().then(
      (memory) => {
        if (!memory?.target || touchedRef.current || !mountedRef.current) return;
        setTarget(memory.target);
        setWorkTarget(memory.work);
        const known = KINDS.find((k) => k === memory.kind);
        if (known) setKind(known);
      },
      () => undefined, // Komfort; das Ziel lässt sich wählen
    );
  }, [studio]);

  // Ob am Ziel ein unterbrochener Export wartet, prüft der Dialog selbst.
  useEffect(() => {
    setRecoveryPending(false);
    setRecoveryRollbackOffer(false);
    setRecoveryInfo(null);
    setWorkRemembered(false);
    if (!studio || !target) return undefined;
    let live = true;
    studio.call('export.status', { target_token: target.token, kind }).then(
      (raw) => {
        if (!live) return;
        const res = raw as { pending?: boolean; work_root_remembered?: boolean };
        setWorkRemembered(res?.work_root_remembered === true);
        setRecoveryPending(res?.pending === true);
      },
      (err: unknown) => {
        if (live) setError({ code: rawError(err), prefix: t('export.statusFailed') });
      },
    );
    return () => {
      live = false;
    };
  }, [studio, target, kind]);

  useEffect(() => {
    if (phase !== 'exporting') return undefined;
    setElapsed(0);
    const started = Date.now();
    const timer = window.setInterval(() => setElapsed(Math.floor((Date.now() - started) / 1000)), 1000);
    return () => window.clearInterval(timer);
  }, [phase]);

  const chooseTarget = useCallback(
    async (which: 'target' | 'work') => {
      if (!studio || actionRef.current) return;
      actionRef.current = true;
      try {
        const choice = await studio.choose('target');
        if (!choice || !mountedRef.current) return;
        touchedRef.current = true;
        if (which === 'work') setWorkTarget(choice);
        else setTarget(choice);
        invalidatePreview();
      } catch (err) {
        if (mountedRef.current) setError({ code: rawError(err) });
      } finally {
        actionRef.current = false;
      }
    },
    [studio, invalidatePreview],
  );

  const zipNameIssue = kind === 'zip' ? zipNameIssueFor(zipName) : null;
  const workReady = kind !== 'managed' || workTarget !== null || workRemembered;
  // Ein verwaltetes Ziel kann auch ohne Freigaben noch Dateien zurückziehen.
  const hasContent = acceptedIds.length > 0 || kind === 'managed';

  const previewParams = useCallback(
    (ids: string[], zip: string): Record<string, unknown> => ({
      candidate_ids: ids,
      target_token: target?.token,
      kind,
      mode,
      ...(kind === 'zip' ? { zip_name: zip } : {}),
      ...(kind === 'managed' && workTarget ? { work_token: workTarget.token } : {}),
    }),
    [target, kind, mode, workTarget],
  );

  const runPreview = useCallback(
    async (zip = zipName) => {
      if (!studio || !target || !hasContent) return;
      invalidatePreview();
      setResult(null);
      setRecoveryInfo(null);
      setChecked(0);
      setPhase('previewing');
      const seq = previewSeqRef.current;
      const current = () => seq === previewSeqRef.current;
      try {
        // Paketweise vorprüfen: die Engine merkt sich das Ergebnis je Clip, der
        // abschließende Aufruf über die ganze Auswahl ist dann schnell.
        if (acceptedIds.length > CHECK_CHUNK) {
          for (let at = 0; at < acceptedIds.length; at += CHECK_CHUNK) {
            await studio.call('export.preview', {
              ...previewParams(acceptedIds.slice(at, at + CHECK_CHUNK), zip),
              item_limit: 1,
            });
            if (!current()) return;
            setChecked(Math.min(at + CHECK_CHUNK, acceptedIds.length));
          }
        }
        const res = (await studio.call('export.preview', previewParams(acceptedIds, zip))) as PreviewResult;
        if (!current()) return;
        setPreview(res);
        setPhase('ready');
      } catch (err) {
        if (!current()) return;
        setError({ code: rawError(err), prefix: t('export.previewFailed') });
        setPhase('idle');
      }
    },
    [studio, target, hasContent, acceptedIds, zipName, previewParams, invalidatePreview],
  );

  const loadMore = useCallback(async () => {
    if (!studio || !preview || loadingMore) return;
    const seq = previewSeqRef.current;
    setLoadingMore(true);
    try {
      const next = (await studio.call('export.preview', {
        ...previewParams(acceptedIds, zipName),
        // Beide Listen teilen sich ein Fenster fester Größe.
        item_offset: Math.max(preview.items.length, preview.blocked.length),
      })) as PreviewResult;
      if (seq !== previewSeqRef.current) return;
      if (next.preview_hash !== preview.preview_hash) {
        invalidatePreview();
        setError({ code: 'STALE_PREVIEW' });
        return;
      }
      setPreview({
        ...preview,
        items: [...preview.items, ...next.items],
        blocked: [...preview.blocked, ...next.blocked],
      });
    } catch (err) {
      if (seq === previewSeqRef.current) setError({ code: rawError(err) });
    } finally {
      if (seq === previewSeqRef.current) setLoadingMore(false);
    }
  }, [studio, preview, loadingMore, previewParams, acceptedIds, zipName, invalidatePreview]);

  const runStart = useCallback(async () => {
    if (!studio || !preview || !target || actionRef.current) return;
    actionRef.current = true;
    setPhase('exporting');
    setError(null);
    setRecoveryInfo(null);
    setVerified(null);
    try {
      const res = (await studio.call('export.start', {
        ...previewParams(acceptedIds, zipName),
        preview_hash: preview.preview_hash,
        mutation_token: newMutationToken(),
      })) as StartResult;
      if (!mountedRef.current) return;
      setResult(res);
      setPhase('done');
      if (res.status === 'no_changes') {
        notify(t('export.notifyNoChanges', { count: res.count }));
      } else {
        notify(t('export.notifyDone', { name: res.name ?? target.names[0] ?? '', count: res.count }));
      }
    } catch (err) {
      if (!mountedRef.current) return;
      const code = rawCode(err);
      setPhase('ready');
      if (code === 'DELIVERY_PENDING') {
        setRecoveryPending(true);
      } else {
        if (code === 'STALE_PREVIEW' || code === 'AUTHORIZATION_STALE') invalidatePreview();
        setError({ code: rawError(err), prefix: t('export.failed') });
      }
      notify(t('export.notifyFailed', { reason: describeError(err) }), 'error', code);
    } finally {
      actionRef.current = false;
    }
  }, [studio, preview, target, acceptedIds, zipName, previewParams, invalidatePreview, notify]);

  // Eine unterbrochene Lieferung wird nur auf ausdrueckliche Entscheidung
  // abgeschlossen oder zurueckgerollt.
  const runRecovery = useCallback(
    async (action: 'finish' | 'rollback') => {
      if (!studio || !target || actionRef.current) return;
      actionRef.current = true;
      setRecoveryBusy(true);
      setError(null);
      try {
        const res = (await studio.call('export.recover', {
          target_token: target.token,
          kind,
          action,
          mutation_token: newMutationToken(),
          ...(kind === 'managed' && workTarget ? { work_token: workTarget.token } : {}),
        })) as RecoveryResult;
        if (!mountedRef.current) return;
        invalidatePreview();
        if (res.recovered || res.status === 'no_changes') {
          setRecoveryPending(false);
          setRecoveryRollbackOffer(false);
          const parts = [
            !res.recovered
              ? t('export.noPending')
              : action === 'finish'
                ? t('export.recoveryFinished', { count: res.entries ?? 0 })
                : t('export.recoveryRolledBack'),
          ];
          if (res.foreign?.length) parts.push(t('export.foreignKept', { names: res.foreign.join(', ') }));
          if (res.not_restored?.length) {
            parts.push(t('export.notRestored', { names: res.not_restored.join(', ') }));
          }
          parts.push(t('export.previewAgain'));
          setRecoveryInfo(parts.join(' '));
        } else {
          setRecoveryRollbackOffer(true);
          setError({
            code: t('export.recoveryUnresolved'),
          });
        }
      } catch (err) {
        if (!mountedRef.current) return;
        const code = rawCode(err);
        if (code === 'NO_PENDING') {
          setRecoveryPending(false);
          setRecoveryRollbackOffer(false);
          setRecoveryInfo(t('export.noPending'));
        } else if (code === 'AUTHORIZATION_STALE') {
          setRecoveryRollbackOffer(true);
          setError({
            code: t('export.recoveryStale'),
          });
        } else setError({ code: rawError(err), prefix: t('export.recoveryFailed') });
      } finally {
        actionRef.current = false;
        if (mountedRef.current) setRecoveryBusy(false);
      }
    },
    [studio, target, workTarget, kind, invalidatePreview],
  );

  const runVerify = useCallback(async () => {
    if (!studio || !target || actionRef.current) return;
    actionRef.current = true;
    setVerifying(true);
    setVerified(null);
    setError(null);
    try {
      const done = phase === 'done' && result?.status === 'ok' ? result.name : null;
      const res = (await studio.call('export.verify', {
        target_token: target.token,
        kind,
        ...(kind === 'zip' ? { zip_name: done ?? zipName } : {}),
        ...(kind === 'folder' && done ? { run_name: done } : {}),
      })) as VerifyResult;
      if (mountedRef.current) setVerified(res);
    } catch (err) {
      if (mountedRef.current) setError({ code: rawError(err), prefix: t('export.verifyFailed') });
    } finally {
      actionRef.current = false;
      if (mountedRef.current) setVerifying(false);
    }
  }, [studio, target, kind, zipName, phase, result]);

  const nameOf = (id: string | undefined): string => (id && names.get(id)) || t('export.unknownClip');
  const reasonTexts = (b: BlockedItem): string[] => {
    const reasons = b.reasons?.length ? b.reasons : [{ code: b.code ?? 'candidate_error' }];
    // "nicht angenommen" ist nur die Folge eines genaueren Grundes daneben.
    const precise = reasons.filter((r) => r.code !== 'not_accepted');
    return Array.from(
      new Set(
        (precise.length ? precise : reasons).map((r: BlockReason) => {
          if (r.code === 'name_collision') return t('export.sameName', { name: nameOf(r.other) });
          if (r.code === 'name_collision_retained') return t('export.nameRetained', { name: nameOf(r.other) });
          if (r.code === 'unacknowledged_warnings') {
            return t('export.unconfirmedWarnings', { warnings: (r.warning_ids ?? []).map(describeWarning).join('; ') });
          }
          if (r.code === 'hard_qc') return t('export.brokenAudio', { warning: describeWarning(r.warning_id ?? '') });
          return describeExportReason(r.code ?? '');
        }),
      ),
    );
  };
  const reasonCodes = (b: BlockedItem): string =>
    (b.reasons?.length ? b.reasons : [b]).map((r) => r.code).join(', ');

  const withdrawn = preview?.items.filter((it) => it.action === 'withdrawn') ?? [];
  const outgoing = preview?.items.filter((it) => it.action !== 'withdrawn') ?? [];
  const blockedTotal = preview ? (preview.blocked_total ?? preview.blocked.length) : 0;
  const hidden = preview
    ? Math.max(0, (preview.items_total ?? 0) - preview.items.length) + (blockedTotal - preview.blocked.length)
    : 0;
  const problems = preview?.problems ?? [];
  // {n} bleibt im Text stehen, damit die Zahl hervorgehoben werden kann.
  const [acceptedBefore, acceptedAfter] = t('export.accepted', { count: acceptedIds.length }).split('{n}');

  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget) close();
      }}
    >
      <div
        className="modal"
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="export-title"
        aria-busy={locked}
        tabIndex={-1}
      >
        <header className="modal__head">
          <h2 id="export-title">
            <Icon name="export" size={16} /> {t('export.title')}
          </h2>
          <button type="button" className="btn btn--icon" onClick={close} disabled={locked} aria-label={t('export.closeExport')}>
            <Icon name="close" size={14} />
          </button>
        </header>

        <div className="modal__body">
          <div className="field-row">
            <div className="field field--inline" role="group" aria-label={t('export.targetType')}>
              <span className="field__label">{t('export.targetType')}</span>
              <span className="seg">
                {KINDS.map((k) => (
                  <button
                    key={k}
                    type="button"
                    disabled={controlsLocked}
                    aria-pressed={kind === k}
                    className={`seg__btn ${kind === k ? 'is-active' : ''}`}
                    onClick={() => {
                      touchedRef.current = true;
                      setKind(k);
                      writeLocal(KIND_KEY, k);
                      invalidatePreview();
                    }}
                  >
                    {t(`export.kind.${k}`)}
                  </button>
                ))}
              </span>
            </div>
            <div className="field field--inline" role="group" aria-label={t('export.modeLabel')}>
              <span className="field__label">{t('export.modeLabel')}</span>
              <span className="seg">
                {MODES.map((m) => (
                  <button
                    key={m}
                    type="button"
                    disabled={controlsLocked}
                    aria-pressed={mode === m}
                    title={t(`export.modeHint.${m}`)}
                    className={`seg__btn ${mode === m ? 'is-active' : ''}`}
                    onClick={() => {
                      setMode(m);
                      writeLocal(MODE_KEY, m);
                      invalidatePreview();
                    }}
                  >
                    {t(`export.mode.${m}`)}
                  </button>
                ))}
              </span>
            </div>
          </div>

          <div className="field">
            <span className="field__label">{t('export.target')}</span>
            <div className="field__row">
              <span className="field__path" title={target?.names.join(', ') ?? ''}>
                {target ? target.names.join(', ') || '—' : t('export.notChosen')}
              </span>
              <button
                type="button"
                className="btn btn--sm"
                onClick={() => void chooseTarget('target')}
                disabled={controlsLocked}
              >
                <Icon name="folder" size={12} />
                {t('export.chooseTarget')}
              </button>
            </div>
          </div>

          {kind === 'zip' ? (
            <div className="field">
              <span className="field__label">{t('export.zipName')}</span>
              <div className="field__row">
                <input
                  type="text"
                  className="input"
                  value={zipName}
                  onChange={(e) => {
                    setZipName(e.target.value);
                    invalidatePreview();
                  }}
                  disabled={controlsLocked}
                  aria-label={t('export.zipName')}
                />
              </div>
              {zipName.length > 0 && zipNameIssue ? (
                <div className="inline-warn" role="note">
                  <Icon name="alert" size={12} /> <span>{zipNameIssue}</span>
                </div>
              ) : null}
            </div>
          ) : null}

          {kind === 'managed' ? (
            <div className="field">
              <span className="field__label">{t('export.workFolder')}</span>
              <div className="field__row">
                <span className="field__path" title={workTarget?.names.join(', ') ?? ''}>
                  {workTarget
                    ? workTarget.names.join(', ') || '—'
                    : workRemembered
                      ? t('export.workRemembered')
                      : t('export.notChosen')}
                </span>
                <button
                  type="button"
                  className="btn btn--sm"
                  onClick={() => void chooseTarget('work')}
                  disabled={controlsLocked}
                >
                  <Icon name="folder" size={12} />
                  {t('export.chooseWorkFolder')}
                </button>
              </div>
            </div>
          ) : null}

          {kind === 'managed' ? (
            <div className="inline-warn" role="note">
              <div>
                <span className="field__label">{t('export.managedTitle')}</span>
                <ul>
                  <li>{t('export.managedPairs')}</li>
                  <li>{t('export.managedForeign')}</li>
                  <li>{t('export.managedOld')}</li>
                  <li>{t('export.managedVolume')}</li>
                </ul>
                <label className="check">
                  <input
                    type="checkbox"
                    checked={managedAck}
                    onChange={(e) => setManagedAck(e.target.checked)}
                    disabled={phase !== 'ready' || !preview}
                  />
                  <span>{t('export.managedAck')}</span>
                </label>
              </div>
            </div>
          ) : null}

          <div className="export-summary">
            <span>
              {acceptedBefore}
              <strong>{acceptedIds.length}</strong>
              {acceptedAfter}
            </span>
            {preview ? (
              <span className="badge badge--ok" title={t('export.previewHash', { hash: preview.preview_hash })}>
                {t('export.badgeInPreview', { count: preview.count - (preview.withdrawn_count ?? 0) })}
              </span>
            ) : null}
            {blockedTotal > 0 ? <span className="badge badge--warn">{t('export.badgeBlocked', { count: blockedTotal })}</span> : null}
            {preview?.withdrawn_count ? <span className="badge">{t('export.badgeWithdrawn', { count: preview.withdrawn_count })}</span> : null}
            {preview?.unchanged_count ? <span className="badge">{t('export.badgeUnchanged', { count: preview.unchanged_count })}</span> : null}
          </div>

          {phase === 'previewing' ? (
            <div className="export-progress" role="status" data-testid="export-preview-progress">
              <span className="busybar__dot" />
              <span>
                {t('export.previewRunning')}
                {acceptedIds.length > CHECK_CHUNK
                  ? ` ${t('export.previewChecked', { checked, total: acceptedIds.length })}`
                  : ''}
              </span>
              <button type="button" className="btn btn--sm" onClick={invalidatePreview}>
                {t('export.cancelPreview')}
              </button>
            </div>
          ) : null}
          {phase === 'exporting' ? (
            <div className="export-progress" role="status" data-testid="export-progress">
              <span className="busybar__dot" />
              <span>{t('export.running', { elapsed })}</span>
            </div>
          ) : null}

          {phase === 'ready' && preview ? (
            <div className="preview-list" role="region" aria-label={t('export.previewRegion')}>
              {preview.blocked.length > 0 ? (
                <div className="preview-list__blocked" role="list" aria-label={t('export.blockedList')}>
                  <div className="preview-list__group">{t('export.notExported')}</div>
                  {preview.blocked.map((b, idx) => (
                    <div
                      key={`${b.candidate_id}-${idx}`}
                      className="preview-list__row preview-list__row--wrap"
                      role="listitem"
                      title={reasonCodes(b)}
                      data-code={reasonCodes(b)}
                    >
                      <Icon name="alert" size={12} />
                      <span>
                        <strong>{nameOf(b.candidate_id)}</strong>: {reasonTexts(b).join(' ')}
                      </span>
                    </div>
                  ))}
                </div>
              ) : null}
              {withdrawn.length > 0 ? (
                <div role="list" aria-label={t('export.removedList')}>
                  <div className="preview-list__group">
                    {t('export.removedHeading')}
                  </div>
                  {withdrawn.map((it, idx) => (
                    <div key={it.candidate_id ?? idx} className="preview-list__row" role="listitem">
                      <Icon name="x" size={10} />
                      <span>{it.name}</span>
                      <small>{codeText('withdraw', it.reason) ?? ''}</small>
                    </div>
                  ))}
                </div>
              ) : null}
              {outgoing.map((it, idx) => (
                <div key={it.candidate_id ?? idx} className="preview-list__row">
                  <Icon name="dot" size={10} />
                  <span>{it.name ?? nameOf(it.candidate_id)}</span>
                  <small>
                    {[
                      it.action === 'renamed' && it.before?.audio_path
                        ? t('export.previousPath', { path: it.before.audio_path })
                        : codeText('action', it.action),
                      it.before?.state === 'partial' ? t('export.partial') : null,
                      it.recipe_replay === 'other_build' ? t('export.otherBuild') : null,
                    ]
                      .filter(Boolean)
                      .join(' · ')}
                  </small>
                </div>
              ))}
              {preview.items.length === 0 && preview.blocked.length === 0 ? (
                <div className="preview-list__row">
                  <span>{t('export.nothingToExport')}</span>
                </div>
              ) : null}
              {hidden > 0 ? (
                <div className="preview-list__row">
                  <button
                    type="button"
                    className="btn btn--sm"
                    onClick={() => void loadMore()}
                    disabled={loadingMore}
                    data-testid="export-more"
                  >
                    {loadingMore ? t('export.loading') : t('export.showMore', { count: hidden })}
                  </button>
                </div>
              ) : null}
            </div>
          ) : null}

          {problems.map((p) => (
            <div key={p.code} className="inline-warn" role="alert" title={p.code} data-code={p.code}>
              <Icon name="alert" size={14} />
              <div>
                <span>{describeError(p.code)}</span>
                {p.suggestion ? (
                  <button
                    type="button"
                    className="btn btn--sm"
                    onClick={() => {
                      setZipName(p.suggestion!);
                      void runPreview(p.suggestion!);
                    }}
                    disabled={controlsLocked}
                    data-testid="export-use-suggestion"
                  >
                    {t('export.useSuggestion', { name: p.suggestion })}
                  </button>
                ) : null}
              </div>
            </div>
          ))}

          {error ? <InlineError error={error.code} {...(error.prefix ? { prefix: error.prefix } : {})} /> : null}

          {recoveryPending ? (
            <div className="inline-warn" role="note" data-testid="export-recovery">
              <div>
                <span className="field__label">{t('export.interrupted')}</span>
                <p>
                  {kind === 'managed'
                    ? t('export.interruptedManaged')
                    : t('export.interruptedPlain')}
                </p>
                <div className="export-buttons">
                  <button
                    type="button"
                    className="btn btn--sm"
                    onClick={() => void runRecovery('finish')}
                    disabled={controlsLocked}
                  >
                    <Icon name="check" size={12} />{' '}
                    {kind === 'managed' ? t('export.finishInterrupted') : t('export.resolveInterrupted')}
                  </button>
                  {kind === 'managed' || recoveryRollbackOffer ? (
                    <button
                      type="button"
                      className="btn btn--sm"
                      onClick={() => void runRecovery('rollback')}
                      disabled={controlsLocked}
                    >
                      <Icon name="refresh" size={12} />{' '}
                      {kind === 'managed' ? t('export.rollbackInterrupted') : t('export.discardInterrupted')}
                    </button>
                  ) : null}
                </div>
              </div>
            </div>
          ) : null}

          {recoveryInfo ? (
            <div className="inline-success" role="status">
              <Icon name="check" size={14} />
              <span>{recoveryInfo}</span>
            </div>
          ) : null}

          {phase === 'done' && result ? (
            <div className="inline-success" role="status">
              <Icon name="check" size={14} />
              <span>
                {result.status === 'no_changes'
                  ? t('export.resultNoChanges', { count: result.count })
                  : [
                      t('export.resultDone', { name: result.name ?? target?.names[0] ?? '', count: result.count }),
                      result.withdrawn ? t('export.resultWithdrawn', { count: result.withdrawn }) : null,
                      result.verified ? t('export.resultVerified') : t('export.resultNotVerified'),
                    ]
                      .filter(Boolean)
                      .join(' · ')}
              </span>
            </div>
          ) : null}

          {verified ? <VerifyReport report={verified} /> : null}
        </div>

        <footer className="modal__foot">
          <button type="button" className="btn btn--ghost" onClick={close} disabled={locked}>
            {t('export.close')}
          </button>
          <button
            type="button"
            className="btn"
            onClick={() => void runVerify()}
            disabled={!target || controlsLocked || phase === 'previewing' || zipNameIssue !== null}
            title={t('export.verifyHint')}
            data-testid="export-verify"
          >
            {verifying ? t('export.verifying') : t('export.verify')}
          </button>
          <button
            type="button"
            className="btn"
            onClick={() => void runPreview()}
            disabled={
              !target ||
              !workReady ||
              !hasContent ||
              zipNameIssue !== null ||
              recoveryPending ||
              phase === 'previewing' ||
              controlsLocked
            }
          >
            {t('export.preview')}
          </button>
          <button
            type="button"
            className="btn btn--accent"
            onClick={() => void runStart()}
            disabled={
              phase !== 'ready' ||
              !preview ||
              problems.length > 0 ||
              recoveryPending ||
              (kind === 'managed' && !managedAck) ||
              controlsLocked
            }
            data-testid="confirm-export"
          >
            {phase === 'exporting' ? t('export.exporting') : t('export.confirm')}
          </button>
        </footer>
      </div>
    </div>
  );
}

function VerifyReport({ report }: { report: VerifyResult }): JSX.Element {
  const issues = report.issues ?? [];
  const warnings = report.warnings ?? [];
  const issueTotal = report.issues_total ?? issues.length;
  const warningTotal = report.warnings_total ?? warnings.length;
  const ok = report.status === 'ok';
  const rows = (list: VerifyRow[], total: number) => (
    <ul>
      {list.slice(0, 20).map((row, i) => (
        <li key={`${row.code}-${row.name}-${i}`} title={row.code}>
          {row.name ? `${row.name}: ` : ''}
          {describeExportReason(row.code)}
        </li>
      ))}
      {total > Math.min(20, list.length) ? <li>{t('export.moreRows', { count: total - Math.min(20, list.length) })}</li> : null}
    </ul>
  );
  return (
    <div className={ok ? 'inline-success' : 'inline-error'} role="status" data-testid="export-verify-result">
      <Icon name={ok ? 'check' : 'alert'} size={14} />
      <div className="export-report">
        <strong>
          {report.checked ? `${report.checked}: ` : ''}
          {ok
            ? t('export.allOk', { count: report.entries ?? 0 })
            : t('export.problemsFound', { count: issueTotal })}
        </strong>
        {issues.length ? rows(issues, issueTotal) : null}
        {warnings.length ? (
          <>
            <span>{t('export.extraFiles', { count: warningTotal })}</span>
            {rows(warnings, warningTotal)}
          </>
        ) : null}
      </div>
    </div>
  );
}
