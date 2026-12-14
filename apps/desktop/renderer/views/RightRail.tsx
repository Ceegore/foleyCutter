import { useMemo } from 'react';
import { useStudioStore } from '../state/StudioStore';
import { Icon } from '../components/Icon';
import { EmptyState, BusyBar } from '../components/Busy';
import { formatFrameCompact } from '../components/Format';
import type { Candidate } from '../state/studio-api';

export function RightRail(): JSX.Element {
  const { state, selectCandidate, loadCandidates } = useStudioStore();
  const items = state.candidates;

  const stats = useMemo(() => {
    let unreviewed = 0;
    let accepted = 0;
    let rejected = 0;
    for (const c of items) {
      if (c.decision === 'accepted') accepted += 1;
      else if (c.decision === 'rejected') rejected += 1;
      else unreviewed += 1;
    }
    return { unreviewed, accepted, rejected, total: items.length };
  }, [items]);

  const renderRow = (c: Candidate) => {
    const active = c.candidate_id === state.selectedCandidateId;
    const seconds = c.rate > 0 ? (c.end_frame_exclusive - c.start_frame) / c.rate : 0;
    return (
      <li key={c.candidate_id}>
        <button
          type="button"
          className={`candidate-row ${active ? 'is-active' : ''} ${c.decision === 'rejected' ? 'is-rejected' : ''}`}
          onClick={() => selectCandidate(c.candidate_id)}
          aria-pressed={active}
        >
          <span className={`dot dot--${c.decision}`} aria-hidden="true" />
          <span className="candidate-row__name" title={c.name}>
            {c.name}
          </span>
          <span className="candidate-row__time">{seconds.toFixed(2)}s</span>
          <span className="candidate-row__frames">{formatFrameCompact(c.start_frame, c.rate)}</span>
          {c.warnings.length ? (
            <span className="candidate-row__warn" aria-label={`${c.warnings.length} Warnung(en)`}>
              <Icon name="alert" size={12} />
            </span>
          ) : null}
        </button>
      </li>
    );
  };

  return (
    <aside className="panel panel--right" aria-label="Varianten">
      <header className="panel__head">
        <h2>
          <Icon name="chevron" size={14} /> Varianten
        </h2>
        <button
          type="button"
          className="btn btn--sm btn--ghost"
          onClick={() => void loadCandidates()}
          disabled={state.candidatesLoading}
          aria-label="Varianten aktualisieren"
        >
          <Icon name="refresh" size={12} />
          Aktualisieren
        </button>
      </header>
      <div className="candidate-stats">
        <span title="Gesamt">{stats.total} gesamt</span>
        <span className="candidate-stats__dot candidate-stats__dot--open">{stats.unreviewed} offen</span>
        <span className="candidate-stats__dot candidate-stats__dot--ok">{stats.accepted} akzeptiert</span>
        <span className="candidate-stats__dot candidate-stats__dot--rej">{stats.rejected} abgelehnt</span>
      </div>
      {state.candidatesLoading ? (
        <BusyBar active label="Varianten laden …" />
      ) : state.candidatesError ? (
        <div className="inline-error" role="alert">
          <Icon name="alert" size={14} />
          <span>{state.candidatesError}</span>
        </div>
      ) : items.length === 0 ? (
        <EmptyState title="Keine Varianten" body="Rendere im Editor einen Bereich, um eine Variante zu erzeugen." />
      ) : (
        <ul className="candidate-list" role="list">
          {items.map(renderRow)}
        </ul>
      )}
    </aside>
  );
}
