import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useEscapeClose } from '../state/useEscapeClose';
import { useStudio } from '../state/StudioProvider';
import { newMutationToken, useStudioStore } from '../state/StudioStore';
import { describeWarning } from '../state/errors';
import type { Candidate } from '../state/studio-api';
import { commitEnd, commitStart, formatTime, frameTitle } from '../state/timing';
import { Icon } from '../components/Icon';
import { TimeField } from '../components/TimeField';
import { InlineError } from '../components/InlineError';
import { rawError } from './panelBridge';
import { getLang, t } from '../i18n/index.ts';
import './loop.css';

interface LoopProposeResult {
  rate: number;
  candidate: { start_frame: number; end_frame_exclusive: number };
  crossfade: {
    crossfade_frames: number;
    input_frames: number;
    output_frames: number;
    /** 0..1: wie ähnlich sich Ende und Anfang im Überblendbereich sind. */
    correlation?: number;
    algorithm?: string;
  };
  seam: { wrap_jump_peak: number; wrap_slope_change_peak: number; internal_step_peak: number };
  final: { peak: number; rms: number };
  warnings: string[];
}

/** loop.render rechnet immer mit 48 kHz; Crossfade-Frames zählen dort. */
const OUTPUT_RATE = 48000;
const MAX_CROSSFADE_MS = 60000;

function outputFrames(frames: number, rate: number): number {
  return Math.round((frames * OUTPUT_RATE) / rate);
}

/** Wie die Engine: ein Achtel des Bereichs, 50 bis 500 ms, nie die Hälfte. */
function automaticFade(frames: number): number {
  const wanted = Math.min(OUTPUT_RATE / 2, Math.max(OUTPUT_RATE / 20, Math.round(frames / 8)));
  const fade = Math.min(wanted, Math.ceil(frames / 2) - 1);
  return fade >= 2 ? fade : 0;
}

/** Millisekunden; '' heißt automatisch (null), Unlesbares ergibt NaN. */
function parseMs(raw: string): number | null {
  const text = raw.trim().replace(/\s*ms$/i, '').replace(',', '.');
  if (!text) return null;
  const value = /^\d+(\.\d+)?$/.test(text) ? Number(text) : NaN;
  return value <= MAX_CROSSFADE_MS ? value : NaN;
}

function localDecimal(text: string): string {
  return getLang() === 'de' ? text.replace('.', ',') : text;
}

function formatMs(ms: number): string {
  return localDecimal(String(Math.round(ms * 100) / 100));
}

function decibel(value: number): string {
  return value > 0 ? `${localDecimal((20 * Math.log10(value)).toFixed(1))} dB` : '−∞ dB';
}

function seamText(seam: LoopProposeResult['seam']): { value: string; verdict: string } {
  const { wrap_jump_peak: jump, internal_step_peak: inside } = seam;
  if (jump <= 0) return { value: t('loop.noJump'), verdict: t('loop.seamClean') };
  if (inside <= 0) return { value: decibel(jump), verdict: t('loop.seamListen') };
  return {
    value: t('loop.jumpRatio', { level: decibel(jump / inside) }),
    verdict: jump <= inside ? t('loop.seamClean') : t('loop.seamAudible'),
  };
}

export default function LoopPanel(): JSX.Element {
  const { studio } = useStudio();
  const { state, loadCandidates, selectCandidate, setSelection } = useStudioStore();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState<'propose' | 'render' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [proposal, setProposal] = useState<LoopProposeResult | null>(null);
  const [startFrame, setStartFrame] = useState(0);
  const [endFrame, setEndFrame] = useState(1);
  /** Vorgabe für den Vorschlag bzw. Wert für den Render; leer = automatisch. */
  const [wishMs, setWishMs] = useState('');
  const [fadeMs, setFadeMs] = useState('');
  const [baseName, setBaseName] = useState('');
  const [prefix, setPrefix] = useState('');
  const [renderResult, setRenderResult] = useState<Candidate | null>(null);
  const mountedRef = useRef(true);
  const busyRef = useRef(false);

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

  const run = useCallback(async (what: 'propose' | 'render', action: () => Promise<void>) => {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(what);
    setError(null);
    setRenderResult(null);
    try {
      await action();
    } catch (err) {
      if (mountedRef.current) setError(rawError(err));
    } finally {
      busyRef.current = false;
      if (mountedRef.current) setBusy(null);
    }
  }, []);

  const close = useCallback(() => {
    if (!busyRef.current) setOpen(false);
  }, []);
  useEscapeClose(open, close, busy !== null);

  const openPanel = useCallback(() => {
    if (!activeItem) return;
    setOpen(true);
    setError(null);
    setProposal(null);
    setRenderResult(null);
    setStartFrame(0);
    setEndFrame(Math.max(1, activeItem.frames));
    setWishMs('');
    setFadeMs('');
    setBaseName(activeItem.basename.replace(/\.[^.]+$/, '') || 'loop');
    setPrefix('');
  }, [activeItem]);

  const wish = parseMs(wishMs);
  const wishInvalid = Number.isNaN(wish);

  const runPropose = useCallback(() => {
    if (!studio || !activeItem) return;
    void run('propose', async () => {
      setProposal(null);
      const frames = Math.round(((wish ?? 0) * activeItem.rate) / 1000);
      const res = (await studio.call('loop.propose', {
        artifact_id: activeItem.artifact_id,
        ...(frames > 0 ? { crossfade_frames: frames } : {}),
      })) as LoopProposeResult;
      if (!mountedRef.current) return;
      setProposal(res);
      setStartFrame(res.candidate.start_frame);
      setEndFrame(res.candidate.end_frame_exclusive);
      setFadeMs(formatMs((res.crossfade.crossfade_frames * 1000) / res.rate));
    });
  }, [studio, activeItem, wish, run]);

  const rate = activeItem?.rate ?? OUTPUT_RATE;
  const total = activeItem?.frames ?? 0;
  const boundsInvalid = !(startFrame >= 0 && startFrame < endFrame && endFrame <= total);
  const loopFrames = outputFrames(Math.max(0, endFrame - startFrame), rate);
  const fade = parseMs(fadeMs);
  const fadeFrames = fade === null ? automaticFade(loopFrames) : Math.round((fade * OUTPUT_RATE) / 1000);
  const fadeInvalid =
    !Number.isFinite(fadeFrames) || (fadeFrames !== 0 && !(fadeFrames >= 2 && 2 * fadeFrames < loopFrames));

  const runRender = useCallback(() => {
    if (!studio || !activeItem || boundsInvalid || fadeInvalid) return;
    void run('render', async () => {
      const p = prefix.trim();
      const res = (await studio.call('loop.render', {
        assignment_id: activeItem.assignment_id,
        track_id: activeItem.track_id,
        start_frame: startFrame,
        end_frame_exclusive: endFrame,
        crossfade_frames: fadeFrames,
        base_name: baseName.trim(),
        mutation_token: newMutationToken(),
        ...(p ? { prefix: p } : {}),
      })) as Candidate;
      if (!mountedRef.current) return;
      // Die Quellenachse bleibt erhalten. Nur die Kandidatenliste wird
      // aktualisiert; die neue Variante wird aktiv und ihr Bereich im Editor
      // abgebildet (wie beim Render aus dem Editor).
      await loadCandidates();
      selectCandidate(res.candidate_id);
      setSelection(res.start_frame, res.end_frame_exclusive);
      // Erst jetzt ist der Dialog wieder frei.
      if (mountedRef.current) setRenderResult(res);
    });
  }, [
    studio,
    activeItem,
    boundsInvalid,
    fadeInvalid,
    run,
    prefix,
    startFrame,
    endFrame,
    fadeFrames,
    baseName,
    loadCandidates,
    selectCandidate,
    setSelection,
  ]);

  /** Manuelle Änderungen machen die Kennwerte des Vorschlags ungültig. */
  const setRange = (next: { start: number; end: number } | string): string | null => {
    if (typeof next === 'string') return next;
    setStartFrame(next.start);
    setEndFrame(next.end);
    setProposal(null);
    return null;
  };
  const range = { start: startFrame, end: endFrame };
  const seam = proposal ? seamText(proposal.seam) : null;
  const likeness = proposal?.crossfade.correlation;
  // {length} und {name} bleiben stehen und werden hier durch Elemente ersetzt.
  const [sourceBefore, sourceAfter] = t('loop.sourceInfo', {
    channels: activeItem?.channels === 1 ? t('loop.mono') : t('loop.stereo'),
  }).split('{length}');
  const [createdBefore, createdAfter] = renderResult
    ? t('loop.created', {
        start: formatTime(renderResult.start_frame, renderResult.rate),
        end: formatTime(renderResult.end_frame_exclusive, renderResult.rate),
      }).split('{name}')
    : [];

  return (
    <div className="lp-root">
      <button
        type="button"
        className="btn btn--sm btn--ghost"
        onClick={openPanel}
        disabled={!activeItem || busy !== null || !studio}
        title={activeItem ? t('loop.buttonTitle') : t('loop.selectSourceFirst')}
        aria-haspopup="dialog"
        aria-expanded={open}
      >
        <Icon name="loop" size={14} />
        {t('loop.button')}
      </button>

      {open && activeItem ? (
        <div
          className="lp-backdrop"
          role="presentation"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) close();
          }}
        >
          <div className="lp-dialog" role="dialog" aria-modal="true" aria-labelledby="lp-title">
            <header className="lp-head">
              <h2 id="lp-title">
                <Icon name="loop" size={16} /> {t('loop.title', { name: activeItem.basename })}
              </h2>
              <button
                type="button"
                className="btn btn--ghost btn--icon"
                onClick={close}
                disabled={busy !== null}
                aria-label={t('loop.closeDialog')}
              >
                <Icon name="close" size={14} />
              </button>
            </header>

            <div className="lp-body">
              <p className="lp-hint">
                {sourceBefore}
                <span title={frameTitle(total)}>{formatTime(total, rate)}</span>
                {sourceAfter}
              </p>

              <section className="lp-section" aria-labelledby="lp-propose-title">
                <h3 id="lp-propose-title" className="lp-title">
                  {t('loop.proposal')}
                </h3>
                <fieldset className="lp-row" disabled={busy !== null}>
                  <label className="field">
                    <span className="field__label">{t('loop.wishLabel')}</span>
                    <span className="field__input">
                      <input
                        type="text"
                        inputMode="decimal"
                        value={wishMs}
                        placeholder={t('loop.auto')}
                        onChange={(e) => setWishMs(e.target.value)}
                        aria-label={t('loop.wishAria')}
                        aria-invalid={wishInvalid}
                      />
                    </span>
                  </label>
                  <button
                    type="button"
                    className="btn"
                    onClick={runPropose}
                    disabled={wishInvalid || !studio}
                    data-testid="loop-propose"
                  >
                    <Icon name="refresh" size={14} />
                    {busy === 'propose' ? t('loop.searching') : t('loop.propose')}
                  </button>
                </fieldset>
                {proposal && seam ? (
                  <div className="lp-result">
                    <div className="lp-metrics">
                      <div
                        title={`${frameTitle(proposal.candidate.start_frame)} – ${frameTitle(proposal.candidate.end_frame_exclusive)}`}
                      >
                        <span className="lp-k">{t('loop.steadyRange')}</span>
                        <code>
                          {formatTime(proposal.candidate.start_frame, proposal.rate)} –{' '}
                          {formatTime(proposal.candidate.end_frame_exclusive, proposal.rate)}
                        </code>
                      </div>
                      <div title={frameTitle(proposal.crossfade.output_frames)}>
                        <span className="lp-k">{t('loop.length')}</span>
                        <code>{formatTime(proposal.crossfade.output_frames, proposal.rate)}</code>
                        <span className="lp-muted">
                          {t('loop.crossfadeValue', {
                            ms: formatMs(Math.round((proposal.crossfade.crossfade_frames * 1000) / proposal.rate)),
                          })}
                        </span>
                      </div>
                      <div
                        title={`wrap_jump_peak ${proposal.seam.wrap_jump_peak}\nwrap_slope_change_peak ${proposal.seam.wrap_slope_change_peak}\ninternal_step_peak ${proposal.seam.internal_step_peak}`}
                        data-testid="loop-seam"
                      >
                        <span className="lp-k">{t('loop.seamJump')}</span>
                        <code>{seam.value}</code>
                        <span className="lp-muted">{seam.verdict}</span>
                      </div>
                      {typeof likeness === 'number' ? (
                        <div
                          title={`correlation ${likeness}\nalgorithm ${proposal.crossfade.algorithm ?? '—'}`}
                          data-testid="loop-likeness"
                        >
                          <span className="lp-k">{t('loop.likeness')}</span>
                          <code>{t('loop.percent', { value: Math.round(Math.max(0, likeness) * 100) })}</code>
                          <span className="lp-muted">{t('loop.likenessHint')}</span>
                        </div>
                      ) : null}
                      <div title={`peak ${proposal.final.peak}\nrms ${proposal.final.rms}`}>
                        <span className="lp-k">{t('loop.level')}</span>
                        <code>
                          {t('loop.levelValue', {
                            peak: decibel(proposal.final.peak),
                            rms: decibel(proposal.final.rms),
                          })}
                        </code>
                      </div>
                    </div>
                    {proposal.warnings.length > 0 ? (
                      <div className="lp-warn" role="note">
                        <Icon name="alert" size={14} />
                        <ul>
                          {proposal.warnings.map((w) => (
                            <li key={w} title={w}>
                              {describeWarning(w)}
                            </li>
                          ))}
                        </ul>
                      </div>
                    ) : null}
                  </div>
                ) : (
                  <p className="lp-empty">{t('loop.proposeHint')}</p>
                )}
              </section>

              <section className="lp-section" aria-labelledby="lp-render-title">
                <h3 id="lp-render-title" className="lp-title">
                  {t('loop.renderSection')}
                </h3>
                <fieldset className="lp-grid" disabled={busy !== null}>
                  <TimeField
                    label={t('loop.start')}
                    frame={startFrame}
                    rate={rate}
                    onCommit={(frame) => setRange(commitStart(range, frame, total))}
                    testId="loop-start"
                  />
                  <TimeField
                    label={t('loop.end')}
                    frame={endFrame}
                    rate={rate}
                    onCommit={(frame) => setRange(commitEnd(range, frame, total))}
                    testId="loop-end"
                  />
                  <label className="field">
                    <span className="field__label">{t('loop.fadeLabel')}</span>
                    <span className="field__input">
                      <input
                        type="text"
                        inputMode="decimal"
                        value={fadeMs}
                        placeholder={t('loop.autoValue', {
                          ms: Math.round((automaticFade(loopFrames) * 1000) / OUTPUT_RATE),
                        })}
                        onChange={(e) => {
                          setFadeMs(e.target.value);
                          setProposal(null);
                        }}
                        aria-label={t('loop.fadeAria')}
                        aria-invalid={fadeInvalid}
                      />
                    </span>
                  </label>
                  <label className="field">
                    <span className="field__label">{t('loop.baseNameLabel')}</span>
                    <span className="field__input">
                      <input
                        type="text"
                        value={baseName}
                        onChange={(e) => setBaseName(e.target.value)}
                        placeholder={t('loop.baseNamePlaceholder')}
                        maxLength={120}
                        aria-label={t('loop.baseNameAria')}
                      />
                    </span>
                  </label>
                  <label className="field">
                    <span className="field__label">{t('loop.prefixLabel')}</span>
                    <span className="field__input">
                      <input
                        type="text"
                        value={prefix}
                        onChange={(e) => setPrefix(e.target.value)}
                        placeholder={t('loop.optional')}
                        maxLength={120}
                        aria-label={t('loop.prefixAria')}
                      />
                    </span>
                  </label>
                </fieldset>
                <div className="lp-meta">
                  <span>
                    {t('loop.lengthInline')}{' '}
                    <code>
                      {boundsInvalid || fadeInvalid ? '—' : formatTime(loopFrames - fadeFrames, OUTPUT_RATE)}
                    </code>
                  </span>
                  {fadeInvalid ? (
                    <span className="lp-error-inline">
                      <Icon name="alert" size={12} /> {t('loop.fadeInvalid')}
                    </span>
                  ) : null}
                </div>
                <div className="lp-actions">
                  <button
                    type="button"
                    className="btn btn--accent"
                    onClick={runRender}
                    disabled={
                      busy !== null || !studio || boundsInvalid || fadeInvalid || baseName.trim().length === 0
                    }
                    data-testid="loop-render"
                  >
                    <Icon name="render" size={14} />
                    {busy === 'render' ? t('loop.rendering') : t('loop.render')}
                  </button>
                </div>
              </section>

              {renderResult ? (
                <div className="lp-success" role="status">
                  <Icon name="check" size={14} />
                  <span>
                    {createdBefore}
                    <strong>{renderResult.name}</strong>
                    {createdAfter}
                  </span>
                </div>
              ) : null}

              {error ? <InlineError error={error} /> : null}
            </div>

            <footer className="lp-foot">
              <button type="button" className="btn btn--ghost" onClick={close} disabled={busy !== null}>
                {t('loop.close')}
              </button>
            </footer>
          </div>
        </div>
      ) : null}
    </div>
  );
}
