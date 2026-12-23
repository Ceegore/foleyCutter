import { memo } from 'react';
import { ClipThumb } from '../components/ClipThumb';
import { Icon } from '../components/Icon';
import { describeWarning } from '../state/errors';
import { t } from '../i18n/index.ts';
import { useLang } from '../i18n/useLang.ts';
import type { Candidate, Studio } from '../state/studio-api';
import type { Decision } from '../state/StudioStore';
import { ackKey } from '../state/StudioState';
import { formatTime, frameTitle } from '../state/timing';

interface CandidateRowProps {
  candidate: Candidate;
  active: boolean;
  marked: boolean;
  acks: Readonly<Record<string, true>>;
  studio: Studio | undefined;
  sourceArtifactId: string | null;
  onSelect(c: Candidate): void;
  onPlay(c: Candidate): void;
  onMark(id: string): void;
  onAck(c: Candidate, codes: readonly string[], on: boolean): void;
  onDecide(c: Candidate, decision: Decision): void;
}

/** Eine Zeile der Variantenliste; memo, damit Ziehen in der Wellenform nicht alle Zeilen rendert. */
export const CandidateRow = memo(function CandidateRow({
  candidate: c,
  active,
  marked,
  acks,
  studio,
  sourceArtifactId,
  onSelect,
  onPlay,
  onMark,
  onAck,
  onDecide,
}: CandidateRowProps): JSX.Element {
  // memo: ohne eigenes Abo bliebe die Zeile nach einem Sprachwechsel alt.
  useLang();
  const isAcked = (code: string) => acks[ackKey(c.revision_id, code)] === true;
  const ackedCount = c.warnings.filter(isAcked).length;
  const ackAll = ackedCount === c.warnings.length;
  return (
    <li className="rr-row" data-candidate-id={c.candidate_id}>
      <span className="rr-row__mark">
        <input
          type="checkbox"
          checked={marked}
          onChange={() => onMark(c.candidate_id)}
          aria-label={t('review.rowMarkAria', { name: c.name })}
        />
      </span>
      <button
        type="button"
        className={`candidate-row ${active ? 'is-active' : ''} ${c.decision === 'rejected' ? 'is-rejected' : ''}`}
        onClick={() => onSelect(c)}
        aria-pressed={active}
      >
        <span className={`dot dot--${c.decision}`} aria-hidden="true" />
        <span className="candidate-row__name" title={c.name}>
          {c.name}
        </span>
        <ClipThumb studio={studio} candidate={c} sourceArtifactId={sourceArtifactId} />
        <span className="candidate-row__time" title={frameTitle(c.end_frame_exclusive - c.start_frame)}>
          {formatTime(c.end_frame_exclusive - c.start_frame, c.rate)}
        </span>
        <span
          className="candidate-row__frames"
          title={t('review.rowPosition', { position: frameTitle(c.start_frame) })}
        >
          @ {formatTime(c.start_frame, c.rate)}
        </span>
        {c.warnings.length ? (
          <span
            className="candidate-row__warn"
            aria-label={t('review.rowWarnings', { count: c.warnings.length })}
            title={c.warnings.map(describeWarning).join(', ')}
          >
            <Icon name="alert" size={12} />
            <span className="rr-warn-count">{c.warnings.length}</span>
          </span>
        ) : null}
      </button>
      <button
        type="button"
        className="rr-play"
        onClick={() => onPlay(c)}
        aria-label={t('review.rowPlayAria', { name: c.name })}
        title={t('review.rowPlayTitle')}
        data-testid={`rr-play-${c.candidate_id}`}
      >
        <Icon name="play" size={12} />
      </button>
      {c.warnings.length > 0 ? (
        <div className="rr-warn-panel">
          <div className="rr-warn-panel__head">
            <span>
              {t('review.rowWarningsAcked', { count: c.warnings.length, acked: ackedCount })}
            </span>
            <label className="rr-ack-all">
              <input
                type="checkbox"
                checked={ackAll}
                onChange={() => onAck(c, c.warnings, !ackAll)}
                aria-label={t('review.rowAckAllAria', { name: c.name })}
              />
              <span>{t('review.rowAckAll')}</span>
            </label>
          </div>
          <ul className="rr-warn-list">
            {c.warnings.map((w) => (
              <li key={w}>
                <label>
                  <input
                    type="checkbox"
                    checked={isAcked(w)}
                    onChange={(e) => onAck(c, [w], e.target.checked)}
                    aria-label={t('review.rowAckAria', { warning: describeWarning(w), name: c.name })}
                  />
                  <span className="rr-warn-text" title={w}>
                    {describeWarning(w)}
                  </span>
                </label>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <div className="rr-row__actions">
        <button
          type="button"
          className="btn btn--sm btn--ghost rr-action rr-action--ok"
          onClick={() => onDecide(c, 'accepted')}
          disabled={!ackAll}
          title={ackAll ? t('review.acceptTitle') : t('review.acceptBlocked')}
        >
          <Icon name="check" size={12} />
          {t('review.accept')}
        </button>
        <button
          type="button"
          className="btn btn--sm btn--ghost rr-action rr-action--bad"
          onClick={() => onDecide(c, 'rejected')}
          title={t('review.rejectTitle')}
        >
          <Icon name="x" size={12} />
          {t('review.reject')}
        </button>
        <button
          type="button"
          className="btn btn--sm btn--ghost rr-action rr-action--neutral"
          onClick={() => onDecide(c, 'deferred')}
          title={t('review.deferTitle')}
        >
          <Icon name="pause" size={12} />
          {t('review.defer')}
        </button>
      </div>
    </li>
  );
});
