import { useEffect, useMemo, useRef, useState, type MutableRefObject } from 'react';
import { useStudio } from '../state/StudioProvider';
import { useStudioStore } from '../state/StudioStore';
import { Wave } from '../components/Wave';
import { Icon } from '../components/Icon';
import { EmptyState, BusyBar } from '../components/Busy';
import { formatFrame, formatRate } from '../components/Format';
import { NumberField, TextField } from '../components/Field';
import FormatControls, { initialFormat, type FormatChoice } from './FormatControls';
import { useSharedMediaPlayer } from '../player/useMediaPlayer';
import RevisionTools from './RevisionTools';

interface CenterViewProps {
  playbackRef?: MutableRefObject<
    ((ids: string[], loop: boolean, nextRound?: () => Promise<string[]>) => void) | null
  >;
}

function isTextInputFocused(): boolean {
  const el = document.activeElement;
  if (!el || !(el instanceof HTMLElement)) return false;
  if (el.isContentEditable) return true;
  const tag = el.tagName;
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return true;
  if (el.closest('[role="dialog"]')) return true;
  return false;
}

export function CenterView({ playbackRef }: CenterViewProps): JSX.Element {
  const { studio, notify } = useStudio();
  const {
    state,
    setSelection,
    clearSelection,
    setPlayhead,
    commitRender,
    loadCandidates,
    selectItem,
    setDecision,
    selectCandidate,
  } = useStudioStore();
  const [renderBusy, setRenderBusy] = useState(false);
  const [renderError, setRenderError] = useState<string | null>(null);
  const [prefix, setPrefix] = useState('');
  const [baseName, setBaseName] = useState('');
  const [format, setFormat] = useState<FormatChoice>(() => ({ ...initialFormat }));
  const [playheadSource, setPlayheadSource] = useState<string | null>(null);
  const [ackedWarnings, setAckedWarnings] = useState<string[]>([]);

  const activeItem = useMemo(
    () => state.items.find((i) => i.assignment_id === state.selectedAssignmentId) ?? null,
    [state.items, state.selectedAssignmentId],
  );

  const activeCandidate = useMemo(
    () => state.candidates.find((c) => c.candidate_id === state.selectedCandidateId) ?? null,
    [state.candidates, state.selectedCandidateId],
  );

  const playbackArtifact = activeCandidate?.artifact_id ?? activeItem?.artifact_id ?? null;
  const totalFrames = activeItem?.frames ?? activeCandidate?.frames ?? 0;
  const rate = activeItem?.rate ?? activeCandidate?.rate ?? 0;

  const player = useSharedMediaPlayer({
    onState: (st) => {
      if (st.status === 'playing') setPlayheadSource(st.id ?? null);
      else if (st.status === 'stopped' || st.status === 'ended' || st.status === 'all_failed')
        setPlayheadSource(null);
    },
    onError: (msg) => notify(`Wiedergabe: ${msg}`, 'error'),
    onProgress: (cur, dur) => {
      if (!dur || !totalFrames) return;
      setPlayhead(Math.round((cur / dur) * totalFrames));
    },
  });

  useEffect(() => {
    if (!activeItem || !activeCandidate) setPlayhead(null);
  }, [activeItem, activeCandidate, setPlayhead]);

  useEffect(() => {
    // Bestätigungen gelten nur für die konkret gewählte Revision.
    setAckedWarnings([]);
  }, [activeCandidate?.candidate_id, activeCandidate?.revision_id]);

  useEffect(() => {
    return () => {
      player.stop();
    };
  }, [player]);

  // Laufende Wiedergabe beenden, sobald eine andere Quelle/Variante/Revision
  // aktiv wird oder die aktive Variante abgelehnt wird. T21 verlangt bei
  // Edit/Reject/Quellenwechsel keine veraltete oder ueberlappende Wiedergabe.
  const playbackKey = `${activeItem?.assignment_id ?? ''}:${activeCandidate?.candidate_id ?? ''}:${activeCandidate?.revision_id ?? ''}:${activeCandidate?.decision === 'rejected' ? 'rejected' : 'active'}`;
  useEffect(() => {
    return () => {
      player.stop();
    };
  }, [playbackKey, player]);

  useEffect(() => {
    if (!playbackRef) return;
    playbackRef.current = (ids, loop, nextRound) => {
      if (!ids.length) return;
      const mode = loop ? 'loop' : ids.length === 1 ? 'single' : 'sequence';
      void player.playList(ids, mode, undefined, mode === 'loop' ? nextRound : undefined);
    };
    return () => {
      playbackRef.current = null;
    };
  }, [playbackRef, player]);

  const handleSelection = (sel: { start: number; end: number }) => {
    setSelection(sel.start, sel.end);
  };

  const resetSelectionToLastRender = () => {
    const c = state.lastRender;
    if (!c) return;
    setSelection(c.start_frame, c.end_frame_exclusive);
  };

  const toggleWarning = (code: string, checked: boolean) => {
    setAckedWarnings((prev) => {
      const next = new Set(prev);
      if (checked) next.add(code);
      else next.delete(code);
      return Array.from(next);
    });
  };

  const handleRender = async () => {
    if (!activeItem || !state.selection) return;
    setRenderError(null);
    setRenderBusy(true);
    try {
      const trimmedPrefix = prefix.trim();
      const trimmedBaseName = baseName.trim();
      const candidate = await commitRender({
        assignmentId: activeItem.assignment_id,
        trackId: activeItem.track_id,
        start: state.selection.start,
        end: state.selection.end,
        ...(trimmedPrefix ? { prefix: trimmedPrefix } : {}),
        ...(trimmedBaseName ? { baseName: trimmedBaseName } : {}),
        recipe: { ...format },
      });
      notify(`Variante erzeugt: ${candidate.name}`);
      // Die Wellenform bleibt die der ausgewaehlten Quelle (Guide §4/§6).
      // Ein Peak-Reload des kuerzeren Variantenartefakts mit der Track-Laenge
      // wuerde BAD_BOUNDS ausloesen; die Kandidatenansicht nutzt das neue DTO.
      await loadCandidates();
      selectCandidate(candidate.candidate_id);
      setSelection(candidate.start_frame, candidate.end_frame_exclusive);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Render fehlgeschlagen';
      setRenderError(msg);
      notify(`Render fehlgeschlagen: ${msg}`, 'error');
    } finally {
      setRenderBusy(false);
    }
  };

  const handlePlaySource = async () => {
    if (!activeItem || !studio) return;
    try {
      player.stop();
      const range =
        sel && totalFrames > 0
          ? { start: sel.start, end: sel.end, frames: totalFrames }
          : undefined;
      await player.playList([activeItem.artifact_id], 'single', range);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Wiedergabefehler', 'error');
    }
  };

  const handlePlayCandidate = async () => {
    if (!activeCandidate) return;
    try {
      player.stop();
      await player.playList([activeCandidate.artifact_id], 'single');
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Wiedergabefehler', 'error');
    }
  };

  const handleLoop = async () => {
    if (!activeCandidate) return;
    try {
      player.stop();
      await player.playList([activeCandidate.artifact_id], 'loop');
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Wiedergabefehler', 'error');
    }
  };

  const decisionLabel = activeCandidate?.decision === 'accepted'
    ? 'Akzeptiert'
    : activeCandidate?.decision === 'rejected'
      ? 'Abgelehnt'
      : activeCandidate?.decision === 'deferred'
        ? 'Zurückgestellt'
        : 'Ungeprüft';

  const handleAccept = async () => {
    if (!activeCandidate) return;
    try {
      await setDecision(activeCandidate, 'accepted', ackedWarnings);
      notify(`Akzeptiert: ${activeCandidate.name}`);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Entscheidung fehlgeschlagen', 'error');
    }
  };

  const handleReject = async () => {
    if (!activeCandidate) return;
    try {
      await setDecision(activeCandidate, 'rejected');
      notify(`Abgelehnt: ${activeCandidate.name}`);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Entscheidung fehlgeschlagen', 'error');
    }
  };

  const handleDefer = async () => {
    if (!activeCandidate) return;
    try {
      await setDecision(activeCandidate, 'deferred');
      notify(`Zurückgestellt: ${activeCandidate.name}`);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Entscheidung fehlgeschlagen', 'error');
    }
  };

  const handleKeyboard = (e: KeyboardEvent) => {
    if (e.defaultPrevented) return;
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    if (isTextInputFocused()) return;
    // Jeder geoeffnete Dialog - auch eine nicht-modale Bestaetigung wie die
    // Bulk-Bestaetigung - blockiert alle globalen Review-/Wiedergabetasten,
    // unabhaengig davon, wo der Fokus gerade liegt. Die Dialoge bringen die
    // benoetigten Fokus- oder Escape-Handler selbst mit.
    if (document.querySelector('[role="dialog"], [aria-modal="true"]')) return;
    const target = e.target;
    if (target instanceof HTMLElement && target.closest('button')) {
      if (e.key === ' ' || e.key === 'Enter') return;
    }
    const key = e.key;
    if (key === ' ' || key === 'Spacebar') {
      e.preventDefault();
      // Masterplan: Tastenwiederholung nur fuer Navigation/Seek. Eine
      // gehaltene Leertaste darf Play/Pause nicht mehrfach umschalten.
      if (e.repeat) return;
      if (player.isActive()) player.pause();
      else void player.resume();
      return;
    }
    if (!activeItem) return;

    if (key === 'Escape') {
      player.stop();
      return;
    }

    const openCandidates = state.candidates;
    const idx = openCandidates.findIndex((c) => c.candidate_id === activeCandidate?.candidate_id);
    if (key === 'ArrowDown' || key === 'ArrowRight') {
      e.preventDefault();
      if (openCandidates.length) {
        const next = openCandidates[idx < 0 ? 0 : Math.min(openCandidates.length - 1, idx + 1)];
        if (next) {
          // Die Variantenliste ist projektweit. Auch die Pfeiltasten müssen
          // die Quelle der neuen Variante aktivieren; sonst arbeiten Editor,
          // Vorschläge und Drafts mit der falschen Zuordnung.
          if (state.selectedAssignmentId !== next.assignment_id) {
            void selectItem(next.assignment_id);
          }
          selectCandidate(next.candidate_id);
        }
      }
      return;
    }
    if (key === 'ArrowUp' || key === 'ArrowLeft') {
      e.preventDefault();
      if (openCandidates.length) {
        const prev = openCandidates[idx < 0 ? 0 : Math.max(0, idx - 1)];
        if (prev) {
          if (state.selectedAssignmentId !== prev.assignment_id) {
            void selectItem(prev.assignment_id);
          }
          selectCandidate(prev.candidate_id);
        }
      }
      return;
    }

    if (e.repeat) return;

    const keyLower = key.toLowerCase();
    if (keyLower === 'a' && activeCandidate && activeCandidate.decision !== 'accepted') {
      if (activeCandidate.warnings.some((w) => !ackedWarnings.includes(w))) {
        notify('Alle Warnungen müssen vor dem Akzeptieren bestätigt werden', 'info');
        return;
      }
      e.preventDefault();
      void handleAccept();
    } else if (keyLower === 'd' && activeCandidate && activeCandidate.decision !== 'rejected') {
      e.preventDefault();
      void handleReject();
    } else if (keyLower === 's' && activeCandidate) {
      e.preventDefault();
      void handleDefer();
    }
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
      <section className="panel panel--center" aria-label="Editor">
        <EmptyState
          title="Keine Quelle ausgewählt"
          body="Importiere ein Video oder wähle links eine Quelle, um die Wellenform anzuzeigen."
        />
      </section>
    );
  }

  const playhead = state.playheadFrame;
  const sel = state.selection;

  return (
    <section className="panel panel--center" aria-label="Editor">
      <header className="panel__head">
        <h2>
          <Icon name="wave" size={16} /> {activeItem.basename}
        </h2>
        <span className="badge badge--muted">{formatRate(rate)}</span>
      </header>

      <div className="editor-strip">
        <div className="editor-strip__tc" aria-live="off">
          <span className="tc__label">Position</span>
          <code>{formatFrame(playhead, rate)}</code>
        </div>
        <div className="editor-strip__tc">
          <span className="tc__label">Start</span>
          <code>{formatFrame(sel?.start ?? null, rate)}</code>
        </div>
        <div className="editor-strip__tc">
          <span className="tc__label">Ende</span>
          <code>{formatFrame(sel?.end ?? null, rate)}</code>
        </div>
        <div className="editor-strip__tc">
          <span className="tc__label">Länge</span>
          <code>{sel ? formatFrame(sel.end - sel.start, rate) : '—'}</code>
        </div>
      </div>

      <div className="wavehost">
        {state.peaksLoading ? <BusyBar active label="Wellenform wird geladen …" /> : null}
        {state.peaksError ? (
          <div className="inline-error" role="alert">
            <Icon name="alert" size={14} />
            <span>{state.peaksError}</span>
          </div>
        ) : null}
        <Wave
          peaks={state.peaks}
          selection={sel}
          playhead={playheadSource && playbackArtifact === state.lastRender?.artifact_id ? playhead : playhead}
          totalFrames={totalFrames}
          onChange={handleSelection}
          onSeek={(f) => {
            setPlayhead(f);
          }}
          ariaLabel="Wellenform der aktiven Quelle"
        />
      </div>

      <div className="wave-actions">
        <button
          type="button"
          className="btn btn--sm"
          onClick={clearSelection}
          disabled={!sel}
        >
          Auswahl aufheben
        </button>
        <button
          type="button"
          className="btn btn--sm"
          onClick={resetSelectionToLastRender}
          disabled={!state.lastRender}
        >
          Auf letzte Variante
        </button>
        <span className="wave-actions__hint">
          Ziehen = Bereich wählen · Kante = Start/Ende · Doppelklick = Marker
        </span>
      </div>

      <div className="editor-grid">
        <NumberField
          label="Start (Frame)"
          value={sel?.start ?? 0}
          onChange={(v) => handleSelection({ start: v, end: Math.max(v + 1, sel?.end ?? v + 1) })}
          min={0}
          max={Math.max(0, totalFrames - 1)}
        />
        <NumberField
          label="Ende (exklusiv)"
          value={sel?.end ?? 1}
          onChange={(v) => handleSelection({ start: sel?.start ?? 0, end: v })}
          min={1}
          max={totalFrames}
        />
        <TextField
          label="Präfix"
          value={prefix}
          onChange={setPrefix}
          placeholder="optional"
        />
        <TextField
          label="Basisname"
          value={baseName}
          onChange={setBaseName}
          placeholder="optional"
        />
        <button
          type="button"
          className="btn btn--accent"
          onClick={() => void handleRender()}
          disabled={!sel || renderBusy || sel.end <= sel.start}
          data-testid="render"
        >
          <Icon name="render" size={14} />
          {renderBusy ? 'Rendere…' : 'Variante rendern'}
        </button>
      </div>

      {renderError ? (
        <div className="inline-error" role="alert">
          <Icon name="alert" size={14} />
          <span>{renderError}</span>
        </div>
      ) : null}

      <FormatControls value={format} onChange={setFormat} />

      <RevisionTools onListen={(id) => void player.playList([id], 'single')} />

      <div className="transport" role="toolbar" aria-label="Transport">
        <button
          type="button"
          className="btn"
          onClick={() => void handlePlaySource()}
          disabled={!activeItem.artifact_id}
          data-testid="play"
          aria-label="Quelle anhören"
        >
          <Icon name="play" size={14} />
          Quelle hören
        </button>
        <button
          type="button"
          className="btn"
          onClick={() => void handlePlayCandidate()}
          disabled={!activeCandidate}
        >
          <Icon name="play" size={14} />
          Variante hören
        </button>
        <button
          type="button"
          className="btn"
          onClick={() => void handleLoop()}
          disabled={!activeCandidate}
          aria-label="Variante in Schleife hören"
        >
          <Icon name="loop" size={14} />
          Loop
        </button>
        <button type="button" className="btn btn--ghost" onClick={() => player.pause()} aria-label="Pause">
          <Icon name="pause" size={14} />
          Pause
        </button>
        <button type="button" className="btn btn--ghost" onClick={() => player.stop()} aria-label="Stopp">
          <Icon name="stop" size={14} />
          Stop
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
            <span className="badge badge--muted">v{activeCandidate.state_version}</span>
          </div>
          <div className="candidate-detail__meta">
            <span>Frames {activeCandidate.start_frame.toLocaleString('de-DE')} – {activeCandidate.end_frame_exclusive.toLocaleString('de-DE')}</span>
          </div>
          {activeCandidate.warnings.length > 0 ? (
            <div className="warnbox" role="alert">
              <Icon name="alert" size={14} />
              <div>
                <strong>Qualitätswarnungen</strong>
                <ul>
                  {activeCandidate.warnings.map((w) => (
                    <li key={w}>
                      <label>
                        <input
                          type="checkbox"
                          checked={ackedWarnings.includes(w)}
                          onChange={(e) => toggleWarning(w, e.target.checked)}
                          data-testid={`ack-${w}`}
                        />
                        <code title={w}>{w === 'SEMANTIC_QUALITY_NOT_CHECKED' ? 'Klang bitte selbst prüfen' : w}</code>
                      </label>
                    </li>
                  ))}
                </ul>
                <p className="warnbox__hint">
                  Jede Warnung muss einzeln bestätigt werden. Die Bestätigungen gelten nur für diese Revision.
                </p>
              </div>
            </div>
          ) : null}
          <div className="candidate-detail__actions">
            <button
              type="button"
              className="btn btn--accent"
              onClick={() => void handleAccept()}
              data-testid="accept"
              disabled={activeCandidate.warnings.some((w) => !ackedWarnings.includes(w))}
              title={
                activeCandidate.warnings.some((w) => !ackedWarnings.includes(w))
                  ? 'Alle Warnungen müssen bestätigt werden'
                  : 'Variante akzeptieren'
              }
            >
              <Icon name="check" size={14} />
              Akzeptieren
            </button>
            <button
              type="button"
              className="btn btn--ghost"
              onClick={() => void handleReject()}
            >
              <Icon name="x" size={14} />
              Ablehnen
            </button>
            <button
              type="button"
              className="btn btn--ghost"
              onClick={() => void handleDefer()}
            >
              <Icon name="pause" size={14} />
              Zurückstellen
            </button>
            <button
              type="button"
              className="btn btn--ghost"
              onClick={() => selectCandidate(null)}
            >
              Auswahl aufheben
            </button>
          </div>
        </div>
      ) : (
        <div className="candidate-detail candidate-detail--empty">
          Noch keine Variante ausgewählt. Rechts eine Variante wählen oder eine neue rendern.
        </div>
      )}
    </section>
  );
}
