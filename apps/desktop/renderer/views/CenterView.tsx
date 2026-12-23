import { useCallback, useEffect, useMemo, useRef, useState, type MutableRefObject } from 'react';
import { useStudio } from '../state/StudioProvider';
import { useStudioStore } from '../state/StudioStore';
import type { Candidate } from '../state/studio-api';
import { describeWarning } from '../state/errors';
import { hasKey, t } from '../i18n/index.ts';
import { isTextEntry, keyLegend, nudgeFor } from '../state/keyboard';
import { measureQuiet, useDetailPeaks } from '../state/peaks';
import {
  fromRecipe,
  loadDefaultFormat,
  parseRecipe,
  sameFormat,
  saveDefaultFormat,
  toRecipe,
  type FormatChoice,
} from '../state/recipes';
import {
  commitEnd,
  commitStart,
  formatTime,
  frameTitle,
  isFullSelection,
  nudgeEdge,
  playheadFrame,
  withRoll,
  type FrameRange,
} from '../state/timing';
import { Wave } from '../components/Wave';
import { Icon } from '../components/Icon';
import { InlineError } from '../components/InlineError';
import { EmptyState, BusyBar } from '../components/Busy';
import { formatRate } from '../components/Format';
import { TextField } from '../components/Field';
import { TimeField } from '../components/TimeField';
import FormatControls from './FormatControls';
import { useSharedMediaPlayer, type PlayItem, type Playing } from '../player/useMediaPlayer';
import RevisionTools from './RevisionTools';

export type PlaySequence = (
  candidates: Candidate[],
  loop: boolean,
  nextRound?: () => Promise<Candidate[]>,
) => void;

interface CenterViewProps {
  playbackRef?: MutableRefObject<PlaySequence | null>;
}

/** Format einer Variante: `base` ist der gerenderte Stand, `value` der eingestellte. */
interface ClipFormat {
  revisionId: string;
  base: FormatChoice;
  value: FormatChoice;
}

const PLAYHEAD_INTERVAL_MS = 33;

function clipItem(c: Candidate, follow = false): PlayItem {
  return { id: c.artifact_id, originFrame: c.start_frame, sourceRate: c.rate, candidate: c, follow };
}

export function CenterView({ playbackRef }: CenterViewProps): JSX.Element {
  const { studio, notify, notifyError } = useStudio();
  const {
    state,
    getState,
    prefs,
    setSelection,
    clearSelection,
    commitRender,
    updateClip,
    loadCandidates,
    decide,
    undoLast,
    isAcked,
    setAcks,
    focusCandidate,
    selectCandidate,
    moveSelection,
    setFollowing,
  } = useStudioStore();
  const [renderBusy, setRenderBusy] = useState<'new' | 'update' | null>(null);
  const renderBusyRef = useRef(false);
  const [renderError, setRenderError] = useState<string | null>(null);
  const [prefix, setPrefix] = useState('');
  const [baseName, setBaseName] = useState('');
  const [defaultFormat, setDefaultFormat] = useState<FormatChoice>(loadDefaultFormat);
  const [clipFormat, setClipFormat] = useState<ClipFormat | null>(null);
  const [playhead, setPlayhead] = useState<number | null>(null);
  const [view, setView] = useState<FrameRange | null>(null);

  const activeItem = useMemo(
    () => state.items.find((i) => i.assignment_id === state.selectedAssignmentId) ?? null,
    [state.items, state.selectedAssignmentId],
  );

  const activeCandidate = useMemo(
    () => state.candidates.find((c) => c.candidate_id === state.selectedCandidateId) ?? null,
    [state.candidates, state.selectedCandidateId],
  );

  const totalFrames = activeItem?.frames ?? 0;
  const rate = activeItem?.rate ?? 0;
  const sel = state.selection;
  const detail = useDetailPeaks(
    studio,
    activeItem?.artifact_id ?? null,
    view,
    totalFrames,
    state.peaks ? Math.min(state.peaks.min.length, state.peaks.max.length) : 2400,
  );

  // ---- Format: jede Variante bringt ihr Rezept mit, sonst gilt die Vorgabe ----

  const activeClipFormat =
    clipFormat && clipFormat.revisionId === activeCandidate?.revision_id ? clipFormat : null;
  const format = activeClipFormat?.value ?? defaultFormat;

  useEffect(() => {
    if (!activeCandidate) return;
    const c = activeCandidate;
    const recipe = parseRecipe(c.recipe);
    const base: FormatChoice = recipe
      ? fromRecipe(recipe, c.rate)
      : { ...defaultFormat, container: c.name.toLowerCase().endsWith('.flac') ? 'flac' : 'wav' };
    setClipFormat({ revisionId: c.revision_id, base, value: base });
    // Nur beim Wechsel der Fassung; spätere Änderungen gehören dem Nutzer.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeCandidate?.revision_id]);

  const changeFormat = (next: FormatChoice) => {
    // Geändertes gilt auch als Vorgabe für neue Varianten; der Rest des
    // Varianten-Rezepts nicht.
    const changed = Object.fromEntries(
      Object.entries(next).filter(([key, value]) => value !== format[key as keyof FormatChoice]),
    ) as Partial<FormatChoice>;
    const nextDefault = { ...defaultFormat, ...changed };
    setDefaultFormat(nextDefault);
    saveDefaultFormat(nextDefault);
    if (activeClipFormat) setClipFormat({ ...activeClipFormat, value: next });
  };

  const buildRecipe = useCallback(
    async (start: number, end: number, choice: FormatChoice = format) => {
      const fades = choice.mode === 'one_shot' && (choice.fade_in_ms > 0 || choice.fade_out_ms > 0);
      const quiet =
        studio && activeItem && fades
          ? await measureQuiet(studio, activeItem.artifact_id, start, end)
          : { pre: 0, tail: 0 };
      return toRecipe(choice, rate, quiet);
    },
    [studio, activeItem, rate, format],
  );

  // ---- Wiedergabe ----

  const playingRef = useRef<Playing | null>(null);
  const playheadAt = useRef(0);
  const player = useSharedMediaPlayer({
    onPlaying: (playing) => {
      playingRef.current = playing;
      const following = playing?.item.follow === true;
      setFollowing(following);
      if (!playing) {
        setPlayhead(null);
        return;
      }
      const c = playing.item.candidate;
      // In einer Sequenz ist die hörbare Variante auch die gewählte, damit
      // A/D/S nie eine andere trifft.
      if (following && c && getState().selectedCandidateId !== c.candidate_id) focusCandidate(c, 'none');
    },
    onError: (message) => notifyError(message, t('editor.playbackErrorPrefix')),
    onProgress: (item, seconds) => {
      const now = performance.now();
      if (now - playheadAt.current < PLAYHEAD_INTERVAL_MS) return;
      playheadAt.current = now;
      setPlayhead(playheadFrame(item.originFrame, seconds, item.sourceRate));
    },
  });

  useEffect(() => () => player.stop(), [player]);

  // Läuft noch etwas, wenn eine andere Quelle, Variante oder Fassung aktiv oder
  // die aktive Variante abgelehnt wird, endet es – außer in einer Sequenz, der
  // die Auswahl gerade folgt.
  const playbackKey = `${activeItem?.assignment_id ?? ''}:${activeCandidate?.candidate_id ?? ''}:${activeCandidate?.revision_id ?? ''}:${activeCandidate?.decision === 'rejected' ? 'rejected' : 'active'}`;
  useEffect(() => {
    const item = playingRef.current?.item;
    if (!item) return;
    if (item.follow && item.candidate?.candidate_id === getState().selectedCandidateId) return;
    player.stop();
  }, [playbackKey, player, getState]);

  // Nach dem Stopp-Effekt: eine ausdrückliche Auswahl spielt die neue Variante.
  const handledFocus = useRef(state.focus?.nonce ?? 0);
  useEffect(() => {
    const focus = state.focus;
    if (!focus || focus.nonce === handledFocus.current) return;
    handledFocus.current = focus.nonce;
    if (focus.play === 'none' || (focus.play === 'auto' && !prefs.autoPlay)) return;
    const { candidates, selectedCandidateId } = getState();
    const c = candidates.find((x) => x.candidate_id === selectedCandidateId);
    if (c) void player.playList([clipItem(c)], 'single');
  }, [state.focus, prefs.autoPlay, player, getState]);

  useEffect(() => {
    if (!playbackRef) return undefined;
    playbackRef.current = (candidates, loop, nextRound) => {
      const items = (list: Candidate[]) => list.map((c) => clipItem(c, true));
      void player.playList(
        items(candidates),
        loop ? 'loop' : 'sequence',
        loop && nextRound ? async () => items(await nextRound()) : undefined,
      );
    };
    return () => {
      playbackRef.current = null;
    };
  }, [playbackRef, player]);

  const playSource = (range: FrameRange | null) => {
    if (!activeItem) return;
    const item: PlayItem = { id: activeItem.artifact_id, originFrame: 0, sourceRate: rate };
    if (range && rate > 0 && !isFullSelection(range, totalFrames)) {
      item.range = { start: range.start / rate, end: range.end / rate };
    }
    void player.playList([item], 'single');
  };

  const boundsChanged =
    !!activeCandidate &&
    !!sel &&
    (sel.start !== activeCandidate.start_frame || sel.end !== activeCandidate.end_frame_exclusive);

  const playClip = () => {
    if (activeCandidate) void player.playList([clipItem(activeCandidate)], 'single');
  };
  const playLoop = () => {
    if (activeCandidate) void player.playList([clipItem(activeCandidate)], 'loop');
  };
  const playWithRoll = () => {
    if (sel) playSource(withRoll(sel, rate, totalFrames));
  };
  const togglePlay = () => {
    if (player.isActive()) player.pause();
    else if (player.isPaused()) void player.resume();
    // Ein geänderter, noch nicht gerenderter Schnitt klingt aus der Quelle.
    else if (activeCandidate && !boundsChanged) playClip();
    else playSource(sel);
  };

  // ---- Schneiden ----

  useEffect(() => {
    setRenderError(null);
  }, [state.selectedAssignmentId, state.selectedCandidateId]);

  const formatChanged = !!activeClipFormat && !sameFormat(activeClipFormat.value, activeClipFormat.base);
  const canUpdate =
    !!activeCandidate && !!sel && !!activeClipFormat && (boundsChanged || formatChanged) && !renderBusy;

  const runRender = async (kind: 'new' | 'update', job: () => Promise<void>) => {
    if (renderBusyRef.current) return;
    renderBusyRef.current = true;
    setRenderBusy(kind);
    setRenderError(null);
    const before = getState();
    try {
      await job();
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      const now = getState();
      if (
        now.selectedAssignmentId === before.selectedAssignmentId &&
        now.selectedCandidateId === before.selectedCandidateId
      ) {
        setRenderError(message);
      }
      notifyError(message, t('editor.renderErrorPrefix'));
      if (kind === 'update') void loadCandidates();
    } finally {
      renderBusyRef.current = false;
      setRenderBusy(null);
    }
  };

  const handleRender = () =>
    runRender('new', async () => {
      if (!activeItem || !sel) return;
      const before = getState();
      const trimmedPrefix = prefix.trim();
      const trimmedBaseName = baseName.trim();
      const candidate = await commitRender({
        assignmentId: activeItem.assignment_id,
        trackId: activeItem.track_id,
        start: sel.start,
        end: sel.end,
        ...(trimmedPrefix ? { prefix: trimmedPrefix } : {}),
        ...(trimmedBaseName ? { baseName: trimmedBaseName } : {}),
        recipe: await buildRecipe(sel.start, sel.end, { ...format, mode: 'one_shot', crossfade: 0 }),
      });
      notify(t('editor.clipCreated', { name: candidate.name }));
      await loadCandidates();
      const now = getState();
      // Wer inzwischen weitergearbeitet hat, wird nicht zurückgeholt.
      if (
        now.selectedAssignmentId === before.selectedAssignmentId &&
        now.selectedCandidateId === before.selectedCandidateId &&
        now.selection === before.selection
      ) {
        focusCandidate(candidate);
      }
    });

  const handleUpdate = () => {
    if (!canUpdate || !activeCandidate || !sel) return;
    void runRender('update', async () => {
      const recipe = await buildRecipe(sel.start, sel.end);
      const updated = await updateClip(activeCandidate, sel.start, sel.end, recipe);
      notify(t('editor.cutUpdated', { name: updated.name }));
      const now = getState();
      if (
        now.selectedCandidateId === updated.candidate_id &&
        now.selection?.start === sel.start &&
        now.selection.end === sel.end
      ) {
        focusCandidate(updated);
      }
      await loadCandidates();
    });
  };

  const resetCut = () => {
    if (activeCandidate) setSelection(activeCandidate.start_frame, activeCandidate.end_frame_exclusive);
  };

  const commitEdge = (next: FrameRange | string): string | null => {
    if (typeof next === 'string') return next;
    setSelection(next.start, next.end);
    return null;
  };

  const resetSelectionToLastRender = () => {
    const c = state.lastRender;
    if (c) setSelection(c.start_frame, c.end_frame_exclusive);
  };

  const missingAck = !!activeCandidate && activeCandidate.warnings.some((w) => !isAcked(activeCandidate, w));

  const decisionKey = `editor.decision.${activeCandidate?.decision ?? 'unreviewed'}`;
  const decisionLabel = t(hasKey(decisionKey) ? decisionKey : 'editor.decision.unreviewed');

  const handleKeyboard = (e: KeyboardEvent) => {
    if (e.defaultPrevented) return;
    // Jeder geoeffnete Dialog - auch eine nicht-modale Bestaetigung wie die
    // Bulk-Bestaetigung - blockiert alle globalen Review-/Wiedergabetasten,
    // unabhaengig davon, wo der Fokus gerade liegt. Die Dialoge bringen die
    // benoetigten Fokus- oder Escape-Handler selbst mit.
    if (document.querySelector('[role="dialog"], [aria-modal="true"]')) return;
    const focused = document.activeElement as HTMLInputElement | null;
    if (isTextEntry(focused)) return;
    const key = e.key.toLowerCase();
    if (e.ctrlKey && !e.altKey && !e.shiftKey && !e.metaKey && key === 'z') {
      e.preventDefault();
      if (!e.repeat) void undoLast();
      return;
    }
    if (e.altKey || e.ctrlKey || e.metaKey) return;

    if (key === ' ' || key === 'spacebar') {
      // Auch auf Schaltflächen und Kästchen: Leertaste ist immer Transport.
      e.preventDefault();
      if (!e.repeat) togglePlay();
      return;
    }
    if (key === 'enter') {
      // Ersatz für die Leertaste auf Kästchen.
      if (focused?.tagName === 'INPUT' && focused.type === 'checkbox') {
        e.preventDefault();
        if (!e.repeat) focused.click();
      }
      return;
    }
    if (!activeItem) return;
    if (key === 'escape') {
      player.stop();
      return;
    }
    if (key === 'arrowdown' || key === 'arrowright' || key === 'arrowup' || key === 'arrowleft') {
      e.preventDefault();
      moveSelection(key === 'arrowdown' || key === 'arrowright' ? 1 : -1);
      return;
    }
    const nudge = nudgeFor(e.code, e.shiftKey);
    if (nudge) {
      e.preventDefault();
      if (sel) {
        const next = nudgeEdge(sel, nudge.edge, nudge.ms, rate, totalFrames);
        setSelection(next.start, next.end);
      }
      return;
    }
    if (e.repeat || e.shiftKey) return;

    const actions: Record<string, (() => void) | undefined> = {
      v: playWithRoll,
      l: playLoop,
      u: handleUpdate,
      ...(activeCandidate
        ? {
            a: () => void decide(activeCandidate, 'accepted'),
            d: () => void decide(activeCandidate, 'rejected'),
            s: () => void decide(activeCandidate, 'deferred'),
            b: () => setAcks(activeCandidate, activeCandidate.warnings, missingAck),
          }
        : {}),
    };
    const action = actions[key];
    if (!action) return;
    e.preventDefault();
    action();
  };

  const keyboardRef = useRef(handleKeyboard);
  keyboardRef.current = handleKeyboard;
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => keyboardRef.current(e);
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  if (!activeItem) {
    return (
      <section className="panel panel--center" aria-label={t('editor.panelAria')}>
        <EmptyState
          title={t('editor.noSourceTitle')}
          body={t('editor.noSourceBody')}
        />
      </section>
    );
  }

  return (
    <section className="panel panel--center" aria-label={t('editor.panelAria')}>
      <header className="panel__head">
        <h2>
          <Icon name="wave" size={16} /> {activeItem.basename}
        </h2>
        <span className="badge badge--muted">{formatRate(rate)}</span>
      </header>

      <div className="editor-strip">
        <div className="editor-strip__tc" aria-live="off">
          <span className="tc__label">{t('editor.position')}</span>
          <code title={frameTitle(playhead)}>{formatTime(playhead, rate)}</code>
        </div>
        <div className="editor-strip__tc">
          <span className="tc__label">{t('editor.start')}</span>
          <code title={frameTitle(sel?.start)}>{formatTime(sel?.start, rate)}</code>
        </div>
        <div className="editor-strip__tc">
          <span className="tc__label">{t('editor.end')}</span>
          <code title={frameTitle(sel?.end)}>{formatTime(sel?.end, rate)}</code>
        </div>
        <div className="editor-strip__tc">
          <span className="tc__label">{t('editor.length')}</span>
          <code title={sel ? frameTitle(sel.end - sel.start) : ''}>
            {sel ? formatTime(sel.end - sel.start, rate) : '—'}
          </code>
        </div>
      </div>

      <div className="wavehost">
        {state.peaksLoading ? <BusyBar active label={t('editor.peaksLoading')} /> : null}
        {state.peaksError ? <InlineError error={state.peaksError} /> : null}
        <Wave
          peaks={state.peaks}
          detail={detail}
          selection={sel}
          playhead={playhead}
          totalFrames={totalFrames}
          rate={rate}
          resetKey={activeItem.assignment_id}
          focus={state.focus}
          onViewChange={setView}
          onChange={(next) => setSelection(next.start, next.end)}
          onSeek={(frame) => playSource({ start: frame, end: totalFrames })}
          ariaLabel={t('editor.waveformAria')}
        />
      </div>

      {activeCandidate ? (
        <div className="trim-bar" role="group" aria-label={t('editor.trimAria')}>
          <button
            type="button"
            className="btn btn--sm btn--accent"
            onClick={handleUpdate}
            disabled={!canUpdate}
            title={t('editor.updateCutTitle')}
            data-testid="clip-update"
          >
            <Icon name="render" size={12} />
            {renderBusy === 'update' ? t('editor.updateCutBusy') : t('editor.updateCut')}
          </button>
          <button
            type="button"
            className="btn btn--sm"
            onClick={resetCut}
            disabled={!boundsChanged && !!sel}
            title={t('editor.resetEdgesTitle')}
          >
            {t('editor.resetEdges')}
          </button>
          <button
            type="button"
            className="btn btn--sm"
            onClick={playWithRoll}
            disabled={!sel}
            title={t('editor.playContextTitle')}
          >
            <Icon name="play" size={12} />
            {t('editor.playContext')}
          </button>
          {boundsChanged || formatChanged ? (
            <span className="trim-bar__hint" role="status">
              {t('editor.changedHint')}
            </span>
          ) : null}
        </div>
      ) : null}

      <div className="wave-actions">
        <button
          type="button"
          className="btn btn--sm"
          onClick={clearSelection}
          disabled={!sel}
        >
          {t('editor.clearRange')}
        </button>
        <button
          type="button"
          className="btn btn--sm"
          onClick={resetSelectionToLastRender}
          disabled={!state.lastRender}
        >
          {t('editor.backToLast')}
        </button>
        <span className="wave-actions__hint">
          {t('editor.waveHint')}
        </span>
      </div>

      <div className="editor-grid">
        <TimeField
          label={t('editor.start')}
          frame={sel?.start ?? null}
          rate={rate}
          onCommit={(frame) => commitEdge(commitStart(sel, frame, totalFrames))}
          testId="range-start"
        />
        <TimeField
          label={t('editor.end')}
          frame={sel?.end ?? null}
          rate={rate}
          onCommit={(frame) => commitEdge(commitEnd(sel, frame, totalFrames))}
          testId="range-end"
        />
        <TextField
          label={t('editor.prefix')}
          value={prefix}
          onChange={setPrefix}
          placeholder={t('editor.optional')}
        />
        <TextField
          label={t('editor.baseName')}
          value={baseName}
          onChange={setBaseName}
          placeholder={t('editor.optional')}
        />
        <button
          type="button"
          className="btn btn--accent"
          onClick={() => void handleRender()}
          disabled={!sel || renderBusy !== null}
          data-testid="render"
        >
          <Icon name="render" size={14} />
          {renderBusy === 'new' ? t('editor.renderClipBusy') : t('editor.renderClip')}
        </button>
      </div>

      <ul className="key-legend" aria-label={t('review.legendAria')}>
        {keyLegend().map(([keys, text]) => (
          <li key={keys}>
            <kbd>{keys}</kbd> {text}
          </li>
        ))}
      </ul>

      {renderError ? <InlineError error={renderError} /> : null}

      <FormatControls value={format} onChange={changeFormat} />

      <RevisionTools
        buildRecipe={buildRecipe}
        onListen={(id, startFrame) =>
          void player.playList([{ id, originFrame: startFrame, sourceRate: rate }], 'single')
        }
      />

      <div className="transport" role="toolbar" aria-label={t('editor.transportAria')}>
        <button
          type="button"
          className="btn"
          onClick={() => playSource(sel)}
          disabled={!activeItem.artifact_id}
          data-testid="play"
          aria-label={t('editor.playSourceAria')}
        >
          <Icon name="play" size={14} />
          {t('editor.playSource')}
        </button>
        <button
          type="button"
          className="btn"
          onClick={playClip}
          disabled={!activeCandidate}
        >
          <Icon name="play" size={14} />
          {t('editor.playClip')}
        </button>
        <button
          type="button"
          className="btn"
          onClick={playLoop}
          disabled={!activeCandidate}
          aria-label={t('editor.repeatAria')}
        >
          <Icon name="loop" size={14} />
          {t('editor.repeat')}
        </button>
        <button type="button" className="btn btn--ghost" onClick={() => player.pause()} aria-label={t('editor.pause')}>
          <Icon name="pause" size={14} />
          {t('editor.pause')}
        </button>
        <button type="button" className="btn btn--ghost" onClick={() => player.stop()} aria-label={t('editor.stopAria')}>
          <Icon name="stop" size={14} />
          {t('editor.stop')}
        </button>
      </div>

      {activeCandidate ? (
        <div className="candidate-detail" aria-live="polite">
          <div className="candidate-detail__name">
            <Icon name="dot" size={12} />
            <strong>{activeCandidate.name}</strong>
            <span className={`badge ${activeCandidate.decision === 'accepted' ? 'badge--ok' : activeCandidate.decision === 'rejected' ? 'badge--warn' : 'badge--muted'}`}>
              {decisionLabel}
            </span>
          </div>
          <div className="candidate-detail__meta">
            <span
              title={`${frameTitle(activeCandidate.start_frame)} – ${frameTitle(activeCandidate.end_frame_exclusive)}`}
            >
              {t('editor.clipSpan', {
                length: formatTime(
                  activeCandidate.end_frame_exclusive - activeCandidate.start_frame,
                  activeCandidate.rate,
                ),
                start: formatTime(activeCandidate.start_frame, activeCandidate.rate),
                end: formatTime(activeCandidate.end_frame_exclusive, activeCandidate.rate),
              })}
            </span>
          </div>
          {activeCandidate.warnings.length > 0 ? (
            <div className="warnbox" role="alert">
              <Icon name="alert" size={14} />
              <div>
                <strong>{t('editor.warnings')}</strong>
                <ul>
                  {activeCandidate.warnings.map((w) => (
                    <li key={w}>
                      <label>
                        <input
                          type="checkbox"
                          checked={isAcked(activeCandidate, w)}
                          onChange={(e) => setAcks(activeCandidate, [w], e.target.checked)}
                          data-testid={`ack-${w}`}
                        />
                        <span title={w}>{describeWarning(w)}</span>
                      </label>
                    </li>
                  ))}
                </ul>
                <p className="warnbox__hint">
                  {t('editor.warningsHint')}
                </p>
              </div>
            </div>
          ) : null}
          <div className="candidate-detail__actions">
            <button
              type="button"
              className="btn btn--accent"
              onClick={() => void decide(activeCandidate, 'accepted')}
              data-testid="accept"
              disabled={missingAck}
              title={
                missingAck
                  ? t('editor.acceptBlocked')
                  : t('editor.acceptTitle')
              }
            >
              <Icon name="check" size={14} />
              {t('editor.accept')}
            </button>
            <button
              type="button"
              className="btn btn--ghost"
              onClick={() => void decide(activeCandidate, 'rejected')}
            >
              <Icon name="x" size={14} />
              {t('editor.reject')}
            </button>
            <button
              type="button"
              className="btn btn--ghost"
              onClick={() => void decide(activeCandidate, 'deferred')}
            >
              <Icon name="pause" size={14} />
              {t('editor.defer')}
            </button>
            <button
              type="button"
              className="btn btn--ghost"
              onClick={() => selectCandidate(null)}
            >
              {t('editor.deselect')}
            </button>
          </div>
        </div>
      ) : (
        <div className="candidate-detail candidate-detail--empty">
          {t('editor.noClip')}
        </div>
      )}
    </section>
  );
}
