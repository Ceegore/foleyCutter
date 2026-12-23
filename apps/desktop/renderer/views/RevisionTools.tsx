import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useEscapeClose } from '../state/useEscapeClose';
import { readStudio, type Candidate } from '../state/studio-api';
import { newMutationToken, useStudioStore } from '../state/StudioStore';
import { describeWarning } from '../state/errors';
import { hasKey, t } from '../i18n/index.ts';
import type { Recipe } from '../state/recipes';
import { formatTime, frameTitle } from '../state/timing';
import { Icon } from '../components/Icon';
import { InlineError } from '../components/InlineError';
import './revision.css';

interface ProposalListResult {
  candidate_id: string;
  current_revision_id: string | null;
  state_version: number;
  proposals: Candidate[];
}

interface AdoptResult {
  candidate_id: string;
  revision_id: string;
  state_version: number;
  artifact_id: string | null;
  proposal_id?: string;
  decision_id?: string | null;
}

interface CommitResult {
  candidate_id: string;
  revision_id: string;
  state_version: number;
  artifact_id: string | null;
  proposal_id?: string;
}

interface ProposalView {
  proposal_id: string | null;
  candidate_id: string;
  revision_id: string;
  revision_no: number | null;
  base_revision_id: string | null;
  state: string;
  is_current: boolean;
  start_frame: number;
  end_frame_exclusive: number;
  warnings: string[];
  decision: string;
  artifact_id: string | null;
}

/** Text zu einem Code der Engine; ein unbekannter Code bleibt lesbar stehen. */
function codeText(table: string, code: string): string {
  const key = `${table}.${code}`;
  return hasKey(key) ? t(key) : code;
}

const MAX_BASE_NAME = 120;
const MAX_PREFIX = 120;

function errText(err: unknown): string {
  if (err instanceof Error) return err.message;
  if (typeof err === 'string') return err;
  return t('editor.proposal.unknownError');
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isNonNegInt(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0;
}

function proposalOf(dto: Candidate): ProposalView {
  const raw = dto as unknown as Record<string, unknown>;
  const proposalId = typeof raw['proposal_id'] === 'string' ? raw['proposal_id'] : null;
  const revisionNo = typeof raw['revision_no'] === 'number' ? raw['revision_no'] : null;
  const baseRevisionId =
    typeof raw['base_revision_id'] === 'string' ? raw['base_revision_id'] : null;
  const state = typeof raw['proposal_state'] === 'string' ? raw['proposal_state'] : 'unknown';
  return {
    proposal_id: proposalId,
    candidate_id: dto.candidate_id,
    revision_id: dto.revision_id,
    revision_no: revisionNo,
    base_revision_id: baseRevisionId,
    state,
    is_current: raw['is_current'] === true,
    start_frame: dto.start_frame,
    end_frame_exclusive: dto.end_frame_exclusive,
    warnings: Array.isArray(dto.warnings) ? dto.warnings : [],
    decision: dto.decision,
    artifact_id: typeof dto.artifact_id === 'string' && dto.artifact_id ? dto.artifact_id : null,
  };
}

export default function RevisionTools({
  onListen,
  buildRecipe,
}: {
  onListen: (artifactId: string, startFrame: number) => void;
  /** Rezept aus den Formateinstellungen für den angegebenen Bereich. */
  buildRecipe: (start: number, end: number) => Promise<Recipe>;
}): JSX.Element {
  const studio = useMemo(() => readStudio(), []);
  const { state, getState, selectCandidate, loadCandidates, isAcked, setAcks } = useStudioStore();

  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const [mode, setMode] = useState<'existing' | 'new'>('existing');
  const [baseName, setBaseName] = useState('');
  const [prefix, setPrefix] = useState('');

  const [listState, setListState] = useState<ProposalListResult | null>(null);
  const [listLoading, setListLoading] = useState(false);

  const mountedRef = useRef(true);
  const listSeq = useRef(0);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const activeItem = useMemo(
    () => state.items.find((i) => i.assignment_id === state.selectedAssignmentId) ?? null,
    [state.items, state.selectedAssignmentId],
  );
  const activeCandidate = useMemo(
    () => state.candidates.find((c) => c.candidate_id === state.selectedCandidateId) ?? null,
    [state.candidates, state.selectedCandidateId],
  );

  // Ein Auswahlwechsel lässt den Dialog offen, leert aber seine Daten und
  // entwertet noch laufende Anfragen zur vorherigen Variante.
  useEffect(() => {
    listSeq.current += 1;
    setError(null);
    setListState(null);
    setListLoading(false);
  }, [activeItem?.assignment_id, activeCandidate?.candidate_id]);

  const loadProposals = useCallback(async () => {
    const candidateId = getState().selectedCandidateId;
    if (!studio || !candidateId) return;
    listSeq.current += 1;
    const seq = listSeq.current;
    setListLoading(true);
    setError(null);
    try {
      const res = (await studio.call('proposal.list', { candidate_id: candidateId })) as ProposalListResult;
      if (!mountedRef.current || seq !== listSeq.current) return;
      if (!isRecord(res) || res.candidate_id !== candidateId
        || !Array.isArray(res.proposals) || !isNonNegInt(res.state_version)) {
        throw new Error(t('editor.proposal.invalidList'));
      }
      const currentRevisionId =
        typeof res.current_revision_id === 'string' ? res.current_revision_id : null;
      setListState({
        candidate_id: res.candidate_id,
        current_revision_id: currentRevisionId,
        state_version: res.state_version,
        proposals: res.proposals.filter((p) => isRecord(p)),
      });
    } catch (err) {
      if (!mountedRef.current || seq !== listSeq.current) return;
      setListState(null);
      setError(errText(err));
    } finally {
      if (mountedRef.current && seq === listSeq.current) setListLoading(false);
    }
  }, [studio, getState]);

  useEffect(() => {
    if (!open || !studio || !activeCandidate) return;
    void loadProposals();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, activeCandidate?.candidate_id, studio]);

  const openPanel = useCallback(() => {
    setOpen(true);
    setError(null);
    setListState(null);
  }, []);

  const closePanel = useCallback(() => {
    if (busy) return;
    setOpen(false);
    setError(null);
  }, [busy]);

  useEscapeClose(open, closePanel, busy !== null);

  const createProposal = useCallback(async () => {
    if (!studio || !activeItem) return;
    if (!state.selection) {
      setError(t('editor.proposal.noRange'));
      return;
    }
    if (mode === 'existing' && !activeCandidate) {
      setError(t('editor.proposal.noClipForExisting'));
      return;
    }
    const trimmedBase = baseName.trim();
    const trimmedPrefix = prefix.trim();
    if (mode === 'new') {
      if (!trimmedBase) {
        setError(t('editor.proposal.baseNameMissing'));
        return;
      }
      if (trimmedBase.length > MAX_BASE_NAME) {
        setError(t('editor.proposal.baseNameTooLong'));
        return;
      }
    }
    if (trimmedPrefix.length > MAX_PREFIX) {
      setError(t('editor.proposal.prefixTooLong'));
      return;
    }
    setBusy('proposal-create');
    const before = getState().selectedCandidateId;
    setError(null);
    try {
      const { start, end } = state.selection;
      const recipe = await buildRecipe(start, end);
      const params: Record<string, unknown> = {
        assignment_id: activeItem.assignment_id,
        track_id: activeItem.track_id,
        start_frame: start,
        end_frame_exclusive: end,
        mutation_token: newMutationToken(),
        mode,
        origin: 'editor',
        recipe,
      };
      if (mode === 'existing' && activeCandidate) {
        params['candidate_id'] = activeCandidate.candidate_id;
        params['base_revision_id'] = activeCandidate.revision_id;
        params['expected_state_version'] = activeCandidate.state_version;
      }
      if (trimmedBase) params['base_name'] = trimmedBase;
      if (trimmedPrefix) params['prefix'] = trimmedPrefix;
      const res = (await studio.call('editor.commit', params)) as CommitResult;
      if (!mountedRef.current) return;
      await loadCandidates();
      if (mode === 'new' && res?.candidate_id && getState().selectedCandidateId === before) {
        // Der Auswahlwechsel lädt die Vorschläge der neuen Variante selbst.
        selectCandidate(res.candidate_id);
      } else {
        await loadProposals();
      }
    } catch (err) {
      if (!mountedRef.current) return;
      setError(errText(err));
    } finally {
      if (mountedRef.current) setBusy(null);
    }
  }, [
    studio,
    activeItem,
    activeCandidate,
    state.selection,
    mode,
    baseName,
    prefix,
    buildRecipe,
    getState,
    loadCandidates,
    selectCandidate,
    loadProposals,
  ]);

  const adopt = useCallback(
    async (prop: ProposalView, decision: 'accepted' | 'rejected' | 'deferred' | null) => {
      if (!studio || !prop.proposal_id || !listState) return;
      setBusy('adopt');
      setError(null);
      try {
        const ack =
          decision === 'accepted' ? prop.warnings.filter((w) => isAcked(prop, w)).sort() : [];
        const params: Record<string, unknown> = {
          proposal_id: prop.proposal_id,
          expected_state_version: listState.state_version,
          mutation_token: newMutationToken(),
        };
        if (decision) params['decision'] = decision;
        if (ack.length) params['ack'] = ack;
        const res = (await studio.call('proposal.adopt', params)) as AdoptResult;
        if (!mountedRef.current) return;
        if (!isRecord(res) || res.candidate_id !== prop.candidate_id
          || res.revision_id !== prop.revision_id || !isNonNegInt(res.state_version)) {
          throw new Error(t('editor.proposal.invalidAdopt'));
        }
        await loadCandidates();
        // Editorbereich auf die übernommene Fassung setzen, falls die Variante
        // noch gewählt ist.
        if (getState().selectedCandidateId === prop.candidate_id) selectCandidate(prop.candidate_id);
        await loadProposals();
        // Der Quell-Artifact und die Trackachse ändern sich bei der Adoption
        // nicht. Ein items/loaded-Refresh wuerde Kandidatenauswahl und
        // Editorbereich leeren; der Dialog verliert dann seine aktive Variante.
      } catch (err) {
        if (!mountedRef.current) return;
        setError(errText(err));
      } finally {
        if (mountedRef.current) setBusy(null);
      }
    },
    [studio, listState, isAcked, getState, selectCandidate, loadCandidates, loadProposals],
  );

  const dismiss = useCallback(
    async (prop: ProposalView) => {
      if (!studio || !prop.proposal_id || !listState) return;
      setBusy('dismiss');
      setError(null);
      try {
        const res = (await studio.call('proposal.dismiss', {
          proposal_id: prop.proposal_id,
          expected_state_version: listState.state_version,
          mutation_token: newMutationToken(),
        })) as AdoptResult;
        if (!mountedRef.current) return;
        if (!isRecord(res) || res.candidate_id !== prop.candidate_id
          || res.revision_id !== prop.revision_id || !isNonNegInt(res.state_version)) {
          throw new Error(t('editor.proposal.invalidDismiss'));
        }
        await loadCandidates();
        await loadProposals();
      } catch (err) {
        if (!mountedRef.current) return;
        setError(errText(err));
      } finally {
        if (mountedRef.current) setBusy(null);
      }
    },
    [studio, listState, loadCandidates, loadProposals],
  );

  const proposals = useMemo<ProposalView[]>(() => {
    if (!listState) return [];
    return listState.proposals.map(proposalOf);
  }, [listState]);

  const pending = useMemo(
    () => proposals.filter((p) => p.state === 'pending' || p.state === 'ready'),
    [proposals],
  );

  const canCreateProposal =
    !!studio && !!activeItem && !!state.selection && busy === null &&
    (mode === 'new' || !!activeCandidate);

  return (
    <div className="rv-root">
      <button
        type="button"
        className="btn btn--sm btn--ghost"
        onClick={openPanel}
        disabled={!studio || !activeItem}
        title={
          activeItem
            ? t('editor.proposal.manage')
            : t('editor.proposal.needSource')
        }
        aria-haspopup="dialog"
        aria-expanded={open}
        data-testid="revision-tools-trigger"
      >
        <Icon name="render" size={14} />
        {t('editor.proposal.title')}
      </button>

      {open && activeItem ? (
        <div
          className="rv-backdrop"
          role="presentation"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) closePanel();
          }}
        >
          <div
            className="rv-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="rv-title"
          >
            <header className="rv-head">
              <h2 id="rv-title">
                <Icon name="render" size={16} /> {t('editor.proposal.dialogTitle', { name: activeItem.basename })}
              </h2>
              <button
                type="button"
                className="btn btn--ghost btn--icon"
                onClick={closePanel}
                disabled={busy !== null}
                aria-label={t('editor.proposal.closeAria')}
              >
                <Icon name="close" size={14} />
              </button>
            </header>

            <div className="rv-body">
              {error ? <InlineError error={error} /> : null}

              <section className="rv-section" aria-labelledby="rv-create-title">
                <h3 id="rv-create-title" className="rv-title">
                  {t('editor.proposal.create')}
                </h3>
                <div className="rv-row">
                  <label className="rv-field">
                    <span className="field__label">{t('editor.proposal.target')}</span>
                    <select
                      value={mode}
                      onChange={(e) => setMode(e.target.value === 'new' ? 'new' : 'existing')}
                      disabled={busy !== null}
                      aria-label={t('editor.proposal.targetAria')}
                    >
                      <option value="existing">{t('editor.proposal.targetExisting')}</option>
                      <option value="new">{t('editor.proposal.targetNew')}</option>
                    </select>
                  </label>
                </div>
                <div className="rv-row">
                  <label className="rv-field rv-field--grow">
                    <span className="field__label">
                      {t(mode === 'new' ? 'editor.proposal.baseNameRequired' : 'editor.proposal.baseNameOptional')}
                    </span>
                    <input
                      type="text"
                      value={baseName}
                      onChange={(e) => setBaseName(e.target.value)}
                      maxLength={MAX_BASE_NAME}
                      disabled={busy !== null}
                      placeholder={t('editor.proposal.baseNameExample')}
                      aria-label={t('editor.baseName')}
                    />
                  </label>
                  <label className="rv-field">
                    <span className="field__label">{t('editor.prefix')}</span>
                    <input
                      type="text"
                      value={prefix}
                      onChange={(e) => setPrefix(e.target.value)}
                      maxLength={MAX_PREFIX}
                      disabled={busy !== null}
                      placeholder={t('editor.optional')}
                      aria-label={t('editor.proposal.prefixAria')}
                    />
                  </label>
                </div>
                <div className="rv-actions">
                  <button
                    type="button"
                    className="btn btn--sm btn--accent"
                    onClick={() => void createProposal()}
                    disabled={!canCreateProposal}
                    data-testid="proposal-create"
                    title={
                      mode === 'existing' && !activeCandidate
                        ? t('editor.proposal.needClip')
                        : t('editor.proposal.renderTitle')
                    }
                  >
                    <Icon name="render" size={14} />
                    {busy === 'proposal-create' ? t('editor.proposal.renderBusy') : t('editor.proposal.render')}
                  </button>
                  <span className="rv-hint">
                    {t('editor.proposal.createHint')}
                  </span>
                </div>
              </section>

              <section className="rv-section" aria-labelledby="rv-list-title">
                <div className="rv-headrow">
                  <h3 id="rv-list-title" className="rv-title">
                    {t('editor.proposal.title')}
                  </h3>
                  <button
                    type="button"
                    className="btn btn--sm btn--ghost"
                    onClick={() => void loadProposals()}
                    disabled={!activeCandidate || listLoading}
                  >
                    <Icon name="refresh" size={12} />
                    {t('editor.proposal.refresh')}
                  </button>
                </div>
                {!activeCandidate ? (
                  <p className="rv-hint">
                    {t('editor.proposal.noClip')}
                  </p>
                ) : listLoading && !listState ? (
                  <div className="rv-busy" role="status" aria-live="polite">
                    <span className="busybar__dot" />
                    <span>{t('editor.proposal.loading')}</span>
                  </div>
                ) : proposals.length === 0 ? (
                  <p className="rv-hint">{t('editor.proposal.empty')}</p>
                ) : (
                  <ul className="rv-list" role="list">
                    {proposals.map((prop) => {
                      const key = prop.proposal_id ?? `${prop.revision_id}`;
                      const missing = prop.warnings.filter((w) => !isAcked(prop, w));
                      const actionable =
                        (prop.state === 'pending' || prop.state === 'ready') && !!prop.proposal_id;
                      return (
                        <li key={key} className="rv-item">
                          <div className="rv-item__head">
                            <span className={`rv-state rv-state--${prop.state}`} data-state={prop.state}>
                              {codeText('editor.proposal.state', prop.state)}
                            </span>
                            {prop.revision_no != null ? (
                              <span className="rv-muted">{t('editor.proposal.revisionNo', { number: prop.revision_no })}</span>
                            ) : null}
                            {prop.is_current ? (
                              <span className="rv-badge">{t('editor.proposal.current')}</span>
                            ) : null}
                            <span className="rv-muted" data-state={prop.decision}>
                              {codeText('editor.decision', prop.decision)}
                            </span>
                          </div>
                          <div className="rv-item__meta">
                            <span
                              title={`${frameTitle(prop.start_frame)} – ${frameTitle(prop.end_frame_exclusive)}`}
                            >
                              {t('editor.clipSpan', {
                                length: formatTime(prop.end_frame_exclusive - prop.start_frame, activeItem.rate),
                                start: formatTime(prop.start_frame, activeItem.rate),
                                end: formatTime(prop.end_frame_exclusive, activeItem.rate),
                              })}
                            </span>
                          </div>
                          <div className="rv-item__row">
                            <button
                              type="button"
                              className="btn btn--sm btn--ghost"
                              onClick={() => prop.artifact_id && onListen(prop.artifact_id, prop.start_frame)}
                              disabled={!prop.artifact_id}
                              aria-label={t('editor.proposal.listenAria')}
                              title={t('editor.proposal.listenTitle')}
                            >
                              <Icon name="play" size={12} />
                              {t('editor.proposal.listen')}
                            </button>
                          </div>
                          {prop.warnings.length > 0 ? (
                            <div className="rv-warn" role="note">
                              <Icon name="alert" size={12} />
                              <div>
                                <strong>{t('editor.proposal.warnings')}</strong>
                                <ul>
                                  {prop.warnings.map((w) => (
                                    <li key={w}>
                                      <label>
                                        <input
                                          type="checkbox"
                                          checked={isAcked(prop, w)}
                                          disabled={!actionable || busy !== null}
                                          onChange={(e) => setAcks(prop, [w], e.target.checked)}
                                        />
                                        <span title={w}>{describeWarning(w)}</span>
                                      </label>
                                    </li>
                                  ))}
                                </ul>
                              </div>
                            </div>
                          ) : null}
                          {actionable ? (
                            <div className="rv-item__actions">
                              <button
                                type="button"
                                className="btn btn--sm btn--accent"
                                onClick={() => void adopt(prop, 'accepted')}
                                disabled={busy !== null || missing.length > 0}
                                title={
                                  missing.length > 0
                                    ? t('editor.proposal.applyAcceptBlocked')
                                    : t('editor.proposal.applyAcceptTitle')
                                }
                              >
                                <Icon name="check" size={12} />
                                {t('editor.proposal.applyAccept')}
                              </button>
                              <button
                                type="button"
                                className="btn btn--sm"
                                onClick={() => void adopt(prop, null)}
                                disabled={busy !== null}
                                title={t('editor.proposal.applyOnlyTitle')}
                              >
                                {t('editor.proposal.applyOnly')}
                              </button>
                              <button
                                type="button"
                                className="btn btn--sm btn--ghost"
                                onClick={() => void dismiss(prop)}
                                disabled={busy !== null}
                              >
                                <Icon name="x" size={12} />
                                {t('editor.proposal.dismiss')}
                              </button>
                            </div>
                          ) : null}
                        </li>
                      );
                    })}
                  </ul>
                )}
                {pending.length > 0 ? (
                  <p className="rv-hint">
                    {t('editor.proposal.openCount', { count: pending.length })}
                  </p>
                ) : null}
              </section>
            </div>

            <footer className="rv-foot">
              <button
                type="button"
                className="btn btn--ghost"
                onClick={closePanel}
                disabled={busy !== null}
              >
                {t('editor.proposal.close')}
              </button>
            </footer>
          </div>
        </div>
      ) : null}
    </div>
  );
}

