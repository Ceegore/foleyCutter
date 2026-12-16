import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useStudio } from '../state/StudioProvider';
import { useStudioStore } from '../state/StudioStore';
import { Icon } from '../components/Icon';

interface PreviewChoice {
  token: string;
  names: string[];
}

interface PreviewItem {
  candidate_id?: string;
  name?: string;
  [k: string]: unknown;
}

interface PreviewResult {
  preview_hash: string;
  count: number;
  items: PreviewItem[];
  blocked: BlockedItem[];
  target_token?: string;
  would_create?: string | null;
  unchanged_count?: number;
  eligible_count?: number;
  selected_count?: number;
}

interface BlockedItem {
  candidate_id?: string;
  code?: string;
  reasons?: Array<{ code?: string; name?: string }>;
  [k: string]: unknown;
}

type ExportKind = 'folder' | 'zip' | 'managed';

interface StartResult {
  run_id: string | null;
  count: number;
  verified: boolean;
  name: string | null;
  status: 'ok' | 'no_changes';
}

interface RecoveryResult {
  run_id?: string | null;
  kind?: string;
  target?: string;
  action?: string;
  recovered?: boolean;
  entries?: number;
  status?: string;
}

interface RecoveryStatus {
  kind?: string;
  pending?: boolean;
  run_id?: string | null;
  state?: string | null;
}

const EXPORT_VARIANTS_MAX = 500;

async function newMutationToken(): Promise<string> {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

function rpcErrorCode(err: unknown): string {
  if (err && typeof err === 'object' && 'code' in err) {
    const code = (err as {code?: unknown}).code;
    if (typeof code === 'string' && code) return code;
  }
  return err instanceof Error ? err.message : String(err);
}

// Spiegelt die Engine-Regel _ZIP_NAME_RE plus die Ablehnung fuehrender Punkte.
// So kann die UI ungueltige Namen bereits vor dem Preview-Aufruf sperren.
function zipNameIssueFor(raw: string): string | null {
  if (!raw) return 'ZIP-Dateiname fehlt.';
  if (!/\.zip$/i.test(raw)) return 'ZIP-Dateiname muss auf .zip enden.';
  if (raw.startsWith('.')) return 'ZIP-Dateiname darf nicht mit einem Punkt beginnen.';
  const stem = raw.slice(0, -4);
  if (stem.length < 1) return 'ZIP-Dateiname braucht mindestens ein Zeichen vor .zip.';
  if (stem.length > 251) return 'ZIP-Dateiname darf vor .zip höchstens 251 Zeichen lang sein.';
  if (/[\\/:*?"<>|\x00-\x1f]/.test(stem)) {
    return 'ZIP-Dateiname enthält verbotene Zeichen (\\ / : * ? " < > | oder Steuerzeichen).';
  }
  return null;
}

export function ExportDialog({ onClose }: { onClose(): void }): JSX.Element {
  const { studio, notify } = useStudio();
  const { state } = useStudioStore();
  const [kind, setKind] = useState<ExportKind>('folder');
  const [mode, setMode] = useState<'full' | 'delta'>('full');
  const [target, setTarget] = useState<PreviewChoice | null>(null);
  const [workTarget, setWorkTarget] = useState<PreviewChoice | null>(null);
  const [zipName, setZipName] = useState('export.zip');
  const [preview, setPreview] = useState<PreviewResult | null>(null);
  const [phase, setPhase] = useState<'idle' | 'previewing' | 'ready' | 'exporting' | 'done'>('idle');
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<StartResult | null>(null);
  const [managedAck, setManagedAck] = useState(false);
  const [recoveryPending, setRecoveryPending] = useState(false);
  const [recoveryBusy, setRecoveryBusy] = useState(false);
  const [recoveryInfo, setRecoveryInfo] = useState<string | null>(null);
  // Nach AUTHORIZATION_STALE kann ein gueltiges Staging nicht automatisch
  // veroeffentlicht werden; dann wird fuer Ordner/ZIP ein ausdruecklicher
  // Abbruch angeboten (die Engine liefert dafuer hint=rollback).
  const [recoveryRollbackOffer, setRecoveryRollbackOffer] = useState(false);
  const [statusBusy, setStatusBusy] = useState(false);
  const dialogRef = useRef<HTMLDivElement | null>(null);
  // Jede Einstellungsaenderung erhoeht die Sequenz. Antworten einer alten
  // Vorschau werden dann ignoriert und koennen die neuen Einstellungen nicht
  // als "bereit" markieren.
  const previewSeqRef = useRef(0);

  const acceptedIds = useMemo(
    () => state.candidates.filter((c) => c.decision === 'accepted').map((c) => c.candidate_id),
    [state.candidates],
  );
  const acceptedOverLimit = acceptedIds.length > EXPORT_VARIANTS_MAX;
  const controlsLocked = phase === 'exporting' || recoveryBusy || statusBusy;

  useEffect(() => {
    dialogRef.current?.focus();
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') {
        ev.preventDefault();
        onClose();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const invalidatePreview = useCallback(() => {
    previewSeqRef.current += 1;
    setPreview(null);
    setManagedAck(false);
    setError(null);
    setRecoveryPending(false);
    setRecoveryRollbackOffer(false);
    setRecoveryInfo(null);
    // Auch eine laufende Vorschau oder eine alte Erfolgsmeldung gilt fuer die
    // geaenderten Einstellungen nicht mehr. Ein laufender Export bleibt in
    // seinem eigenen Zustand; seine Einstellungen sind waehrenddessen gesperrt.
    setPhase((prev) => (prev === 'exporting' ? prev : 'idle'));
  }, []);

  const chooseTarget = useCallback(async (which: 'target' | 'work' = 'target') => {
    if (!studio) return;
    try {
      const choice = await studio.choose('target');
      if (!choice) return;
      if (which === 'work') setWorkTarget(choice);
      else setTarget(choice);
      invalidatePreview();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Zielauswahl fehlgeschlagen');
    }
  }, [studio, invalidatePreview]);

  const zipNameIssue = zipNameIssueFor(zipName);
  const zipNameValid = zipNameIssue === null;

  const managedReady = kind !== 'managed' || (target !== null && workTarget !== null);

  const runPreview = useCallback(async () => {
    if (!studio || !target) return;
    if (!acceptedIds.length) {
      setError('Keine akzeptierten Varianten ausgewählt.');
      return;
    }
    if (acceptedOverLimit) {
      setError(`Zu viele akzeptierte Varianten (${acceptedIds.length}). Maximal ${EXPORT_VARIANTS_MAX} pro Export.`);
      return;
    }
    if (kind === 'managed' && !workTarget) {
      setError('Arbeitsverzeichnis für verwaltetes Ziel fehlt.');
      return;
    }
    if (kind === 'zip' && !zipNameValid) {
      setError('Ungültiger ZIP-Dateiname.');
      return;
    }
    setError(null);
    setManagedAck(false);
    setRecoveryInfo(null);
    setPhase('previewing');
    const seq = previewSeqRef.current + 1;
    previewSeqRef.current = seq;
    try {
      const params: Record<string, unknown> = {
        candidate_ids: acceptedIds,
        target_token: target.token,
        kind,
        mode,
      };
      if (kind === 'zip') params.zip_name = zipName;
      if (kind === 'managed' && workTarget) params.work_token = workTarget.token;
      const res = (await studio.call('export.preview', params)) as PreviewResult;
      if (seq !== previewSeqRef.current) return;
      setPreview(res);
      setPhase('ready');
    } catch (err) {
      if (seq !== previewSeqRef.current) return;
      const msg = err instanceof Error ? err.message : 'Vorschau fehlgeschlagen';
      setError(msg);
      setPhase('idle');
    }
  }, [studio, target, workTarget, acceptedIds, acceptedOverLimit, kind, mode, zipName, zipNameValid]);

  const runStart = useCallback(async () => {
    if (!studio || !preview || !target) return;
    if (kind === 'managed' && !managedAck) {
      setError('Bitte die Warnhinweise zum verwalteten Ziel bestätigen.');
      return;
    }
    setPhase('exporting');
    setError(null);
    setRecoveryInfo(null);
    try {
      const mutation_token = await newMutationToken();
      const params: Record<string, unknown> = {
        candidate_ids: acceptedIds,
        target_token: target.token,
        kind,
        mode,
        preview_hash: preview.preview_hash,
        mutation_token,
      };
      if (kind === 'zip') params.zip_name = zipName;
      if (kind === 'managed' && workTarget) params.work_token = workTarget.token;
      const res = (await studio.call('export.start', params)) as StartResult;
      setResult(res);
      setRecoveryPending(false);
      setPhase('done');
      if (res.status === 'no_changes') {
        notify(`Export: keine Änderungen (${res.count} Datei(en))`);
      } else {
        notify(`Export abgeschlossen: ${res.name ?? '—'} (${res.count} Datei(en))`);
      }
    } catch (err) {
      const code = rpcErrorCode(err);
      const msg = err instanceof Error ? err.message : 'Export fehlgeschlagen';
      const pending = code === 'DELIVERY_PENDING';
      setRecoveryPending(pending);
      const display = pending
        ? (kind === 'managed'
            ? 'Für dieses Ziel besteht ein unterbrochener Export. Schließe ihn ab oder rolle ihn zurück.'
            : 'Für dieses Ziel besteht ein unterbrochener Export. Löse ihn auf; die Anwendung prüft den Zustand und schließt den Lauf ab, wenn die Freigabe noch gilt.')
        : msg;
      setError(display);
      setPhase('ready');
      notify(`Export fehlgeschlagen: ${display}`, 'error');
    }
  }, [studio, preview, target, workTarget, acceptedIds, kind, mode, notify, zipName, managedAck]);

  // Eine unterbrochene Lieferung wird nur auf ausdrueckliche Entscheidung
  // abgeschlossen oder zurueckgerollt. Das Ziel und (bei verwalteten Zielen)
  // das Arbeitsverzeichnis muessen dieselben wie beim unterbrochenen Lauf sein.
  const runRecovery = useCallback(async (action: 'finish' | 'rollback') => {
    if (!studio || !target || recoveryBusy) return;
    if (kind === 'managed' && !workTarget) {
      setError('Arbeitsverzeichnis für verwaltetes Ziel fehlt.');
      return;
    }
    setRecoveryBusy(true);
    setError(null);
    try {
      const mutation_token = await newMutationToken();
      const params: Record<string, unknown> = {
        target_token: target.token,
        kind,
        action,
        mutation_token,
      };
      if (kind === 'managed' && workTarget) params.work_token = workTarget.token;
      const res = (await studio.call('export.recover', params)) as RecoveryResult;
      invalidatePreview();
      setRecoveryPending(false);
      if (res.status === 'invalid') {
        setRecoveryPending(true);
        setError('Der unterbrochene Export konnte nicht automatisch aufgelöst werden. Es wurde nichts verändert; prüfe die Dateien im Ziel und im Arbeitsverzeichnis.');
      } else if (res.recovered && res.action === 'finish') {
        const entries = res.entries ?? 0;
        setRecoveryInfo(`Unterbrochener Export abgeschlossen (${entries} ${entries === 1 ? 'Eintrag' : 'Einträge'}). Für einen weiteren Export die Vorschau erneuern.`);
      } else if (res.recovered && res.action === 'rollback') {
        setRecoveryInfo('Unterbrochener Export zurückgerollt. Für einen weiteren Export die Vorschau erneuern.');
      } else if (res.status === 'no_changes') {
        setRecoveryInfo('Kein unterbrochener Export mehr vorhanden. Für einen weiteren Export die Vorschau erneuern.');
      } else {
        setRecoveryPending(true);
        setError('Der unterbrochene Export wurde nicht aufgelöst. Es wurde nichts verändert.');
      }
    } catch (err) {
      const code = rpcErrorCode(err);
      if (code === 'AUTHORIZATION_STALE') {
        const stale = kind === 'managed'
          ? 'Die Freigabe hat sich seit dem unterbrochenen Export geändert. Der Lauf wird nicht abgeschlossen. Rolle ihn zurück oder stelle die Freigabe wieder her und versuche es erneut.'
          : 'Die Freigabe hat sich seit dem unterbrochenen Export geändert. Der Lauf wird nicht veröffentlicht. Du kannst ihn verwerfen oder die Freigabe wiederherstellen und erneut auflösen.';
        setError(stale);
        setRecoveryPending(true);
        if (kind !== 'managed') setRecoveryRollbackOffer(true);
        notify(`Wiederherstellung fehlgeschlagen: ${stale}`, 'error');
      } else {
        const msg = err instanceof Error ? err.message : 'Wiederherstellung fehlgeschlagen';
        setError(`Wiederherstellung fehlgeschlagen: ${msg}`);
        notify(`Wiederherstellung fehlgeschlagen: ${msg}`, 'error');
      }
    } finally {
      setRecoveryBusy(false);
    }
  }, [studio, target, workTarget, kind, recoveryBusy, invalidatePreview, notify]);

  // Lesende Pruefung, ob fuer Ziel/Zieltyp ein unterbrochener Export vorliegt.
  // Sie braucht keine akzeptierten Varianten und ersetzt deshalb den bisherigen
  // Einstieg ueber einen erneuten Export-Start, wenn keine Variante mehr
  // akzeptiert ist.
  const inspectRecovery = useCallback(async () => {
    if (!studio || !target || statusBusy || recoveryBusy) return;
    if (phase === 'previewing' || phase === 'exporting') return;
    if (kind === 'managed' && !workTarget) {
      setError('Arbeitsverzeichnis für verwaltetes Ziel fehlt.');
      return;
    }
    setStatusBusy(true);
    setError(null);
    setRecoveryPending(false);
    setRecoveryRollbackOffer(false);
    setRecoveryInfo(null);
    try {
      const params: Record<string, unknown> = { target_token: target.token, kind };
      if (kind === 'managed' && workTarget) params.work_token = workTarget.token;
      const res = (await studio.call('export.status', params)) as RecoveryStatus;
      if (res.pending) {
        // Ein Pending-Befund macht eine bisherige Vorschau ungueltig.
        invalidatePreview();
        setRecoveryPending(true);
        notify('Unterbrochener Export gefunden.');
      } else {
        notify('Kein unterbrochener Export für dieses Ziel gefunden.');
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Statusprüfung fehlgeschlagen';
      setError(`Statusprüfung fehlgeschlagen: ${msg}`);
      notify(`Statusprüfung fehlgeschlagen: ${msg}`, 'error');
    } finally {
      setStatusBusy(false);
    }
  }, [studio, target, workTarget, kind, statusBusy, recoveryBusy, phase,
      invalidatePreview, notify]);

  return (
    <div className="modal-backdrop" role="presentation" onClick={(e) => {
      if (e.target === e.currentTarget) onClose();
    }}>
      <div
        className="modal"
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="export-title"
        tabIndex={-1}
      >
        <header className="modal__head">
          <h2 id="export-title">
            <Icon name="export" size={16} /> Export
          </h2>
          <button type="button" className="btn btn--icon" onClick={onClose} aria-label="Export schließen">
            <Icon name="close" size={14} />
          </button>
        </header>

        <div className="modal__body">
          <div className="field-row">
            <label className="field field--inline">
              <span className="field__label">Zieltyp</span>
              <span className="seg">
                <button
                  type="button"
                  disabled={controlsLocked}
                  className={`seg__btn ${kind === 'folder' ? 'is-active' : ''}`}
                  onClick={() => {
                    setKind('folder');
                    invalidatePreview();
                  }}
                >
                  Ordner
                </button>
                <button
                  type="button"
                  disabled={controlsLocked}
                  className={`seg__btn ${kind === 'zip' ? 'is-active' : ''}`}
                  onClick={() => {
                    setKind('zip');
                    invalidatePreview();
                  }}
                >
                  ZIP
                </button>
                <button
                  type="button"
                  disabled={controlsLocked}
                  className={`seg__btn ${kind === 'managed' ? 'is-active' : ''}`}
                  onClick={() => {
                    setKind('managed');
                    invalidatePreview();
                  }}
                >
                  Verwaltet
                </button>
              </span>
            </label>
            <label className="field field--inline">
              <span className="field__label">Modus</span>
              <span className="seg">
                <button
                  type="button"
                  disabled={controlsLocked}
                  className={`seg__btn ${mode === 'full' ? 'is-active' : ''}`}
                  onClick={() => {
                    setMode('full');
                    invalidatePreview();
                  }}
                >
                  Voll
                </button>
                <button
                  type="button"
                  disabled={controlsLocked}
                  className={`seg__btn ${mode === 'delta' ? 'is-active' : ''}`}
                  onClick={() => {
                    setMode('delta');
                    invalidatePreview();
                  }}
                >
                  Delta
                </button>
              </span>
            </label>
          </div>

          <div className="field">
            <span className="field__label">Ziel</span>
            <div className="field__row">
              <span className="field__path" title={target?.names.join(', ') ?? ''}>
                {target ? target.names.join(', ') || '—' : 'Noch nicht gewählt'}
              </span>
              <button type="button" className="btn btn--sm" onClick={() => void chooseTarget('target')} disabled={controlsLocked}>
                <Icon name="folder" size={12} />
                Ziel wählen
              </button>
            </div>
          </div>

          {kind === 'zip' ? (
            <div className="field">
              <span className="field__label">ZIP-Dateiname</span>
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
                  aria-label="ZIP-Dateiname"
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
              <span className="field__label">Arbeitsverzeichnis</span>
              <div className="field__row">
                <span className="field__path" title={workTarget?.names.join(', ') ?? ''}>
                  {workTarget ? workTarget.names.join(', ') || '—' : 'Noch nicht gewählt'}
                </span>
                <button type="button" className="btn btn--sm" onClick={() => void chooseTarget('work')} disabled={controlsLocked}>
                  <Icon name="folder" size={12} />
                  Arbeitsverzeichnis wählen
                </button>
              </div>
            </div>
          ) : null}

          {kind === 'managed' ? (
            <div className="inline-warn" role="note">
              <span className="field__label">Hinweise zum verwalteten Ziel</span>
              <ul>
                <li>Das Ziel enthält nur freigegebene Sound-/Sidecar-Paare und ein Manifest.</li>
                <li>Fremde Dateien werden weder übernommen noch überschrieben.</li>
                <li>Frühere Fassungen werden in das private Arbeitsverzeichnis verschoben (kein Überschreiben).</li>
                <li>Arbeitsverzeichnis muss auf demselben Volume liegen und getrennt vom Ziel sein.</li>
              </ul>
              <label className="check">
                <input
                  type="checkbox"
                  checked={managedAck}
                  onChange={(e) => setManagedAck(e.target.checked)}
                  disabled={phase !== 'ready' || !preview}
                />
                <span>Hinweise verstanden und bestätigt</span>
              </label>
            </div>
          ) : null}

          <div className="export-summary">
            <span>
              <strong>{acceptedIds.length}</strong> akzeptierte Variante(n) für Export
              {acceptedOverLimit ? ` · Limit ${EXPORT_VARIANTS_MAX}` : ''}
            </span>
            {preview ? (
              <span className="badge badge--ok">{preview.count} in Vorschau</span>
            ) : null}
            {preview && preview.blocked.length > 0 ? (
              <span className="badge badge--warn">{preview.blocked.length} blockiert</span>
            ) : null}
            {preview && typeof preview.unchanged_count === 'number' && kind === 'managed' ? (
              <span className="badge">{preview.unchanged_count} unverändert</span>
            ) : null}
          </div>

          {phase === 'ready' && preview ? (
            <div className="preview-list" role="region" aria-label="Export-Vorschau">
              {preview.items.slice(0, 12).map((it, idx) => (
                <div key={it.candidate_id ?? idx} className="preview-list__row">
                  <Icon name="dot" size={10} />
                  <span>{it.name ?? it.candidate_id ?? `#${idx + 1}`}</span>
                </div>
              ))}
              {preview.items.length > 12 ? (
                <div className="preview-list__row">
                  <span>… und {preview.items.length - 12} weitere</span>
                </div>
              ) : null}
              {preview.blocked.length > 0 ? (
                <div className="preview-list__blocked" role="list" aria-label="Blockierte Einträge">
                  {preview.blocked.slice(0, 12).map((b, idx) => (
                    <div key={b.candidate_id ?? idx} className="preview-list__row">
                      <Icon name="alert" size={12} />
                      <span>
                        {b.candidate_id ?? `#${idx + 1}`}
                        {b.code ? ` · ${b.code}` : ''}
                        {Array.isArray(b.reasons) && b.reasons.length > 0
                          ? ` · ${b.reasons.map((r) => r.code ?? '').filter(Boolean).join(', ')}`
                          : ''}
                      </span>
                    </div>
                  ))}
                </div>
              ) : null}
              <div className="preview-list__hash">Hash {preview.preview_hash.slice(0, 12)}…</div>
            </div>
          ) : null}

          {acceptedOverLimit ? (
            <div className="inline-warn" role="note">
              Der Exportdialog verarbeitet höchstens {EXPORT_VARIANTS_MAX} akzeptierte Varianten
              pro Lauf. Bitte die Freigabeliste zuerst eingrenzen.
            </div>
          ) : null}
          {error ? (
            <div className="inline-error" role="alert">
              <Icon name="alert" size={14} />
              <span>{error}</span>
            </div>
          ) : null}

          {recoveryPending ? (
            <div className="inline-warn" role="note">
              <span className="field__label">Unterbrochener Export</span>
              {kind === 'managed' ? (
                <>
                  <p>
                    Für dieses Ziel besteht ein unterbrochener Export. <strong>Abschließen</strong> übernimmt
                    einen gültigen veröffentlichten Stand, <strong>Zurückrollen</strong> verwirft den
                    unterbrochenen Lauf. Danach ist eine neue Vorschau nötig. Ziel und Arbeitsverzeichnis
                    müssen mit dem unterbrochenen Lauf übereinstimmen.
                  </p>
                  <div className="field__row">
                    <button
                      type="button"
                      className="btn btn--sm"
                      onClick={() => void runRecovery('finish')}
                      disabled={recoveryBusy}
                    >
                      <Icon name="check" size={12} /> Unterbrochenen Export abschließen
                    </button>
                    <button
                      type="button"
                      className="btn btn--sm"
                      onClick={() => void runRecovery('rollback')}
                      disabled={recoveryBusy}
                    >
                      <Icon name="refresh" size={12} /> Unterbrochenen Export zurückrollen
                    </button>
                  </div>
                </>
              ) : (
                <>
                  <p>
                    Für dieses Ziel besteht ein unterbrochener Export. Die Anwendung prüft den tatsächlichen
                    Zustand: Sie übernimmt einen gültigen veröffentlichten Stand, veröffentlicht ein
                    vollständig vorbereitetes Staging, wenn die ursprüngliche Freigabe noch gilt, oder
                    verwirft einen Lauf ohne nutzbares Staging. Danach ist eine neue Vorschau nötig.
                  </p>
                  <div className="field__row">
                    <button
                      type="button"
                      className="btn btn--sm"
                      onClick={() => void runRecovery('finish')}
                      disabled={recoveryBusy}
                    >
                      <Icon name="check" size={12} /> Unterbrochenen Export auflösen
                    </button>
                    {recoveryRollbackOffer ? (
                      <button
                        type="button"
                        className="btn btn--sm"
                        onClick={() => void runRecovery('rollback')}
                        disabled={recoveryBusy}
                      >
                        <Icon name="refresh" size={12} /> Unterbrochenen Export verwerfen
                      </button>
                    ) : null}
                  </div>
                </>
              )}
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
                  ? `Export: keine Änderungen · ${result.count} Datei(en)`
                  : `Export fertig: ${result.name ?? '—'} · ${result.count} Datei(en) · ${
                      result.verified ? 'verifiziert' : 'nicht verifiziert'
                    }`}
              </span>
            </div>
          ) : null}
        </div>

        <footer className="modal__foot">
          <button type="button" className="btn btn--ghost" onClick={onClose}>
            Schließen
          </button>
          <button
            type="button"
            className="btn"
            onClick={() => void inspectRecovery()}
            disabled={
              !target || !managedReady || phase === 'previewing'
              || phase === 'exporting' || recoveryBusy || statusBusy
            }
            title="Unterbrochenen Export für das gewählte Ziel prüfen"
            data-testid="inspect-recovery"
          >
            Unterbrochenen Export prüfen
          </button>
          <button
            type="button"
            className="btn"
            onClick={() => void runPreview()}
            disabled={
              !target || !managedReady || !acceptedIds.length || acceptedOverLimit
              || (kind === 'zip' && !zipNameValid)
              || phase === 'previewing' || phase === 'exporting' || recoveryBusy || statusBusy
            }
          >
            Vorschau
          </button>
          <button
            type="button"
            className="btn btn--accent"
            onClick={() => void runStart()}
            disabled={phase !== 'ready' || !preview || (kind === 'managed' && !managedAck) || recoveryBusy || statusBusy}
            data-testid="confirm-export"
          >
            Export bestätigen
          </button>
        </footer>
      </div>
    </div>
  );
}
