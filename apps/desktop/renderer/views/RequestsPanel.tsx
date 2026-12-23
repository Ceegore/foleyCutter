import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useEscapeClose } from '../state/useEscapeClose';
import { useStudio } from '../state/StudioProvider';
import { newMutationToken, useStudioStore } from '../state/StudioStore';
import { Icon } from '../components/Icon';
import { InlineError } from '../components/InlineError';
import { describeError } from '../state/errors';
import { hasKey, t } from '../i18n/index.ts';
import { rawCode, rawError } from './panelBridge';
import '../requests.css';

interface ParseRow {
  external_key: string;
  base_name: string;
  label: string;
  filename: string | null;
  expected_count: number | null;
  scope: 'request' | 'source';
}

interface ParseIssue {
  severity: 'error' | 'warning' | 'info';
  code: string;
  message: string;
}

interface ParseResult {
  source: 'json' | 'txt';
  catalog_hash: string;
  rows: ParseRow[];
  warnings: string[];
  issues?: ParseIssue[];
  issues_total?: number;
}

interface CommitResult {
  changed: Array<{ external_key: string; changed: boolean }>;
  mapping_applied?: number;
}

interface Counts {
  active: number;
  accepted: number;
  open: number;
  export_ready: number;
}

interface SourceProgress {
  source_id: string;
  basename: string;
  expected_count: number | null;
  counts: Counts;
  missing: number | null;
}

interface RequestItem {
  request_id: string;
  external_key: string;
  label: string;
  base_name: string;
  expected_count: number | null;
  expected_total?: number | null;
  scope: 'request' | 'source';
  counts: Counts;
  missing: number | null;
  per_source?: SourceProgress[];
}

interface MappingRow {
  alias_id: string;
  assignment_id: string | null;
  state_version: number | null;
  basename: string;
  rule: 'manual' | 'source_name' | 'stem' | 'unresolved';
  request_external_key: string | null;
  options: string[];
  status: 'matched' | 'ambiguous' | 'unassigned';
  applied?: boolean;
}

interface AssignPreview {
  alias_id: string;
  request_external_key: string | null;
  movable: number;
  move_preview_hash: string;
  clips: Array<{ candidate_id: string; current_name: string; name_if_moved: string; locked: boolean }>;
}

interface ListResult {
  items: RequestItem[];
  total: number;
  limit: number;
  offset: number;
  mapping: MappingRow[];
  preview_hash: string;
  assign_preview?: AssignPreview | null;
}

interface NamingItem {
  candidate_id: string;
  current_state_version: number;
  current_stem: string;
  current_name?: string;
  proposed_name: string;
  changed?: boolean;
  locked: boolean;
  conflict?: boolean;
  note?: string | null;
}

interface NamingPreview {
  prefix: string;
  preview_hash: string;
  items: NamingItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface RequestsPanelProps {
  onChange: () => void | Promise<void>;
}

type Mode = 'json' | 'txt' | 'markdown';
const MODES: ReadonlyArray<{ value: Mode; label: string }> = [
  { value: 'json', label: 'JSON' },
  { value: 'txt', label: 'TXT' },
  { value: 'markdown', label: 'Markdown' },
];

const MAX_TEXT = 4 * 1024 * 1024;
const PAGE = 200;
const SHOWN_ISSUES = 50;

function ruleText(rule: MappingRow['rule']): string {
  if (rule === 'unresolved') return '—';
  const key = `requests.rule.${rule}`;
  return hasKey(key) ? t(key) : rule;
}

function statusText(row: MappingRow): string {
  if (row.status === 'ambiguous') return t('requests.status.ambiguous');
  if (row.status === 'unassigned') return t('requests.status.unassigned');
  if (row.applied === false) return t('requests.status.proposal');
  return row.rule === 'manual' ? t('requests.status.manual') : t('requests.status.auto');
}

/** Name ohne Variantennummer und Endung; nur dieser Teil ist änderbar. */
function baseStem(name: string): string {
  return name.replace(/_v\d+\.[a-z0-9]+$/i, '');
}

function currentName(it: NamingItem): string {
  return it.current_name ?? it.current_stem;
}

export default function RequestsPanel({ onChange }: RequestsPanelProps): JSX.Element {
  const { studio, notify } = useStudio();
  const { state } = useStudioStore();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [mode, setMode] = useState<Mode>('json');
  const [text, setText] = useState('');
  const [parsed, setParsed] = useState<ParseResult | null>(null);
  const [warnAck, setWarnAck] = useState(false);
  const [commitInfo, setCommitInfo] = useState<CommitResult | null>(null);

  const [listing, setListing] = useState<ListResult | null>(null);
  const [selectedAlias, setSelectedAlias] = useState<string | null>(null);
  const [assignKey, setAssignKey] = useState('');
  const [assignPreview, setAssignPreview] = useState<AssignPreview | null>(null);
  // Vorhandene Clips behalten Auftrag und Namen, solange niemand etwas anderes sagt.
  const [moveExisting, setMoveExisting] = useState(false);

  const [prefix, setPrefix] = useState('');
  const [naming, setNaming] = useState<NamingPreview | null>(null);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [appliedNaming, setAppliedNaming] = useState<string | null>(null);

  const busyRef = useRef(false);
  const mountedRef = useRef(true);
  const listSeq = useRef(0);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  /** Eine Aktion zur Zeit; Fehler landen immer in der Fehlerzeile. */
  const run = useCallback(async (action: () => Promise<void>) => {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      if (mountedRef.current) setError(rawError(err));
    } finally {
      busyRef.current = false;
      if (mountedRef.current) setBusy(false);
    }
  }, []);

  const close = useCallback(() => {
    if (busyRef.current) return;
    setOpen(false);
    setError(null);
  }, []);
  useEscapeClose(open, close, busy);

  const loadList = useCallback(
    async (offset: number) => {
      if (!studio) return;
      listSeq.current += 1;
      const seq = listSeq.current;
      const raw = (await studio.call('request.list', { limit: PAGE, offset })) as ListResult;
      if (mountedRef.current && seq === listSeq.current) setListing(raw);
    },
    [studio],
  );
  const offset = listing?.offset ?? 0;

  useEffect(() => {
    if (!open) return;
    setAppliedNaming(null);
    setNaming(null);
    setListing(null);
  }, [open]);

  // Beim Öffnen und wenn im Hintergrund Quellen oder Varianten dazukommen.
  const offsetRef = useRef(0);
  offsetRef.current = offset;
  useEffect(() => {
    if (!open || busyRef.current) return;
    loadList(offsetRef.current).catch((err: unknown) => {
      if (mountedRef.current) setError(rawError(err));
    });
  }, [open, loadList, state.candidates, state.items]);

  // Jede Änderung an Text oder Format macht Vorschau und Bestätigung ungültig.
  const resetParse = useCallback(() => {
    setParsed(null);
    setWarnAck(false);
    setCommitInfo(null);
    setError(null);
  }, []);

  const onParse = useCallback(() => {
    if (!studio) return;
    const body = text.trim();
    resetParse();
    if (body.length > MAX_TEXT) {
      setError('TEXT_TOO_LARGE');
      return;
    }
    void run(async () => {
      // Markdown geht als eigener Parameter an Main, das den Text zerlegt.
      const raw = await studio.call('request.parse', mode === 'markdown' ? { markdown: body } : { input: body });
      if (mountedRef.current) setParsed(raw as ParseResult);
    });
  }, [studio, text, mode, run, resetParse]);

  const onCommit = useCallback(() => {
    if (!studio || !parsed) return;
    void run(async () => {
      const body = text.trim();
      const res = (await studio.call('request.commit', {
        expected_catalog_hash: parsed.catalog_hash,
        mutation_token: newMutationToken(),
        ...(mode === 'markdown' ? { markdown: body } : { input: body }),
        ...(parsed.warnings.length > 0 ? { confirmed_warnings: true } : {}),
      })) as CommitResult;
      if (!mountedRef.current) return;
      setCommitInfo(res);
      // Der Katalog hat sich geaendert; Vorschau samt Kataloghash gilt nicht mehr.
      setParsed(null);
      setWarnAck(false);
      await Promise.all([loadList(0), onChange()]);
    });
  }, [studio, parsed, text, mode, run, loadList, onChange]);

  const selected = listing?.mapping.find((m) => m.alias_id === selectedAlias) ?? null;
  const target = assignKey.trim();
  const knownKeys = useMemo(
    () => Array.from(new Set([...(selected?.options ?? []), ...(listing?.items.map((i) => i.external_key) ?? [])])),
    [selected, listing],
  );
  const targetKnown = knownKeys.includes(target);

  // Zeigt vor dem Zuordnen, welche vorhandenen Clips umziehen würden.
  useEffect(() => {
    setAssignPreview(null);
    if (!studio || !selectedAlias || !targetKnown) return undefined;
    let live = true;
    studio
      .call('request.list', {
        limit: 1,
        offset: 0,
        assign_preview: { alias_id: selectedAlias, request_external_key: target },
      })
      .then(
        (raw) => {
          if (live) setAssignPreview((raw as ListResult).assign_preview ?? null);
        },
        (err: unknown) => {
          if (live) setError(rawError(err));
        },
      );
    return () => {
      live = false;
    };
  }, [studio, selectedAlias, target, targetKnown, listing]);

  const assignUnchanged = selected !== null && !target && !selected.request_external_key;
  const onAssign = useCallback(() => {
    if (!studio || !listing || !selected) return;
    void run(async () => {
      if (selected.state_version === null) throw new Error('UNKNOWN_ASSIGNMENT');
      const move =
        moveExisting && assignPreview?.request_external_key === target && assignPreview.movable > 0
          ? { move_existing: true, move_preview_hash: assignPreview.move_preview_hash }
          : {};
      try {
        const res = (await studio.call('request.assign', {
          alias_id: selected.alias_id,
          request_external_key: target || null,
          expected_state_version: selected.state_version,
          preview_hash: listing.preview_hash,
          mutation_token: newMutationToken(),
          ...move,
        })) as { moved?: number };
        const name = selected.basename;
        notify(
          !target
            ? t('requests.unassigned', { name })
            : res?.moved
              ? t('requests.assignedRenamed', { name, target, count: res.moved })
              : t('requests.assigned', { name, target }),
        );
      } catch (err) {
        // Nach einem Konflikt zeigt die Liste sofort den aktuellen Stand.
        if (rawCode(err).startsWith('STALE_')) await loadList(offset);
        throw err;
      }
      await Promise.all([loadList(offset), onChange()]);
    });
  }, [studio, listing, selected, target, assignPreview, moveExisting, offset, run, notify, loadList, onChange]);

  const fetchNaming = useCallback(
    async (at: number, candidateIds?: string[]) => {
      if (!studio) return;
      const raw = (await studio.call('naming.preview', {
        prefix,
        limit: PAGE,
        offset: at,
        ...(candidateIds ? { candidate_ids: candidateIds } : {}),
      })) as NamingPreview;
      if (!mountedRef.current) return;
      setNaming(raw);
      setDrafts({});
    },
    [studio, prefix],
  );

  const onNamingPreview = useCallback(
    (at = 0, candidateIds?: string[]) => {
      setAppliedNaming(null);
      void run(() => fetchNaming(at, candidateIds));
    },
    [run, fetchNaming],
  );

  const applyNames = useCallback(
    async (preview: NamingPreview): Promise<number> => {
      const res = (await studio!.call('naming.apply', {
        preview_hash: preview.preview_hash,
        items: preview.items.map((it) => ({
          candidate_id: it.candidate_id,
          expected_state_version: it.current_state_version,
          proposed_name: it.proposed_name,
        })),
        mutation_token: newMutationToken(),
      })) as { committed?: Array<{ changed?: boolean }>; count: number };
      await onChange();
      return res.committed?.filter((c) => c.changed !== false).length ?? res.count;
    },
    [studio, onChange],
  );

  const stuck = naming?.items.filter((it) => it.locked || it.conflict) ?? [];
  const changes = naming?.items.filter((it) => it.changed !== false).length ?? 0;
  const canApplyPrefix = naming !== null && naming.prefix !== '' && changes > 0 && stuck.length === 0;

  const onNamingApply = useCallback(() => {
    if (!studio || !naming) return;
    void run(async () => {
      const count = await applyNames(naming);
      if (!mountedRef.current) return;
      setAppliedNaming(t('requests.namesApplied', { count }));
      setNaming(null);
      await loadList(offset);
    });
  }, [studio, naming, run, applyNames, loadList, offset]);

  const onRename = useCallback(
    (it: NamingItem) => {
      const wanted = drafts[it.candidate_id]?.trim();
      if (!studio || !naming || !wanted) return;
      setAppliedNaming(null);
      void run(async () => {
        const preview = (await studio.call('naming.preview', {
          renames: [{ candidate_id: it.candidate_id, base_stem: wanted }],
        })) as NamingPreview;
        const next = preview.items[0];
        if (!next) throw new Error('CANDIDATE_NOT_FOUND');
        if (next.locked) throw new Error('NAMED_ARTIFACT_LOCKED');
        if (next.conflict) throw new Error('NAME_CONFLICT');
        await applyNames(preview);
        if (!mountedRef.current) return;
        setAppliedNaming(
          next.note
            ? t('requests.renamedNote', { name: next.proposed_name, note: next.note })
            : t('requests.renamed', { name: next.proposed_name }),
        );
        await fetchNaming(naming.offset);
      });
    },
    [studio, naming, drafts, run, applyNames, fetchNaming],
  );

  const canCommit = parsed !== null && parsed.rows.length > 0 && (parsed.warnings.length === 0 || warnAck);
  const issues = parsed?.issues ?? [];
  const pageLimit = listing?.limit ?? PAGE;
  const movable = assignPreview?.request_external_key === target ? assignPreview.movable : 0;

  return (
    <>
      <button type="button" className="btn btn--sm" onClick={() => setOpen(true)} disabled={!studio}>
        {t('requests.open')}
      </button>
      {open ? (
        <div
          className="modal-backdrop"
          role="presentation"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) close();
          }}
        >
          <div className="modal rq-modal" role="dialog" aria-modal="true" aria-labelledby="rq-title">
            <div className="modal__head">
              <h2 id="rq-title">{t('requests.title')}</h2>
              <button
                type="button"
                className="btn btn--ghost btn--icon"
                onClick={close}
                disabled={busy}
                aria-label={t('requests.close')}
              >
                ✕
              </button>
            </div>
            <div className="modal__body rq-body">
              {error ? <InlineError error={error} /> : null}

              <section className="rq-section">
                <div className="rq-section__head">
                  <span>{t('requests.import')}</span>
                  <div className="rq-seg" role="tablist" aria-label={t('requests.format')}>
                    {MODES.map((m) => (
                      <button
                        key={m.value}
                        type="button"
                        role="tab"
                        aria-selected={mode === m.value}
                        className={'rq-seg__btn' + (mode === m.value ? ' is-active' : '')}
                        onClick={() => {
                          setMode(m.value);
                          resetParse();
                        }}
                        disabled={busy}
                      >
                        {m.label}
                      </button>
                    ))}
                  </div>
                </div>
                <textarea
                  className="rq-text"
                  value={text}
                  onChange={(e) => {
                    setText(e.target.value);
                    resetParse();
                  }}
                  spellCheck={false}
                  aria-label={t('requests.text')}
                  placeholder={t(`requests.placeholder.${mode}`)}
                  disabled={busy}
                />
                <div className="rq-actions">
                  <button
                    type="button"
                    className="btn btn--sm"
                    onClick={onParse}
                    disabled={busy || !text.trim()}
                  >
                    {t('requests.preview')}
                  </button>
                  <button
                    type="button"
                    className="btn btn--sm btn--accent"
                    onClick={onCommit}
                    disabled={busy || !canCommit}
                  >
                    {t('requests.commit')}
                  </button>
                  {parsed ? <span className="rq-meta">{t('requests.count', { count: parsed.rows.length })}</span> : null}
                </div>
                {parsed && (issues.length > 0 || parsed.warnings.length > 0) ? (
                  <div className="warnbox">
                    <div>
                      <strong>
                        {t('requests.notes', { count: parsed.issues_total ?? (issues.length || parsed.warnings.length) })}
                      </strong>
                      <ul>
                        {issues.length > 0
                          ? issues.slice(0, SHOWN_ISSUES).map((it, i) => (
                              <li key={`${it.code}-${i}`} className={`rq-issue rq-issue--${it.severity}`} title={it.code}>
                                {it.message}
                              </li>
                            ))
                          : parsed.warnings.map((w) => (
                              <li key={w} title={w}>
                                {describeError(w)}
                              </li>
                            ))}
                        {(parsed.issues_total ?? issues.length) > SHOWN_ISSUES ? (
                          <li>{t('requests.moreNotes', { count: (parsed.issues_total ?? issues.length) - SHOWN_ISSUES })}</li>
                        ) : null}
                      </ul>
                      {parsed.warnings.length > 0 ? (
                        <label className="rq-check">
                          <input
                            type="checkbox"
                            checked={warnAck}
                            onChange={(e) => setWarnAck(e.target.checked)}
                            disabled={busy}
                          />
                          {t('requests.warningsAck')}
                        </label>
                      ) : null}
                    </div>
                  </div>
                ) : null}
                {parsed && parsed.rows.length > 0 ? (
                  <div className="rq-table-wrap">
                    <table className="rq-table">
                      <thead>
                        <tr>
                          <th>{t('requests.colKey')}</th>
                          <th>{t('requests.colName')}</th>
                          <th>{t('requests.colTarget')}</th>
                          <th>{t('requests.colScope')}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {parsed.rows.map((r) => (
                          <tr key={r.external_key}>
                            <td>
                              <code>{r.external_key}</code>
                            </td>
                            <td title={r.filename ?? r.label}>{r.base_name}</td>
                            <td>{r.expected_count ?? '—'}</td>
                            <td>{r.scope === 'source' ? t('requests.scopeSource') : t('requests.scopeTotal')}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : null}
                {commitInfo ? (
                  <div className="inline-success">
                    {t('requests.catalogApplied', {
                      changed: commitInfo.changed.filter((c) => c.changed).length,
                      unchanged: commitInfo.changed.filter((c) => !c.changed).length,
                    })}
                    {commitInfo.mapping_applied
                      ? ` · ${t('requests.mappedAuto', { count: commitInfo.mapping_applied })}`
                      : ''}
                  </div>
                ) : null}
              </section>

              <section className="rq-section">
                <div className="rq-section__head">
                  <span>{t('requests.requests')}</span>
                  <span className="rq-meta">{listing?.total ?? 0}</span>
                </div>
                {listing && listing.items.length > 0 ? (
                  <div className="rq-table-wrap">
                    <table className="rq-table">
                      <thead>
                        <tr>
                          <th>{t('requests.colKey')}</th>
                          <th>{t('requests.colName')}</th>
                          <th>{t('requests.colTarget')}</th>
                          <th title={t('requests.colAcceptedFull')}>{t('requests.colAccepted')}</th>
                          <th>{t('requests.colOpen')}</th>
                          <th>{t('requests.colMissing')}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {listing.items.map((it) => (
                          <Fragment key={it.request_id}>
                          <tr title={it.label}>
                            <td>
                              <code>{it.external_key}</code>
                            </td>
                            <td>{it.base_name}</td>
                            <td>
                              {it.expected_total ?? it.expected_count ?? '—'}
                              {it.scope === 'source' && it.expected_count !== null
                                ? ` ${t('requests.perSource', { count: it.expected_count })}`
                                : ''}
                            </td>
                            <td>{it.counts.accepted}</td>
                            <td>{it.counts.open}</td>
                            <td className={it.missing ? 'rq-missing' : ''}>{it.missing ?? '—'}</td>
                          </tr>
                          {(it.per_source ?? []).map((s) => (
                            <tr key={s.source_id} className="rq-source">
                              <td colSpan={2} title={s.basename}>
                                {s.basename}
                              </td>
                              <td>{s.expected_count ?? '—'}</td>
                              <td>{s.counts.accepted}</td>
                              <td>{s.counts.open}</td>
                              <td className={s.missing ? 'rq-missing' : ''}>{s.missing ?? '—'}</td>
                            </tr>
                          ))}
                          </Fragment>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <p className="rq-empty">{t('requests.empty')}</p>
                )}
                {listing ? (
                  <Pager
                    offset={offset}
                    limit={pageLimit}
                    total={listing.total}
                    busy={busy}
                    onPage={(at) => void run(() => loadList(at))}
                  />
                ) : null}
              </section>

              <section className="rq-section">
                <div className="rq-section__head">
                  <span>{t('requests.assignment')}</span>
                  <span className="rq-meta">{listing?.mapping.length ?? 0}</span>
                </div>
                {listing && listing.mapping.length > 0 ? (
                  <>
                    <div className="rq-table-wrap">
                      <table className="rq-table">
                        <thead>
                          <tr>
                            <th>{t('requests.colSource')}</th>
                            <th>{t('requests.colRequest')}</th>
                            <th>{t('requests.colStatus')}</th>
                            <th>{t('requests.colReason')}</th>
                          </tr>
                        </thead>
                        <tbody>
                          {listing.mapping.map((m) => {
                            const select = () => {
                              setSelectedAlias(m.alias_id);
                              setAssignKey(m.request_external_key ?? '');
                              setMoveExisting(false);
                            };
                            return (
                              <tr
                                key={m.alias_id}
                                className={selectedAlias === m.alias_id ? 'is-active' : ''}
                                onClick={select}
                                onKeyDown={(e) => {
                                  if (e.key === 'Enter') select();
                                }}
                                tabIndex={0}
                                aria-selected={selectedAlias === m.alias_id}
                                data-status={m.status}
                                data-rule={m.rule}
                              >
                                <td title={m.basename}>{m.basename}</td>
                                <td>{m.request_external_key ?? '—'}</td>
                                <td>{statusText(m)}</td>
                                <td>{ruleText(m.rule)}</td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                    {selected ? (
                      <>
                        <div className="rq-actions">
                          <span className="rq-meta">{t('requests.assignFor', { name: selected.basename })}</span>
                          <input
                            className="rq-input"
                            value={assignKey}
                            onChange={(e) => setAssignKey(e.target.value)}
                            placeholder={selected.options[0] ?? t('requests.keyPlaceholder')}
                            aria-label={t('requests.keyLabel')}
                            list="rq-keys"
                            disabled={busy}
                          />
                          <datalist id="rq-keys">
                            {knownKeys.map((k) => (
                              <option key={k} value={k} />
                            ))}
                          </datalist>
                          <button
                            type="button"
                            className="btn btn--sm"
                            onClick={onAssign}
                            disabled={busy || assignUnchanged}
                          >
                            {t('requests.assign')}
                          </button>
                        </div>
                        {movable > 0 ? (
                          <label className="rq-check">
                            <input
                              type="checkbox"
                              checked={moveExisting}
                              onChange={(e) => setMoveExisting(e.target.checked)}
                              disabled={busy}
                              data-testid="assign-move"
                            />
                            <span title={assignPreview?.clips.map((c) => `${c.current_name} → ${c.name_if_moved}`).join('\n')}>
                              {assignPreview?.clips[0]
                                ? t('requests.moveClipsExample', {
                                    count: movable,
                                    from: assignPreview.clips[0].current_name,
                                    to: assignPreview.clips[0].name_if_moved,
                                  })
                                : t('requests.moveClips', { count: movable })}
                            </span>
                          </label>
                        ) : null}
                      </>
                    ) : null}
                  </>
                ) : (
                  <p className="rq-empty">{t('requests.noSources')}</p>
                )}
              </section>

              <section className="rq-section">
                <div className="rq-section__head">
                  <span>{t('requests.namingTitle')}</span>
                </div>
                <div className="rq-actions">
                  <input
                    className="rq-input"
                    value={prefix}
                    onChange={(e) => {
                      setPrefix(e.target.value);
                      setNaming(null);
                      setAppliedNaming(null);
                    }}
                    maxLength={120}
                    placeholder={t('requests.prefixPlaceholder')}
                    aria-label={t('requests.prefixLabel')}
                    disabled={busy}
                  />
                  <button type="button" className="btn btn--sm" onClick={() => onNamingPreview(0)} disabled={busy}>
                    {t('requests.preview')}
                  </button>
                  <button
                    type="button"
                    className="btn btn--sm btn--accent"
                    onClick={onNamingApply}
                    disabled={busy || !canApplyPrefix}
                    title={prefix.trim() ? t('requests.prefixApplyHint') : t('requests.prefixMissingHint')}
                  >
                    {t('requests.prefixApply')}
                  </button>
                </div>
                {!naming ? (
                  <p className="rq-empty">
                    {t('requests.namingEmptyHint')}
                  </p>
                ) : null}
                {stuck.length > 0 && naming ? (
                  <div className="rq-actions">
                    <span className="rq-meta">
                      {t('requests.stuck', { count: stuck.length })}
                    </span>
                    <button
                      type="button"
                      className="btn btn--sm"
                      onClick={() =>
                        onNamingPreview(
                          0,
                          naming.items.filter((it) => !stuck.includes(it)).map((it) => it.candidate_id),
                        )
                      }
                      disabled={busy || stuck.length === naming.items.length}
                    >
                      {t('requests.skipStuck')}
                    </button>
                  </div>
                ) : null}
                {naming && naming.items.length > 0 ? (
                  <div className="rq-table-wrap">
                    <table className="rq-table">
                      <thead>
                        <tr>
                          <th>{t('requests.colCurrent')}</th>
                          {naming.prefix ? <th>{t('requests.colPrefixed')}</th> : null}
                          <th>{t('requests.colOwnName')}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {naming.items.map((it) => {
                          const stem = baseStem(currentName(it));
                          const draft = drafts[it.candidate_id] ?? stem;
                          const edited = draft.trim() !== '' && draft.trim() !== stem;
                          return (
                            <tr key={it.candidate_id} title={it.note ?? undefined}>
                              <td>
                                <code>{currentName(it)}</code>
                                {it.note && !it.locked && !it.conflict ? (
                                  <span className="rq-note">{it.note}</span>
                                ) : null}
                              </td>
                              {naming.prefix ? (
                                <td>
                                  <code>{it.proposed_name}</code>
                                  {it.locked || it.conflict ? (
                                    <span className="rq-stuck">
                                      <Icon name="alert" size={12} />{' '}
                                      {describeError(it.locked ? 'NAMED_ARTIFACT_LOCKED' : 'NAME_CONFLICT')}
                                    </span>
                                  ) : null}
                                </td>
                              ) : null}
                              <td>
                                <span className="rq-rename">
                                  <input
                                    className="rq-name"
                                    value={draft}
                                    onChange={(e) =>
                                      setDrafts((prev) => ({ ...prev, [it.candidate_id]: e.target.value }))
                                    }
                                    onKeyDown={(e) => {
                                      if (e.key === 'Enter' && edited) onRename(it);
                                    }}
                                    maxLength={200}
                                    disabled={busy}
                                    aria-label={t('requests.newNameFor', { name: currentName(it) })}
                                  />
                                  {edited ? (
                                    <button
                                      type="button"
                                      className="btn btn--sm"
                                      onClick={() => onRename(it)}
                                      disabled={busy}
                                    >
                                      {t('requests.rename')}
                                    </button>
                                  ) : null}
                                </span>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                ) : naming ? (
                  <p className="rq-empty">{t('requests.noClips')}</p>
                ) : null}
                {naming ? (
                  <Pager
                    offset={naming.offset}
                    limit={naming.limit}
                    total={naming.total}
                    busy={busy}
                    onPage={onNamingPreview}
                  />
                ) : null}
                {appliedNaming !== null ? <div className="inline-success">{appliedNaming}</div> : null}
              </section>
            </div>
            <div className="modal__foot">
              <button
                type="button"
                className="btn btn--sm"
                onClick={() => {
                  setText('');
                  resetParse();
                }}
                disabled={busy}
              >
                {t('requests.clear')}
              </button>
              <button type="button" className="btn btn--sm" onClick={close} disabled={busy}>
                {t('requests.close')}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </>
  );
}

function Pager({
  offset,
  limit,
  total,
  busy,
  onPage,
}: {
  offset: number;
  limit: number;
  total: number;
  busy: boolean;
  onPage(offset: number): void;
}): JSX.Element | null {
  if (total <= limit) return null;
  return (
    <div className="rq-actions">
      <button
        type="button"
        className="btn btn--sm btn--ghost"
        onClick={() => onPage(Math.max(0, offset - limit))}
        disabled={busy || offset <= 0}
      >
        {t('requests.pagePrevious')}
      </button>
      <span className="rq-meta">
        {t('requests.page', {
          page: Math.floor(offset / limit) + 1,
          total: Math.max(1, Math.ceil(total / limit)),
        })}
      </span>
      <button
        type="button"
        className="btn btn--sm btn--ghost"
        onClick={() => onPage(offset + limit)}
        disabled={busy || offset + limit >= total}
      >
        {t('requests.pageNext')}
      </button>
    </div>
  );
}
