import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useEscapeClose } from '../state/useEscapeClose';
import { readStudio, type Candidate } from '../state/studio-api';
import { useStudioStore } from '../state/StudioStore';
import { Icon } from '../components/Icon';
import './revision.css';

interface DraftDTO {
  draft_id: string;
  assignment_id: string;
  candidate_id: string | null;
  base_revision_id: string | null;
  track_id: string;
  start_frame: number;
  end_frame_exclusive: number;
  loop: unknown;
  state_version: number;
  updated_at: string;
}

interface DraftEnvelope {
  draft: DraftDTO | null;
}

interface SaveDraftResult {
  draft_id: string;
  assignment_id: string;
  candidate_id: string | null;
  base_revision_id: string | null;
  track_id: string;
  start_frame: number;
  end_frame_exclusive: number;
  loop: unknown;
  state_version: number;
}

interface ResetDraftResult {
  draft_id: string;
  deleted: boolean;
}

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

const MAX_BASE_NAME = 120;
const MAX_PREFIX = 120;

function errText(err: unknown): string {
  if (err instanceof Error) return err.message;
  if (typeof err === 'string') return err;
  return 'Unbekannter Fehler';
}

async function newMutationToken(): Promise<string> {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isNonNegInt(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0;
}

function isPosInt(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value > 0;
}

function parseDraftOrNull(raw: unknown): DraftDTO | null {
  if (raw === null || raw === undefined) return null;
  if (!isRecord(raw)) throw new Error('Ungültige Entwurfsantwort');
  const { draft_id, assignment_id, track_id, start_frame, end_frame_exclusive, state_version } = raw;
  if (typeof draft_id !== 'string' || !draft_id) throw new Error('Ungültige Entwurfsantwort');
  if (typeof assignment_id !== 'string' || !assignment_id)
    throw new Error('Ungültige Entwurfsantwort');
  if (typeof track_id !== 'string' || !track_id) throw new Error('Ungültige Entwurfsantwort');
  if (!isNonNegInt(start_frame) || !isPosInt(end_frame_exclusive) || end_frame_exclusive <= start_frame)
    throw new Error('Ungültiger Entwurfsbereich');
  if (!isNonNegInt(state_version) || state_version < 1)
    throw new Error('Ungültige Entwurfsversion');
  return {
    draft_id,
    assignment_id,
    candidate_id: typeof raw['candidate_id'] === 'string' ? raw['candidate_id'] : null,
    base_revision_id:
      typeof raw['base_revision_id'] === 'string' ? raw['base_revision_id'] : null,
    track_id,
    start_frame,
    end_frame_exclusive,
    loop: raw['loop'] ?? null,
    state_version,
    updated_at: typeof raw['updated_at'] === 'string' ? raw['updated_at'] : '',
  };
}

function parseSaveDraftResult(raw: unknown): SaveDraftResult {
  if (!isRecord(raw)) throw new Error('Ungültige Entwurfsantwort');
  const dto = parseDraftOrNull(raw);
  if (!dto) throw new Error('Ungültige Entwurfsantwort');
  return {
    draft_id: dto.draft_id,
    assignment_id: dto.assignment_id,
    candidate_id: dto.candidate_id,
    base_revision_id: dto.base_revision_id,
    track_id: dto.track_id,
    start_frame: dto.start_frame,
    end_frame_exclusive: dto.end_frame_exclusive,
    loop: dto.loop,
    state_version: dto.state_version,
  };
}

function proposalOf(dto: Candidate): ProposalView {
  const raw = dto as unknown as Record<string, unknown>;
  const proposalId = typeof raw['proposal_id'] === 'string' ? raw['proposal_id'] : null;
  const revisionNo = typeof raw['revision_no'] === 'number' ? raw['revision_no'] : null;
  const baseRevisionId =
    typeof raw['base_revision_id'] === 'string' ? raw['base_revision_id'] : null;
  const state = typeof raw['proposal_state'] === 'string' ? raw['proposal_state'] : 'unbekannt';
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

function fmtFrames(start: number, end: number, rate: number): string {
  if (rate > 0) {
    const secs = (end - start) / rate;
    return `${secs.toFixed(2)} s · ${start.toLocaleString('de-DE')}–${end.toLocaleString('de-DE')} f`;
  }
  return `${start.toLocaleString('de-DE')}–${end.toLocaleString('de-DE')} f`;
}

export default function RevisionTools({
  onListen,
}: {
  onListen: (id: string) => void;
}): JSX.Element {
  const studio = useMemo(() => readStudio(), []);
  const { state, selectCandidate, loadCandidates, setSelection } = useStudioStore();

  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const [draft, setDraft] = useState<DraftDTO | null>(null);
  const [draftLoadedFor, setDraftLoadedFor] = useState<string | null>(null);

  const [mode, setMode] = useState<'existing' | 'new'>('existing');
  const [origin, setOrigin] = useState<'editor' | 'manual'>('editor');
  const [baseName, setBaseName] = useState('');
  const [prefix, setPrefix] = useState('');

  const [listState, setListState] = useState<ProposalListResult | null>(null);
  const [listLoading, setListLoading] = useState(false);
  const [ackByProposal, setAckByProposal] = useState<Record<string, string[]>>({});

  const mountedRef = useRef(true);
  const loadedDraftRef = useRef<DraftDTO | null>(null);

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

  // Achtung: Ein Blatt-/Auswahlwechsel soll den Dialog nicht automatisch
  // verlassen, aber die pro Aufgabe geltenden Daten leeren.
  useEffect(() => {
    setError(null);
    setListState(null);
    setAckByProposal({});
    setDraft(null);
    setDraftLoadedFor(null);
    loadedDraftRef.current = null;
  }, [activeItem?.assignment_id, activeCandidate?.candidate_id]);

  const draftScopeKey = activeItem
    ? `${activeItem.assignment_id}:${activeCandidate?.candidate_id ?? ''}`
    : null;

  const loadDraft = useCallback(
    async (scopeKey: string, withBusy = true): Promise<DraftDTO | null> => {
      if (!studio || !activeItem) return null;
      if (withBusy) setBusy('draft-load');
      setError(null);
      try {
        const params: Record<string, unknown> = {
          assignment_id: activeItem.assignment_id,
        };
        if (activeCandidate) params['candidate_id'] = activeCandidate.candidate_id;
        const res = (await studio.call('editor.get_draft', params)) as DraftEnvelope;
        if (!mountedRef.current) return null;
        const d = parseDraftOrNull(res?.draft);
        if (d && (d.assignment_id !== activeItem.assignment_id
          || (activeCandidate && d.candidate_id !== activeCandidate.candidate_id))) {
          throw new Error('Entwurf passt nicht zur aktuellen Auswahl');
        }
        loadedDraftRef.current = d;
        setDraft(d);
        setDraftLoadedFor(scopeKey);
        return d;
      } catch (err) {
        if (!mountedRef.current) return null;
        setError(errText(err));
        return null;
      } finally {
        if (mountedRef.current && withBusy) setBusy(null);
      }
    },
    [studio, activeItem, activeCandidate],
  );

  // Draft bewusst erst beim Öffnen laden und nicht bei jedem Render.
  useEffect(() => {
    if (!open || !studio || !activeItem || !draftScopeKey) return;
    if (draftLoadedFor === draftScopeKey) return;
    void loadDraft(draftScopeKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, draftScopeKey, studio, activeItem]);

  const loadProposals = useCallback(async () => {
    if (!studio || !activeCandidate) return;
    setListLoading(true);
    setError(null);
    try {
      const res = (await studio.call('proposal.list', {
        candidate_id: activeCandidate.candidate_id,
      })) as ProposalListResult;
      if (!mountedRef.current) return;
      if (!isRecord(res) || res.candidate_id !== activeCandidate.candidate_id
        || !Array.isArray(res.proposals) || !isNonNegInt(res.state_version)) {
        throw new Error('Ungültige Vorschlagsliste');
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
      if (!mountedRef.current) return;
      setListState(null);
      setError(errText(err));
    } finally {
      if (mountedRef.current) setListLoading(false);
    }
  }, [studio, activeCandidate]);

  useEffect(() => {
    if (!open || !studio || !activeCandidate) return;
    void loadProposals();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, activeCandidate?.candidate_id, studio]);

  const openPanel = useCallback(() => {
    setOpen(true);
    setError(null);
    setDraft(null);
    setDraftLoadedFor(null);
    loadedDraftRef.current = null;
    setListState(null);
    setAckByProposal({});
  }, []);

  const closePanel = useCallback(() => {
    if (busy) return;
    setOpen(false);
    setError(null);
  }, [busy]);

  useEscapeClose(open, closePanel, busy !== null);

  const saveDraft = useCallback(async () => {
    if (!studio || !activeItem) return;
    if (!state.selection) {
      setError('Kein Bereich gewählt – Start/Ende im Editor festlegen.');
      return;
    }
    setBusy('draft-save');
    setError(null);
    try {
      const token = await newMutationToken();
      const knownDraft = loadedDraftRef.current;
      const params: Record<string, unknown> = {
        assignment_id: activeItem.assignment_id,
        track_id: activeItem.track_id,
        start_frame: state.selection.start,
        end_frame_exclusive: state.selection.end,
        expected_state_version: knownDraft ? knownDraft.state_version : 0,
        mutation_token: token,
      };
      if (activeCandidate) {
        params['candidate_id'] = activeCandidate.candidate_id;
        const baseRev = activeCandidate.revision_id;
        params['base_revision_id'] = baseRev;
      }
      const res = parseSaveDraftResult(await studio.call('editor.save_draft', params));
      if (!mountedRef.current) return;
      if (res.assignment_id !== activeItem.assignment_id) {
        throw new Error('Entwurfsantwort passt nicht zur Aufgabe');
      }
      if (activeCandidate && res.candidate_id !== activeCandidate.candidate_id) {
        throw new Error('Entwurfsantwort passt nicht zur Variante');
      }
      const next: DraftDTO = {
        draft_id: res.draft_id,
        assignment_id: res.assignment_id,
        candidate_id: res.candidate_id,
        base_revision_id: res.base_revision_id,
        track_id: res.track_id,
        start_frame: res.start_frame,
        end_frame_exclusive: res.end_frame_exclusive,
        loop: res.loop ?? null,
        state_version: res.state_version,
        updated_at: '',
      };
      loadedDraftRef.current = next;
      setDraft(next);
      setDraftLoadedFor(draftScopeKey);
    } catch (err) {
      if (!mountedRef.current) return;
      setError(errText(err));
    } finally {
      if (mountedRef.current) setBusy(null);
    }
  }, [studio, activeItem, activeCandidate, state.selection, draftScopeKey]);

  const loadDraftClick = useCallback(async () => {
    if (!activeItem || !draftScopeKey) return;
    const d = await loadDraft(draftScopeKey);
    if (d) {
      // Ein gespeicherter Entwurf stellt den Bereich nach einem Absturz
      // wieder her; erst der ausdrueckliche Klick auf "Laden" uebernimmt ihn.
      setDraft(d);
      setSelection(d.start_frame, d.end_frame_exclusive);
    }
  }, [activeItem, draftScopeKey, loadDraft, setSelection]);

  const resetDraft = useCallback(async () => {
    if (!studio || !activeItem || !draft) return;
    setBusy('draft-reset');
    setError(null);
    try {
      const token = await newMutationToken();
      const params: Record<string, unknown> = {
        assignment_id: activeItem.assignment_id,
        expected_state_version: draft.state_version,
        mutation_token: token,
      };
      if (activeCandidate) params['candidate_id'] = activeCandidate.candidate_id;
      const res = (await studio.call('editor.reset', params)) as ResetDraftResult;
      if (!mountedRef.current) return;
      if (!isRecord(res) || typeof res.deleted !== 'boolean' || typeof res.draft_id !== 'string') {
        throw new Error('Ungültige Antwort beim Zurücksetzen');
      }
      if (res.draft_id !== draft.draft_id) {
        throw new Error('Zurückgesetzter Entwurf passt nicht zur Sitzung');
      }
      if (res.deleted) {
        loadedDraftRef.current = null;
        setDraft(null);
      }
    } catch (err) {
      if (!mountedRef.current) return;
      setError(errText(err));
    } finally {
      if (mountedRef.current) setBusy(null);
    }
  }, [studio, activeItem, activeCandidate, draft]);

  const createProposal = useCallback(async () => {
    if (!studio || !activeItem) return;
    if (!state.selection) {
      setError('Kein Bereich gewählt – Start/Ende im Editor festlegen.');
      return;
    }
    if (mode === 'existing' && !activeCandidate) {
      setError('Für eine bestehende Variante zuerst rechts eine Variante wählen.');
      return;
    }
    const trimmedBase = baseName.trim();
    const trimmedPrefix = prefix.trim();
    if (mode === 'new') {
      if (!trimmedBase) {
        setError('Basisname für eine neue Variante erforderlich.');
        return;
      }
      if (trimmedBase.length > MAX_BASE_NAME) {
        setError('Basisname zu lang.');
        return;
      }
    }
    if (trimmedPrefix.length > MAX_PREFIX) {
      setError('Präfix zu lang.');
      return;
    }
    setBusy('proposal-create');
    setError(null);
    try {
      const token = await newMutationToken();
      const params: Record<string, unknown> = {
        assignment_id: activeItem.assignment_id,
        track_id: activeItem.track_id,
        start_frame: state.selection.start,
        end_frame_exclusive: state.selection.end,
        mutation_token: token,
        mode,
        origin,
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
      if (mode === 'new' && res?.candidate_id) {
        selectCandidate(res.candidate_id);
      }
      await loadProposals();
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
    origin,
    baseName,
    prefix,
    loadCandidates,
    selectCandidate,
    loadProposals,
  ]);

  const toggleAck = useCallback((proposalId: string, code: string, checked: boolean) => {
    setAckByProposal((prev) => {
      const current = new Set(prev[proposalId] ?? []);
      if (checked) current.add(code);
      else current.delete(code);
      return { ...prev, [proposalId]: Array.from(current) };
    });
  }, []);

  const adopt = useCallback(
    async (prop: ProposalView, decision: 'accepted' | 'rejected' | 'deferred' | null) => {
      if (!studio || !prop.proposal_id || !listState) return;
      setBusy('adopt');
      setError(null);
      try {
        const token = await newMutationToken();
        const ack =
          decision === 'accepted' ? (ackByProposal[prop.proposal_id] ?? []).slice().sort() : [];
        const params: Record<string, unknown> = {
          proposal_id: prop.proposal_id,
          expected_state_version: listState.state_version,
          mutation_token: token,
        };
        if (decision) params['decision'] = decision;
        if (ack.length) params['ack'] = ack;
        const res = (await studio.call('proposal.adopt', params)) as AdoptResult;
        if (!mountedRef.current) return;
        if (!isRecord(res) || res.candidate_id !== prop.candidate_id
          || res.revision_id !== prop.revision_id || !isNonNegInt(res.state_version)) {
          throw new Error('Ungültige Antwort beim Übernehmen');
        }
        await loadCandidates();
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
    [studio, listState, ackByProposal, loadCandidates, loadProposals],
  );

  const dismiss = useCallback(
    async (prop: ProposalView) => {
      if (!studio || !prop.proposal_id || !listState) return;
      setBusy('dismiss');
      setError(null);
      try {
        const token = await newMutationToken();
        const res = (await studio.call('proposal.dismiss', {
          proposal_id: prop.proposal_id,
          expected_state_version: listState.state_version,
          mutation_token: token,
        })) as AdoptResult;
        if (!mountedRef.current) return;
        if (!isRecord(res) || res.candidate_id !== prop.candidate_id
          || res.revision_id !== prop.revision_id || !isNonNegInt(res.state_version)) {
          throw new Error('Ungültige Antwort beim Verwerfen');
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

  const canSaveDraft = !!studio && !!activeItem && !!state.selection && busy === null;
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
            ? 'Entwurf und Vorschläge verwalten'
            : 'Zuerst eine Quelle auswählen'
        }
        aria-haspopup="dialog"
        aria-expanded={open}
        data-testid="revision-tools-trigger"
      >
        <Icon name="render" size={14} />
        Vorschläge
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
                <Icon name="render" size={16} /> Vorschläge – {activeItem.basename}
              </h2>
              <button
                type="button"
                className="btn btn--ghost btn--icon"
                onClick={closePanel}
                disabled={busy !== null}
                aria-label="Vorschlagsdialog schließen"
              >
                <Icon name="close" size={14} />
              </button>
            </header>

            <div className="rv-body">
              {error ? (
                <div className="inline-error" role="alert">
                  <Icon name="alert" size={14} />
                  <span>{error}</span>
                </div>
              ) : null}

              <section className="rv-section" aria-labelledby="rv-draft-title">
                <h3 id="rv-draft-title" className="rv-title">
                  Editor-Entwurf
                </h3>
                <div className="rv-row">
                  <button
                    type="button"
                    className="btn btn--sm"
                    onClick={() => void saveDraft()}
                    disabled={!canSaveDraft}
                    data-testid="draft-save"
                    title={state.selection ? 'Bereich als Entwurf speichern' : 'Kein Bereich gewählt'}
                  >
                    Speichern
                  </button>
                  <button
                    type="button"
                    className="btn btn--sm"
                    onClick={() => void loadDraftClick()}
                    disabled={busy !== null}
                    data-testid="draft-load"
                  >
                    Laden
                  </button>
                  <button
                    type="button"
                    className="btn btn--sm btn--ghost"
                    onClick={() => void resetDraft()}
                    disabled={!draft || busy !== null}
                    data-testid="draft-reset"
                  >
                    Zurücksetzen
                  </button>
                </div>
                {draft ? (
                  <div className="rv-meta">
                    <span>
                      Entwurf: {fmtFrames(draft.start_frame, draft.end_frame_exclusive, activeItem.rate)}
                    </span>
                    <span className="rv-muted">v{draft.state_version}</span>
                    <span className="rv-muted">
                      {draft.candidate_id ? 'Variante' : 'ohne Variante'}
                    </span>
                  </div>
                ) : (
                  <p className="rv-hint">Kein gespeicherter Entwurf für diese Auswahl.</p>
                )}
              </section>

              <section className="rv-section" aria-labelledby="rv-create-title">
                <h3 id="rv-create-title" className="rv-title">
                  Vorschlag erstellen
                </h3>
                <div className="rv-row">
                  <label className="rv-field">
                    <span className="field__label">Ziel</span>
                    <select
                      value={mode}
                      onChange={(e) => setMode(e.target.value === 'new' ? 'new' : 'existing')}
                      disabled={busy !== null}
                      aria-label="Vorschlagziel"
                    >
                      <option value="existing">Bestehende Variante</option>
                      <option value="new">Neue Variante</option>
                    </select>
                  </label>
                  <label className="rv-field">
                    <span className="field__label">Herkunft</span>
                    <select
                      value={origin}
                      onChange={(e) => setOrigin(e.target.value === 'manual' ? 'manual' : 'editor')}
                      disabled={busy !== null}
                      aria-label="Herkunft des Vorschlags"
                    >
                      <option value="editor">Editor</option>
                      <option value="manual">Manuell</option>
                    </select>
                  </label>
                </div>
                <div className="rv-row">
                  <label className="rv-field rv-field--grow">
                    <span className="field__label">
                      Basisname {mode === 'new' ? '(Pflicht)' : '(optional)'}
                    </span>
                    <input
                      type="text"
                      value={baseName}
                      onChange={(e) => setBaseName(e.target.value)}
                      maxLength={MAX_BASE_NAME}
                      disabled={busy !== null}
                      placeholder="z. B. tuer_knall"
                      aria-label="Basisname"
                    />
                  </label>
                  <label className="rv-field">
                    <span className="field__label">Präfix</span>
                    <input
                      type="text"
                      value={prefix}
                      onChange={(e) => setPrefix(e.target.value)}
                      maxLength={MAX_PREFIX}
                      disabled={busy !== null}
                      placeholder="optional"
                      aria-label="Namenspräfix"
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
                        ? 'Zuerst eine Variante wählen'
                        : 'Neue Revision als Vorschlag anlegen'
                    }
                  >
                    <Icon name="render" size={14} />
                    {busy === 'proposal-create' ? 'Rendere …' : 'Vorschlag rendern'}
                  </button>
                  <span className="rv-hint">
                    Der aktive Stand bleibt bis zur ausdrücklichen Übernahme erhalten.
                  </span>
                </div>
              </section>

              <section className="rv-section" aria-labelledby="rv-list-title">
                <div className="rv-headrow">
                  <h3 id="rv-list-title" className="rv-title">
                    Vorschläge
                  </h3>
                  <button
                    type="button"
                    className="btn btn--sm btn--ghost"
                    onClick={() => void loadProposals()}
                    disabled={!activeCandidate || listLoading}
                  >
                    <Icon name="refresh" size={12} />
                    Aktualisieren
                  </button>
                </div>
                {!activeCandidate ? (
                  <p className="rv-hint">
                    Keine Variante ausgewählt – Vorschläge sind an eine Variante gebunden.
                  </p>
                ) : listLoading && !listState ? (
                  <div className="rv-busy" role="status" aria-live="polite">
                    <span className="busybar__dot" />
                    <span>Vorschläge laden …</span>
                  </div>
                ) : proposals.length === 0 ? (
                  <p className="rv-hint">Noch keine Vorschläge für diese Variante.</p>
                ) : (
                  <ul className="rv-list" role="list">
                    {proposals.map((prop) => {
                      const key = prop.proposal_id ?? `${prop.revision_id}`;
                      const acked = prop.proposal_id ? (ackByProposal[prop.proposal_id] ?? []) : [];
                      const missing = prop.warnings.filter((w) => !acked.includes(w));
                      const actionable =
                        (prop.state === 'pending' || prop.state === 'ready') && !!prop.proposal_id;
                      return (
                        <li key={key} className="rv-item">
                          <div className="rv-item__head">
                            <span className={`rv-state rv-state--${prop.state}`}>{prop.state}</span>
                            {prop.revision_no != null ? (
                              <span className="rv-muted">Rev. {prop.revision_no}</span>
                            ) : null}
                            {prop.is_current ? (
                              <span className="rv-badge">aktiv</span>
                            ) : null}
                            <span className="rv-muted">{prop.decision}</span>
                          </div>
                          <div className="rv-item__meta">
                            <span>{fmtFrames(prop.start_frame, prop.end_frame_exclusive, activeItem.rate)}</span>
                          </div>
                          <div className="rv-item__row">
                            <button
                              type="button"
                              className="btn btn--sm btn--ghost"
                              onClick={() => prop.artifact_id && onListen(prop.artifact_id)}
                              disabled={!prop.artifact_id}
                              aria-label="Vorschlag anhören"
                              title="Revision anhören"
                            >
                              <Icon name="play" size={12} />
                              Anhören
                            </button>
                          </div>
                          {prop.warnings.length > 0 ? (
                            <div className="rv-warn" role="note">
                              <Icon name="alert" size={12} />
                              <div>
                                <strong>Qualitätswarnungen (Bestätigung nötig)</strong>
                                <ul>
                                  {prop.warnings.map((w) => (
                                    <li key={w}>
                                      <label>
                                        <input
                                          type="checkbox"
                                          checked={acked.includes(w)}
                                          disabled={!actionable || busy !== null}
                                          onChange={(e) =>
                                            prop.proposal_id &&
                                            toggleAck(prop.proposal_id, w, e.target.checked)
                                          }
                                        />
                                        <code>{w}</code>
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
                                    ? 'Alle Warnungen bestätigen, um zu übernehmen und zu akzeptieren'
                                    : 'Übernehmen und akzeptieren'
                                }
                              >
                                <Icon name="check" size={12} />
                                Übernehmen &amp; akzeptieren
                              </button>
                              <button
                                type="button"
                                className="btn btn--sm"
                                onClick={() => void adopt(prop, null)}
                                disabled={busy !== null}
                                title="Übernehmen ohne neue Entscheidung (neue Revision bleibt ungeprüft)"
                              >
                                Nur übernehmen
                              </button>
                              <button
                                type="button"
                                className="btn btn--sm btn--ghost"
                                onClick={() => void dismiss(prop)}
                                disabled={busy !== null}
                              >
                                <Icon name="x" size={12} />
                                Verwerfen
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
                    {pending.length} offene(r) Vorschlag/Vorschläge – aktive Revision bleibt unverändert.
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
                Schließen
              </button>
            </footer>
          </div>
        </div>
      ) : null}
    </div>
  );
}

