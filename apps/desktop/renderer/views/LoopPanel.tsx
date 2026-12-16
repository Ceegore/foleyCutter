import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useEscapeClose } from '../state/useEscapeClose';
import { readStudio, RpcError } from '../state/studio-api';
import { useStudioStore } from '../state/StudioStore';
import { Icon } from '../components/Icon';
import './loop.css';

interface LoopProposeResult {
  artifact_id: string;
  rate: number;
  channels: number;
  candidate: {
    start_frame: number;
    end_frame_exclusive: number;
    window_rms?: number;
    window_spectral_variance?: number;
    total_rms?: number;
  };
  crossfade: {
    crossfade_frames: number;
    input_frames: number;
    output_frames: number;
  };
  seam: {
    wrap_jump_peak: number;
    wrap_slope_change_peak: number;
    internal_step_peak: number;
  };
  final: {
    peak: number;
    rms: number;
  };
  warnings: string[];
  semantic: 'not_checked';
  review: 'unreviewed';
}

interface LoopRenderResult {
  candidate_id: string;
  revision_id: string;
  state_version: number;
  assignment_id: string;
  track_id: string;
  start_frame: number;
  end_frame_exclusive: number;
  frames: number;
  rate: number;
  name: string;
  decision: 'unreviewed' | 'accepted' | 'rejected';
  warnings: string[];
  artifact_id: string;
}

const MAX_CROSSFADE_FRAMES = 2880000;
const MIN_CROSSFADE_FRAMES = 2;

function errText(err: unknown): string {
  if (err instanceof RpcError) return err.message;
  if (err instanceof Error) return err.message;
  return 'Unbekannter Fehler';
}

async function newMutationToken(): Promise<string> {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

function fmtSec(frames: number, rate: number): string {
  if (!rate || rate <= 0) return '—';
  return `${(frames / rate).toFixed(3)} s`;
}

function fmtInt(value: number): string {
  return value.toLocaleString('de-DE');
}

export default function LoopPanel(): JSX.Element {
  const { state, loadCandidates, selectCandidate, setSelection } = useStudioStore();
  const studio = useMemo(() => readStudio(), []);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [proposal, setProposal] = useState<LoopProposeResult | null>(null);
  const [startFrame, setStartFrame] = useState(0);
  const [endFrame, setEndFrame] = useState(1);
  const [crossfade, setCrossfade] = useState(0);
  const [baseName, setBaseName] = useState('');
  const [prefix, setPrefix] = useState('');
  const [renderResult, setRenderResult] = useState<LoopRenderResult | null>(null);
  const mountedRef = useRef(true);

  const activeItem = useMemo(
    () => state.items.find((i) => i.assignment_id === state.selectedAssignmentId) ?? null,
    [state.items, state.selectedAssignmentId],
  );

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  // Ausgangswerte fuer Crossfade: sinnvoller Default ~25 ms bei aktueller Rate,
  // aber in jedem Fall 0 (Original) falls keine Rate bekannt.
  const defaultCrossfade = useMemo(() => {
    if (!activeItem || activeItem.rate <= 0) return 0;
    const guess = Math.round(activeItem.rate * 0.025);
    return Math.max(MIN_CROSSFADE_FRAMES, guess);
  }, [activeItem]);

  const close = useCallback(() => {
    if (busy) return;
    setOpen(false);
    setError(null);
  }, [busy]);

  useEscapeClose(open, close, busy);

  const openPanel = useCallback(() => {
    if (!activeItem) return;
    setOpen(true);
    setError(null);
    setProposal(null);
    setRenderResult(null);
    setStartFrame(0);
    setEndFrame(activeItem.frames > 0 ? activeItem.frames : 1);
    setCrossfade(defaultCrossfade);
    // Basisname aus Dateiname ohne Endung.
    const base = activeItem.basename.replace(/\.[^.]+$/, '');
    setBaseName(base.length > 0 ? base : 'loop');
    setPrefix('');
  }, [activeItem, defaultCrossfade]);

  const runPropose = useCallback(async () => {
    if (!studio || !activeItem) return;
    setBusy(true);
    setError(null);
    setRenderResult(null);
    try {
      const params: Record<string, unknown> = {
        artifact_id: activeItem.artifact_id,
      };
      if (crossfade > 0) params['crossfade_frames'] = crossfade;
      const res = (await studio.call('loop.propose', params)) as LoopProposeResult;
      if (!mountedRef.current) return;
      setProposal(res);
      setStartFrame(res.candidate.start_frame);
      setEndFrame(res.candidate.end_frame_exclusive);
      if (res.crossfade && typeof res.crossfade.crossfade_frames === 'number') {
        setCrossfade(res.crossfade.crossfade_frames);
      }
    } catch (err) {
      if (!mountedRef.current) return;
      setProposal(null);
      setError(errText(err));
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  }, [studio, activeItem, crossfade]);

  const runRender = useCallback(async () => {
    if (!studio || !activeItem) return;
    const trimmedBase = baseName.trim();
    if (!trimmedBase) {
      setError('Basisname erforderlich.');
      return;
    }
    if (!(startFrame >= 0 && startFrame < endFrame && endFrame <= activeItem.frames)) {
      setError('Start/Ende ungültig für diesen Track.');
      return;
    }
    if (crossfade !== 0) {
      const n = endFrame - startFrame;
      // Die Engine rendert standardmaessig auf 48 kHz und prueft dort
      // 2 * L < N. Bei abweichender Quellrate dieselbe Bezugslaenge verwenden.
      const effectiveN = activeItem.rate === 48000
        ? n
        : Math.round(n * 48000 / activeItem.rate);
      if (!(crossfade >= MIN_CROSSFADE_FRAMES && 2 * crossfade < effectiveN)) {
        setError('Crossfade-Länge muss 0 oder 2 ≤ L < N/2 (Ausgabe 48 kHz) sein.');
        return;
      }
    }
    setBusy(true);
    setError(null);
    try {
      const token = await newMutationToken();
      const params: Record<string, unknown> = {
        assignment_id: activeItem.assignment_id,
        track_id: activeItem.track_id,
        start_frame: startFrame,
        end_frame_exclusive: endFrame,
        crossfade_frames: crossfade,
        base_name: trimmedBase,
        mutation_token: token,
      };
      const p = prefix.trim();
      if (p) params['prefix'] = p;
      const res = (await studio.call('loop.render', params)) as LoopRenderResult;
      if (!mountedRef.current) return;
      setRenderResult(res);
      // Die Quellenachse bleibt erhalten. Nur die Kandidatenliste wird
      // aktualisiert; die neue Variante wird aktiv und ihr Bereich im Editor
      // abgebildet (wie beim Render aus dem Editor).
      await loadCandidates();
      selectCandidate(res.candidate_id);
      setSelection(res.start_frame, res.end_frame_exclusive);
    } catch (err) {
      if (!mountedRef.current) return;
      setError(errText(err));
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  }, [
    studio,
    activeItem,
    baseName,
    prefix,
    startFrame,
    endFrame,
    crossfade,
    loadCandidates,
    selectCandidate,
    setSelection,
  ]);

  const crossfadeInvalid = useMemo(() => {
    if (crossfade === 0 || !activeItem) return false;
    const n = endFrame - startFrame;
    const effectiveN = activeItem.rate === 48000
      ? n
      : Math.round(n * 48000 / activeItem.rate);
    return !(crossfade >= MIN_CROSSFADE_FRAMES && 2 * crossfade < effectiveN);
  }, [crossfade, startFrame, endFrame, activeItem]);

  const boundsInvalid = !(startFrame >= 0 && startFrame < endFrame);
  const buttonDisabled = !activeItem || busy || !studio;

  return (
    <div className="lp-root">
      <button
        type="button"
        className="btn btn--sm btn--ghost"
        onClick={openPanel}
        disabled={buttonDisabled}
        title={activeItem ? 'Loop-Vorschlag und Crossfade-Render' : 'Zuerst eine Quelle auswählen'}
        aria-haspopup="dialog"
        aria-expanded={open}
      >
        <Icon name="loop" size={14} />
        Loop
      </button>

      {open && activeItem ? (
        <div
          className="lp-backdrop"
          role="presentation"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) close();
          }}
        >
          <div
            className="lp-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="lp-title"
          >
            <header className="lp-head">
              <h2 id="lp-title">
                <Icon name="loop" size={16} /> Loop – {activeItem.basename}
              </h2>
              <button
                type="button"
                className="btn btn--ghost btn--icon"
                onClick={close}
                disabled={busy}
                aria-label="Loop-Dialog schließen"
              >
                <Icon name="close" size={14} />
              </button>
            </header>

            <div className="lp-body">
              <div className="lp-note">
                <span className="badge">Track</span>
                <span>
                  {activeItem.channels}ch · {fmtSec(activeItem.frames, activeItem.rate)} ·{' '}
                  {fmtInt(activeItem.frames)} Frames bei {activeItem.rate} Hz
                </span>
              </div>
              <p className="lp-hint">
                Loop-Render erzeugt eine neue Variante über den normalen Kandidatenpfad. Das Original
                bleibt unverändert. Semantische Qualität wird nicht geprüft – Ergebnis ist „ungeprüft“.
              </p>

              <section className="lp-section" aria-labelledby="lp-propose-title">
                <h3 id="lp-propose-title" className="lp-title">
                  Vorschlag (Suche)
                </h3>
                <div className="lp-row">
                  <label className="field">
                    <span className="field__label">Crossfade (Frames, 0 = aus)</span>
                    <span className="field__input">
                      <input
                        type="number"
                        inputMode="numeric"
                        min={0}
                        max={MAX_CROSSFADE_FRAMES}
                        value={crossfade}
                        onChange={(e) => {
                          const v = Number.parseInt(e.target.value, 10);
                          if (Number.isFinite(v) && v >= 0 && v <= MAX_CROSSFADE_FRAMES) {
                            setCrossfade(v);
                          }
                        }}
                        disabled={busy}
                        aria-label="Crossfade-Frames für Vorschlag"
                      />
                    </span>
                  </label>
                  <button
                    type="button"
                    className="btn"
                    onClick={() => void runPropose()}
                    disabled={busy || !studio}
                    data-testid="loop-propose"
                  >
                    <Icon name="refresh" size={14} />
                    Vorschlag berechnen
                  </button>
                </div>
                {proposal ? (
                  <div className="lp-result">
                    <div className="lp-metrics">
                      <div>
                        <span className="lp-k">Kandidat</span>
                        <code>
                          {fmtInt(proposal.candidate.start_frame)} –{' '}
                          {fmtInt(proposal.candidate.end_frame_exclusive)}
                        </code>
                        <span className="lp-muted">
                          ({fmtSec(proposal.candidate.end_frame_exclusive - proposal.candidate.start_frame, proposal.rate)})
                        </span>
                      </div>
                      <div>
                        <span className="lp-k">Eingabe/Ausgabe</span>
                        <code>
                          N {fmtInt(proposal.crossfade.input_frames)} →{' '}
                          {fmtInt(proposal.crossfade.output_frames)}
                        </code>
                        <span className="lp-muted">L = {proposal.crossfade.crossfade_frames}</span>
                      </div>
                      <div>
                        <span className="lp-k">Naht (wrap)</span>
                        <code>
                          Δpeak {proposal.seam.wrap_jump_peak.toExponential(2)} · Δslope{' '}
                          {proposal.seam.wrap_slope_change_peak.toExponential(2)}
                        </code>
                      </div>
                      <div>
                        <span className="lp-k">interner Schritt</span>
                        <code>{proposal.seam.internal_step_peak.toExponential(2)}</code>
                      </div>
                      <div>
                        <span className="lp-k">Roh-RMS / Peak</span>
                        <code>
                          RMS {proposal.candidate.window_rms?.toFixed(4) ?? '—'} · Peak{' '}
                          {proposal.final.peak.toFixed(4)} · RMS final {proposal.final.rms.toFixed(4)}
                        </code>
                      </div>
                      <div>
                        <span className="lp-k">Semantik</span>
                        <span className="badge badge--warn">nicht geprüft</span>
                      </div>
                    </div>
                    {proposal.warnings.length > 0 ? (
                      <div className="lp-warn" role="alert">
                        <Icon name="alert" size={14} />
                        <ul>
                          {proposal.warnings.map((w) => (
                            <li key={w}>
                              <code>{w}</code>
                            </li>
                          ))}
                        </ul>
                      </div>
                    ) : null}
                  </div>
                ) : (
                  <p className="lp-empty">Noch kein Vorschlag. Crossfade-Länge wählen und berechnen.</p>
                )}
              </section>

              <section className="lp-section" aria-labelledby="lp-render-title">
                <h3 id="lp-render-title" className="lp-title">
                  Render (neue Variante)
                </h3>
                <div className="lp-grid">
                  <label className="field">
                    <span className="field__label">Start (Frame)</span>
                    <span className="field__input">
                      <input
                        type="number"
                        inputMode="numeric"
                        min={0}
                        max={Math.max(0, activeItem.frames - 1)}
                        value={startFrame}
                        onChange={(e) => {
                          const v = Number.parseInt(e.target.value, 10);
                          if (Number.isFinite(v)) {
                            setStartFrame(v);
                            // Manuelle Aenderungen machen die Kennwerte des
                            // zuletzt berechneten Vorschlags ungueltig.
                            setProposal(null);
                          }
                        }}
                        disabled={busy}
                        aria-label="Start-Frame"
                      />
                    </span>
                  </label>
                  <label className="field">
                    <span className="field__label">Ende (exklusiv)</span>
                    <span className="field__input">
                      <input
                        type="number"
                        inputMode="numeric"
                        min={1}
                        max={activeItem.frames}
                        value={endFrame}
                        onChange={(e) => {
                          const v = Number.parseInt(e.target.value, 10);
                          if (Number.isFinite(v)) {
                            setEndFrame(v);
                            setProposal(null);
                          }
                        }}
                        disabled={busy}
                        aria-label="End-Frame (exklusiv)"
                      />
                    </span>
                  </label>
                  <label className="field">
                    <span className="field__label">Crossfade (Frames)</span>
                    <span className="field__input">
                      <input
                        type="number"
                        inputMode="numeric"
                        min={0}
                        max={MAX_CROSSFADE_FRAMES}
                        value={crossfade}
                        onChange={(e) => {
                          const v = Number.parseInt(e.target.value, 10);
                          if (Number.isFinite(v) && v >= 0 && v <= MAX_CROSSFADE_FRAMES) {
                            setCrossfade(v);
                            setProposal(null);
                          }
                        }}
                        disabled={busy}
                        aria-label="Crossfade-Frames für Render"
                      />
                    </span>
                  </label>
                  <label className="field">
                    <span className="field__label">Basisname (Pflicht)</span>
                    <span className="field__input">
                      <input
                        type="text"
                        value={baseName}
                        onChange={(e) => setBaseName(e.target.value)}
                        placeholder="z. B. wind_loop"
                        disabled={busy}
                        aria-label="Basisname"
                      />
                    </span>
                  </label>
                  <label className="field">
                    <span className="field__label">Prefix (optional)</span>
                    <span className="field__input">
                      <input
                        type="text"
                        value={prefix}
                        onChange={(e) => setPrefix(e.target.value)}
                        placeholder="optional"
                        disabled={busy}
                        aria-label="Namenspräfix"
                      />
                    </span>
                  </label>
                </div>
                <div className="lp-meta">
                  <span>
                    Länge:{' '}
                    <code>{boundsInvalid ? '—' : fmtSec(endFrame - startFrame, activeItem.rate)}</code>
                  </span>
                  <span>
                    N = {boundsInvalid ? '—' : fmtInt(endFrame - startFrame)} · L = {fmtInt(crossfade)}
                  </span>
                  {crossfadeInvalid ? (
                    <span className="lp-error-inline">
                      <Icon name="alert" size={12} /> ungültige Crossfade-Länge (0 oder 2 ≤ L &lt; N/2)
                    </span>
                  ) : null}
                </div>
                <div className="lp-actions">
                  <button
                    type="button"
                    className="btn btn--accent"
                    onClick={() => void runRender()}
                    disabled={
                      busy ||
                      !studio ||
                      boundsInvalid ||
                      crossfadeInvalid ||
                      baseName.trim().length === 0
                    }
                    data-testid="loop-render"
                  >
                    <Icon name="render" size={14} />
                    {busy ? 'Rendere …' : 'Als neue Variante rendern'}
                  </button>
                  <span className="lp-hint">
                    Ergebnis über den normalen Kandidatenpfad; Original bleibt erhalten.
                  </span>
                </div>
              </section>

              {renderResult ? (
                <div className="lp-success" role="status">
                  <Icon name="check" size={14} />
                  <span>
                    Variante erstellt: <strong>{renderResult.name}</strong> ·{' '}
                    Bereich {fmtInt(renderResult.start_frame)}–{fmtInt(renderResult.end_frame_exclusive)} Frames · Status{' '}
                    {renderResult.decision}
                  </span>
                </div>
              ) : null}

              {error ? (
                <div className="inline-error" role="alert">
                  <Icon name="alert" size={14} />
                  <span>{error}</span>
                </div>
              ) : null}
            </div>

            <footer className="lp-foot">
              <button type="button" className="btn btn--ghost" onClick={close} disabled={busy}>
                Schließen
              </button>
            </footer>
          </div>
        </div>
      ) : null}
    </div>
  );
}
