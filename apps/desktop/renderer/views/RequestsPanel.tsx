import { useCallback, useEffect, useRef, useState } from 'react';
import { useEscapeClose } from '../state/useEscapeClose';
import '../requests.css';
import { RpcError, readStudio } from '../state/studio-api';

interface ParseRow {
  external_key: string;
  base_name: string;
  label: string;
  filename: string | null;
  expected_count: number | null;
  scope: 'request' | 'source';
  loop: boolean;
  source_names: string[];
  target_description: string | null;
  prompt: string | null;
  parser_rule: string;
  input_hash: string;
}

interface ParseResult {
  source: 'json' | 'txt';
  catalog_hash: string;
  rows: ParseRow[];
  warnings: string[];
}

interface CommitChanged {
  external_key: string;
  revision: number;
  request_id: string;
  changed: boolean;
}

interface CommitResult {
  catalog_hash: string;
  changed: CommitChanged[];
}

interface Counts {
  active: number;
  accepted: number;
  rejected: number;
  open: number;
  deferred: number;
  export_ready: number;
}

interface RequestItem {
  request_id: string;
  external_key: string;
  revision: number;
  label: string;
  base_name: string;
  expected_count: number | null;
  scope: 'request' | 'source';
  counts: Counts;
  missing: number | null;
  surplus: number | null;
}

interface MappingRow {
  alias_id: string;
  assignment_id: string | null;
  state_version: number | null;
  source_sha256: string;
  basename: string;
  rule: 'manual' | 'source_name' | 'stem' | 'unresolved';
  request_external_key: string | null;
  request_id: string | null;
  request_revision: number | null;
  options: string[];
  status: 'matched' | 'ambiguous' | 'unassigned';
}

interface ListResult {
  items: RequestItem[];
  total: number;
  limit: number;
  offset: number;
  mapping: MappingRow[];
  catalog_hash: string;
  preview_hash: string;
}

interface NamingItem {
  candidate_id: string;
  current_state_version: number;
  namespace: string;
  variant_no: number;
  current_stem: string;
  proposed_name: string;
  locked: boolean;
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

function errCode(err: unknown): string {
  if (err instanceof RpcError) return err.code;
  if (err instanceof Error) return err.message;
  return 'FEHLER';
}

const MAX_TEXT = 4 * 1024 * 1024;

export default function RequestsPanel(_: RequestsPanelProps): JSX.Element {
  const studio = readStudio();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [mode, setMode] = useState<'json' | 'txt' | 'markdown'>('json');
  const [text, setText] = useState('');
  const [parsed, setParsed] = useState<ParseResult | null>(null);
  const [warnAck, setWarnAck] = useState(false);

  const [commitInfo, setCommitInfo] = useState<CommitResult | null>(null);
  const [listing, setListing] = useState<ListResult | null>(null);
  const [requestOffset, setRequestOffset] = useState(0);
  const [selectedAlias, setSelectedAlias] = useState<string | null>(null);
  const [assignKey, setAssignKey] = useState<string>('');

  const [prefix, setPrefix] = useState('');
  const [naming, setNaming] = useState<NamingPreview | null>(null);
  const [namingOffset, setNamingOffset] = useState(0);
  const [appliedNaming, setAppliedNaming] = useState<number | null>(null);

  const tokenRef = useRef(0);
  const nextToken = useCallback((base: string): string => {
    tokenRef.current += 1;
    return `${base}-${Date.now().toString(36)}-${tokenRef.current}`;
  }, []);

  const close = useCallback(() => {
    if (busy) return;
    setOpen(false);
    setError(null);
  }, [busy]);

  useEscapeClose(open, close, busy);

  const loadList = useCallback(async (nextOffset: number) => {
    if (!studio) throw new Error('STUDIO_MISSING');
    try {
      const raw = await studio.call('request.list', { limit: 200, offset: nextOffset });
      setListing(raw as ListResult);
      setRequestOffset(nextOffset);
    } catch (err) {
      setError(errCode(err));
    }
  }, [studio]);

  useEffect(() => {
    if (open) void loadList(0);
  }, [open, loadList]);

  // Ein Moduswechsel macht eine Vorschau aus dem anderen Format ungueltig.
  useEffect(() => {
    setParsed(null);
    setWarnAck(false);
    setCommitInfo(null);
    setError(null);
  }, [mode]);

  const onParse = useCallback(async () => {
    if (!studio) {
      setError('STUDIO_MISSING');
      return;
    }
    const body = text.trim();
    if (!body) {
      setError('EINGABE_LEER');
      return;
    }
    if (body.length > MAX_TEXT) {
      setError('EINGABE_ZU_GROSS');
      return;
    }
    setBusy(true);
    setError(null);
    setCommitInfo(null);
    setWarnAck(false);
    try {
      const params: Record<string, unknown> =
        mode === 'markdown' ? { markdown: body } : { input: body };
      // Für markdown wird 'markdown' an den Main gereicht; Main wandelt
      // AST nach 'input' um. Bei json/txt wird der Rohtext als input
      // übergeben (Main klassifiziert per strict_json/TXT-Fallback).
      const raw = await studio.call('request.parse', params);
      setParsed(raw as ParseResult);
    } catch (err) {
      setParsed(null);
      setError(errCode(err));
    } finally {
      setBusy(false);
    }
  }, [studio, text, mode]);

  const onCommit = useCallback(async () => {
    if (!studio || !parsed) return;
    if (parsed.warnings.length > 0 && !warnAck) {
      setError('WARNUNGEN_BESTAETIGEN');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const body = text.trim();
      const params: Record<string, unknown> = {
        expected_catalog_hash: parsed.catalog_hash,
        mutation_token: nextToken('commit'),
      };
      // Markdown muss wie bei der Vorschau durch den Main-AST-Parser gehen.
      if (mode === 'markdown') params.markdown = body;
      else params.input = body;
      if (parsed.warnings.length > 0) params.confirmed_warnings = true;
      const raw = await studio.call('request.commit', params);
      setCommitInfo(raw as CommitResult);
      // Der Katalog hat sich geaendert; die Vorschau samt Kataloghash und
      // Warnungsbestaetigung ist nicht mehr gueltig. Ein erneutes Uebernehmen
      // wuerde sonst mit STALE_REQUEST_CATALOG scheitern.
      setParsed(null);
      setWarnAck(false);
      await loadList(0);
    } catch (err) {
      setError(errCode(err));
    } finally {
      setBusy(false);
    }
  }, [studio, parsed, text, warnAck, nextToken, loadList, mode]);

  const onAssign = useCallback(async () => {
    if (!studio || !listing || !selectedAlias) return;
    const row = listing.mapping.find((m) => m.alias_id === selectedAlias);
    if (!row) {
      setError('AUSWAHL_UNBEKANNT');
      return;
    }
    const target = assignKey.trim();
    if (row.status === 'unassigned' && !target) {
      setError('ZUORDNUNG_UNAUFLOESBAR');
      return;
    }
    if (row.assignment_id === null || row.state_version === null) {
      setError('ZUORDNUNG_OHNE_ASSIGNMENT');
      return;
    }
    if (!listing.preview_hash) {
      setError('PREVIEW_HASH_FEHLT');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await studio.call('request.assign', {
        alias_id: row.alias_id,
        request_external_key: target || null,
        expected_state_version: row.state_version,
        preview_hash: listing.preview_hash,
        mutation_token: nextToken('assign'),
      });
      await loadList(requestOffset);
    } catch (err) {
      setError(errCode(err));
    } finally {
      setBusy(false);
    }
  }, [studio, listing, selectedAlias, assignKey, nextToken, loadList, requestOffset]);

  const onNamingPreview = useCallback(async (nextOffset = namingOffset) => {
    if (!studio) {
      setError('STUDIO_MISSING');
      return;
    }
    setBusy(true);
    setError(null);
    setAppliedNaming(null);
    try {
      const raw = await studio.call('naming.preview', {
        prefix,
        limit: 200,
        offset: nextOffset,
      }) as NamingPreview;
      setNaming(raw);
      setNamingOffset(raw.offset ?? nextOffset);
    } catch (err) {
      setNaming(null);
      setError(errCode(err));
    } finally {
      setBusy(false);
    }
  }, [studio, prefix, namingOffset]);

  const namingLocked = Boolean(naming?.items.some((it) => it.locked));

  const onNamingApply = useCallback(async () => {
    if (!studio || !naming || naming.items.length === 0) return;
    if (naming.items.some((it) => it.locked)) {
      setError('NAMED_ARTIFACT_LOCKED');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const items = naming.items.map((it) => ({
        candidate_id: it.candidate_id,
        expected_state_version: it.current_state_version,
        proposed_name: it.proposed_name,
      }));
      const raw = await studio.call('naming.apply', {
        preview_hash: naming.preview_hash,
        items,
        mutation_token: nextToken('naming'),
      });
      const res = raw as { committed: { candidate_id: string }[]; count: number };
      setAppliedNaming(res.count);
      setNaming(null);
      await loadList(requestOffset);
    } catch (err) {
      setError(errCode(err));
    } finally {
      setBusy(false);
    }
  }, [studio, naming, nextToken, loadList, requestOffset]);

  const canCommit = parsed !== null && parsed.rows.length > 0 &&
    (parsed.warnings.length === 0 || warnAck);
  const selected = listing?.mapping.find((m) => m.alias_id === selectedAlias) ?? null;
  const pageLimit = listing?.limit ?? 200;
  const pageOffset = listing?.offset ?? 0;
  const pageCount = listing ? Math.max(1, Math.ceil(listing.total / pageLimit)) : 1;
  const pageNo = Math.floor(pageOffset / pageLimit) + 1;

  return (
    <>
      <button
        type="button"
        className="btn btn--sm"
        onClick={() => setOpen(true)}
        disabled={!studio}
      >
        Aufträge
      </button>
      {open ? (
        <div
          className="modal-backdrop"
          role="presentation"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) close();
          }}
        >
          <div
            className="modal rq-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="rq-title"
          >
            <div className="modal__head">
              <h2 id="rq-title">Aufträge &amp; Namen</h2>
              <button
                type="button"
                className="btn btn--ghost btn--icon"
                onClick={close}
                disabled={busy}
                aria-label="Schließen"
              >
                ✕
              </button>
            </div>
            <div className="modal__body rq-body">
              {error ? <div className="inline-error" role="alert">{error}</div> : null}

              <section className="rq-section">
                <div className="rq-section__head">
                  <span>Import</span>
                  <div className="rq-seg" role="tablist">
                    {(['json', 'txt', 'markdown'] as const).map((m) => (
                      <button
                        key={m}
                        type="button"
                        role="tab"
                        aria-selected={mode === m}
                        className={'rq-seg__btn' + (mode === m ? ' is-active' : '')}
                        onClick={() => setMode(m)}
                        disabled={busy}
                      >
                        {m === 'json' ? 'JSON' : m === 'txt' ? 'TXT' : 'Markdown'}
                      </button>
                    ))}
                  </div>
                </div>
                <textarea
                  className="rq-text"
                  value={text}
                  onChange={(e) => {
                    // Jede Textaenderung macht Vorschau und Warnungsbestaetigung
                    // ungueltig; sonst wuerde "Uebernehmen" auf veralteten
                    // geparsten Daten bzw. in STALE_REQUEST_CATALOG laufen.
                    setText(e.target.value);
                    setParsed(null);
                    setWarnAck(false);
                    setCommitInfo(null);
                    setError(null);
                  }}
                  spellCheck={false}
                  placeholder={
                    mode === 'markdown'
                      ? '# Aufträge\n\nTabelle/Header mit ID (Main parst AST)'
                      : 'Schema-Version:1 …'
                  }
                  disabled={busy}
                />
                <div className="rq-actions">
                  <button
                    type="button"
                    className="btn btn--sm"
                    onClick={() => void onParse()}
                    disabled={busy || !text.trim()}
                  >
                    Vorschau
                  </button>
                  <button
                    type="button"
                    className="btn btn--sm btn--accent"
                    onClick={() => void onCommit()}
                    disabled={busy || !canCommit}
                  >
                    Übernehmen
                  </button>
                  {parsed ? (
                    <span className="rq-meta">
                      {parsed.source.toUpperCase()} · {parsed.rows.length} Zeilen
                    </span>
                  ) : null}
                </div>
                {parsed && parsed.warnings.length > 0 ? (
                  <div className="warnbox">
                    <div>
                      <strong>Warnungen ({parsed.warnings.length})</strong>
                      <ul>
                        {parsed.warnings.map((w) => (
                          <li key={w}><code>{w}</code></li>
                        ))}
                      </ul>
                      <label className="rq-check">
                        <input
                          type="checkbox"
                          checked={warnAck}
                          onChange={(e) => setWarnAck(e.target.checked)}
                          disabled={busy}
                        />
                        Warnungen bestätigt
                      </label>
                    </div>
                  </div>
                ) : null}
                {parsed && parsed.rows.length > 0 ? (
                  <div className="rq-table-wrap">
                    <table className="rq-table">
                      <thead>
                        <tr>
                          <th>ID</th>
                          <th>Stamm</th>
                          <th>Regel</th>
                          <th>Soll</th>
                          <th>Scope</th>
                        </tr>
                      </thead>
                      <tbody>
                        {parsed.rows.map((r) => (
                          <tr key={r.external_key}>
                            <td><code>{r.external_key}</code></td>
                            <td title={r.filename ?? r.label}>{r.base_name}</td>
                            <td>{r.parser_rule}</td>
                            <td>{r.expected_count === null ? '—' : r.expected_count}</td>
                            <td>{r.scope}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : null}
                {commitInfo ? (
                  <div className="inline-success">
                    Katalog übernommen · {commitInfo.changed.filter((c) => c.changed).length}
                    {' '}neu / {commitInfo.changed.filter((c) => !c.changed).length} unverändert
                  </div>
                ) : null}
              </section>

              <section className="rq-section">
                <div className="rq-section__head">
                  <span>Aufträge</span>
                  <span className="rq-meta">{listing ? listing.total : 0}</span>
                </div>
                {listing && listing.items.length > 0 ? (
                  <div className="rq-table-wrap">
                    <table className="rq-table">
                      <thead>
                        <tr>
                          <th>ID</th>
                          <th>Rev</th>
                          <th>Soll</th>
                          <th>Akz.</th>
                          <th>Offen</th>
                          <th>Fehlt</th>
                        </tr>
                      </thead>
                      <tbody>
                        {listing.items.map((it) => (
                          <tr key={it.request_id}>
                            <td title={it.label}><code>{it.external_key}</code></td>
                            <td>{it.revision}</td>
                            <td>{it.expected_count === null ? '—' : it.expected_count}</td>
                            <td>{it.counts.accepted}</td>
                            <td>{it.counts.open}</td>
                            <td>{it.missing === null ? '—' : it.missing}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <p className="rq-empty">Keine Aufträge im Katalog.</p>
                )}
                {listing && listing.total > pageLimit ? (
                  <div className="rq-actions">
                    <button
                      type="button"
                      className="btn btn--sm btn--ghost"
                      onClick={() => void loadList(Math.max(0, pageOffset - pageLimit))}
                      disabled={busy || pageOffset <= 0}
                    >
                      Zurück
                    </button>
                    <span className="rq-meta">Seite {pageNo} von {pageCount}</span>
                    <button
                      type="button"
                      className="btn btn--sm btn--ghost"
                      onClick={() => void loadList(pageOffset + pageLimit)}
                      disabled={busy || pageOffset + pageLimit >= listing.total}
                    >
                      Weiter
                    </button>
                  </div>
                ) : null}
              </section>

              <section className="rq-section">
                <div className="rq-section__head">
                  <span>Zuordnung</span>
                  <span className="rq-meta">{listing ? listing.mapping.length : 0}</span>
                </div>
                {listing && listing.mapping.length > 0 ? (
                  <>
                    <div className="rq-table-wrap">
                      <table className="rq-table">
                        <thead>
                          <tr>
                            <th>Quelle</th>
                            <th>Regel</th>
                            <th>Status</th>
                            <th>Request</th>
                          </tr>
                        </thead>
                        <tbody>
                          {listing.mapping.map((m) => (
                            <tr
                              key={m.alias_id}
                              className={selectedAlias === m.alias_id ? 'is-active' : ''}
                              onClick={() => {
                                setSelectedAlias(m.alias_id);
                                setAssignKey(m.request_external_key ?? '');
                              }}
                            >
                              <td title={m.basename}>{m.basename}</td>
                              <td>{m.rule}</td>
                              <td>{m.status}</td>
                              <td>{m.request_external_key ?? '—'}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    {selected ? (
                      <div className="rq-actions">
                        <span className="rq-meta">Ziel:</span>
                        <input
                          className="rq-input"
                          value={assignKey}
                          onChange={(e) => setAssignKey(e.target.value)}
                          placeholder={selected.options[0] ?? 'Request-ID'}
                          disabled={busy}
                        />
                        <button
                          type="button"
                          className="btn btn--sm"
                          onClick={() => void onAssign()}
                          disabled={busy}
                        >
                          Zuordnen
                        </button>
                      </div>
                    ) : null}
                  </>
                ) : (
                  <p className="rq-empty">Keine Quellen importiert.</p>
                )}
              </section>

              <section className="rq-section">
                <div className="rq-section__head">
                  <span>Namenspräfix</span>
                </div>
                <div className="rq-actions">
                  <input
                    className="rq-input"
                    value={prefix}
                    onChange={(e) => {
                      setPrefix(e.target.value);
                      setNaming(null);
                      setNamingOffset(0);
                      setAppliedNaming(null);
                    }}
                    maxLength={120}
                    placeholder="z. B. PK_SFX"
                    disabled={busy}
                  />
                  <button
                    type="button"
                    className="btn btn--sm"
                    onClick={() => void onNamingPreview()}
                    disabled={busy}
                  >
                    Vorschau
                  </button>
                  <button
                    type="button"
                    className="btn btn--sm btn--accent"
                    onClick={() => void onNamingApply()}
                    disabled={busy || !naming || naming.items.length === 0 || namingLocked}
                    title={namingLocked ? 'Gespeicherte Audioartefakte sind schreibgeschützt' : 'Vorschlag anwenden'}
                  >
                    Anwenden
                  </button>
                </div>
                {namingLocked ? (
                  <div className="inline-warn" role="note">
                    Mindestens eine Variante hat ein veröffentlichtes Audioartefakt und ist
                    schreibgeschützt. Umbenennen ist dafür gesperrt.
                  </div>
                ) : null}
                {naming && naming.items.length > 0 ? (
                  <div className="rq-table-wrap">
                    <table className="rq-table">
                      <thead>
                        <tr>
                          <th>Stamm</th>
                          <th>Neu</th>
                          <th>Status</th>
                        </tr>
                      </thead>
                      <tbody>
                        {naming.items.map((it) => (
                          <tr key={it.candidate_id}>
                            <td title={it.current_stem}><code>{it.current_stem}</code></td>
                            <td title={it.proposed_name}><code>{it.proposed_name}</code></td>
                            <td>{it.locked ? 'Gesperrt' : 'Änderbar'}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : naming && naming.items.length === 0 ? (
                  <p className="rq-empty">Keine Kandidaten für Präfix.</p>
                ) : null}
                {naming && naming.total > naming.limit ? (
                  <div className="rq-actions">
                    <button
                      type="button"
                      className="btn btn--sm btn--ghost"
                      onClick={() => void onNamingPreview(Math.max(0, naming.offset - naming.limit))}
                      disabled={busy || naming.offset <= 0}
                    >
                      Zurück
                    </button>
                    <span className="rq-meta">
                      Seite {Math.floor(naming.offset / naming.limit) + 1} von{' '}
                      {Math.max(1, Math.ceil(naming.total / naming.limit))}
                    </span>
                    <button
                      type="button"
                      className="btn btn--sm btn--ghost"
                      onClick={() => void onNamingPreview(naming.offset + naming.limit)}
                      disabled={busy || naming.offset + naming.limit >= naming.total}
                    >
                      Weiter
                    </button>
                  </div>
                ) : null}
                {appliedNaming !== null ? (
                  <div className="inline-success">{appliedNaming} Namen übernommen.</div>
                ) : null}
              </section>
            </div>
            <div className="modal__foot">
              <button
                type="button"
                className="btn btn--sm"
                onClick={() => {
                  setText('');
                  setParsed(null);
                  setWarnAck(false);
                  setCommitInfo(null);
                  setError(null);
                }}
                disabled={busy}
              >
                Leeren
              </button>
              <button
                type="button"
                className="btn btn--sm"
                onClick={close}
                disabled={busy}
              >
                Schließen
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </>
  );
}
