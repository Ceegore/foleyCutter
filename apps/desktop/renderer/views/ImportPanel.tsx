import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useStudio } from '../state/StudioProvider';
import { useStudioStore } from '../state/StudioStore';
import { Icon } from '../components/Icon';
import { BusyBar, EmptyState } from '../components/Busy';
import '../styles/import.css';
import type { ImportedItem } from '../state/studio-api';

interface CommitResult {
  items?: ImportedItem[];
  errors?: Array<{ basename?: string; path?: string; code?: string; message?: string }>;
}

interface PreviewItem {
  basename: string;
  size_bytes: number;
}

interface PreviewResult {
  items?: PreviewItem[];
  errors?: Array<{ basename?: string; code?: string; message?: string }>;
}

interface ImportErrorShape {
  token?: string;
  names?: string[];
}

type SourceKind = 'files' | 'folder';

type SourceKey = string;

interface SourceEntry {
  key: SourceKey;
  token: string;
  kind: SourceKind;
  names: string[];
}

interface PreviewEntry extends SourceEntry {
  busy: boolean;
  done: boolean;
  itemCount: number;
  totalBytes: number;
  items: PreviewItem[];
  warnings: PreviewProblem[];
  errors: PreviewProblem[];
  failed: string | null;
}

interface PreviewProblem {
  name: string;
  text: string;
}

const ERROR_TEXT: Record<string, string> = {
  STUDIO_UNAVAILABLE: 'Desktop-Brücke nicht verfügbar.',
  BAD_TOKEN: 'Die Auswahl ist abgelaufen. Bitte erneut auswählen.',
  DIALOG_KIND: 'Dieser Auswahltyp wird nicht unterstützt.',
  DIALOG_TOO_MANY: 'Zu viele Dateien ausgewählt (Grenze 500).',
  IMPORT_PARTIAL: 'Der Import wurde nur teilweise ausgeführt. Bitte die Quellen und Kandidaten prüfen.',
  IMPORT_LIST_CHANGED: 'Die Quellenliste hat sich während des Imports geändert. Bitte aktualisieren und erneut prüfen.',
  DIALOG_PATH: 'Der Pfad ist ungültig.',
  DIALOG_NAMES: 'Der Dateiname ist ungültig.',
  DIALOG_REPARSE: 'Verknüpfte Ordner werden nicht unterstützt.',
  DIALOG_NOT_DIR: 'Der Eintrag ist kein Ordner.',
  DIALOG_DIR_NOT_EMPTY: 'Der Ordner ist nicht leer.',
  DIALOG_NOT_FILE: 'Der Eintrag ist keine Datei.',
  DIALOG_EMPTY_FILE: 'Die Datei ist leer.',
  DROP_INVALID: 'Die Auswahl enthält keine gültigen Dateien.',
  DROP_INVALID_PATH: 'Mindestens eine Datei hat einen ungültigen Pfad.',
  MEDIA_BUSY: 'Eine andere Medienanfrage läuft noch. Bitte erneut versuchen.',
  CONTROLLER_UNAVAILABLE: 'Der Controller ist nicht erreichbar.',
  STATUS_UNKNOWN: 'Der Status ist unklar. Bitte die Liste aktualisieren.',
  UNKNOWN_METHOD: 'Die gewünschte Funktion ist nicht verfügbar.',
  PARAMS_FORBIDDEN: 'Die Anfrage enthält nicht erlaubte Parameter.',
  BAD_PATHS: 'Die Auswahl enthält ungültige Pfade.',
  TOO_MANY_PATHS: 'Zu viele Einträge ausgewählt.',
  TOO_MANY_FILES: 'Zu viele Dateien ausgewählt (Grenze 500).',
  BAD_PATH: 'Der Pfad ist ungültig.',
  UNC_NOT_SUPPORTED: 'Netzwerkpfade (UNC) werden nicht unterstützt.',
  ADS_NOT_SUPPORTED: 'Alternative Datenströme werden nicht unterstützt.',
  REPARSE_NOT_SUPPORTED: 'Verknüpfungen werden nicht importiert.',
  UNSAFE_SOURCE: 'Die Quelle ist keine reguläre Datei.',
  SOURCE_MISSING: 'Die Quelle fehlt oder ist nicht zugänglich.',
  SOURCE_CHANGED: 'Die Quelle wurde während des Imports verändert.',
  SOURCE_EMPTY: 'Die Datei enthält keine Daten.',
  SOURCE_SIZE_LIMIT: 'Die Datei überschreitet das Grössenlimit (16 GiB).',
  SOURCE_IO: 'Die Datei konnte nicht gelesen werden.',
  SOURCE_ID_COLLISION: 'Interner Kennungs-Konflikt. Bitte erneut versuchen.',
  UNSUPPORTED_SOURCE_FORMAT: 'Das Dateiformat wird nicht unterstützt.',
  NO_AUDIO: 'Die Datei enthält keine Audiospur.',
  STREAM_UNSUPPORTED: 'Die gewählte Audiospur ist nicht verfügbar.',
  AMBIGUOUS_AUDIO_STREAM: 'Mehrere Audiospuren — bitte eine Spur wählen.',
  DECODE_FAILED: 'Die Audiospur konnte nicht dekodiert werden.',
  DECODE_EMPTY: 'Die Audiospur enthält kein Signal.',
  DECODE_LIMIT: 'Die Audiospur ist länger als 30 Minuten.',
  DECODE_TIMEOUT: 'Die Dekodierung hat zu lange gedauert.',
  DECODE_CODEC_MISMATCH: 'Audio-Codec stimmt nicht mit der Metadatenangabe überein.',
  DECODE_FORMAT_MISMATCH: 'Das Format passt nicht zur Dateiendung (FFprobe).',
  DECODE_FILE_LIMIT: 'Die Datei überschreitet das Dekodier-Limit.',
  PROBE_JSON: 'Die Metadaten konnten nicht gelesen werden.',
  PROBE_BYTES_LIMIT: 'Die Metadaten sind zu umfangreich.',
  TOOL_MISSING: 'FFmpeg/FFprobe wurde nicht gefunden (Doctor ausführen).',
  TOOL_FAILED: 'FFmpeg/FFprobe ist fehlgeschlagen.',
  FFMPEG_VERSION: 'Die FFmpeg-Version ist nicht kompatibel.',
  HASH_MISMATCH: 'Die Prüfsumme der Quelle stimmt nicht überein.',
  COPY_VERIFY_FAILED: 'Die Kopie konnte nicht verifiziert werden.',
  PATH_OUTSIDE_PROJECT: 'Pfad außerhalb des Projektordners.',
  PROJECT_LAYOUT: 'Projektstruktur unvollständig.',
  ASSIGNMENT_ORPHAN: 'Zugeordneter Track fehlt. Bitte Projekt prüfen.',
  BAD_BASENAME: 'Der Dateiname ist unzulässig (Windows-Namen/Zeichen).',
  MUTATION_TOKEN_REQUIRED: 'Wiederholungs-Token fehlt.',
  CONFLICT: 'Dieser Importauftrag wurde bereits mit anderen Daten ausgeführt.',
  MEDIA_ERROR: 'Medienfehler beim Lesen der Quelle.',
  BAD_PARAMS: 'Ungültige Parameter.',
  RECURSE_DEPTH: 'Ordnertiefe überschritten (max. 16 Ebenen).',
  BAD_RECURSE: 'Die Option „Unterordner" ist ungültig.',
  BAD_COPY_MODE: 'Die gewählte Importart ist ungültig.',
  BAD_STREAM_INDEX: 'Der gewählte Audiospur-Index ist ungültig.',
};

function errorText(code: string | undefined): string {
  if (!code) return 'Unbekannter Fehler.';
  if (ERROR_TEXT[code]) return ERROR_TEXT[code]!;
  if (code === 'DIALOG_CANCELED') return 'Auswahl abgebrochen.';
  return `Fehler (${code})`;
}

function sizeLabel(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return '—';
  if (bytes < 1024) return `${bytes} B`;
  const units = ['KB', 'MB', 'GB', 'TB'];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(value >= 10 ? 0 : 1)} ${units[unit]}`;
}

function codeOf(err: unknown): string | undefined {
  if (err && typeof err === 'object') {
    const code = (err as { code?: unknown }).code;
    if (typeof code === 'string') return code;
  }
  // Bridge-Fehler verlieren beim contextBridge das custom-Feld `code`;
  // die Preload-Schicht setzt den Code als Error.message. Nur reine Codes
  // uebernehmen, keine menschlichen Fehlertexte.
  if (err instanceof Error && /^[A-Z0-9_]{1,80}$/.test(err.message)) return err.message;
  return undefined;
}

function messageOf(err: unknown): string {
  const code = codeOf(err);
  if (code) return errorText(code);
  if (err instanceof Error && err.message) return err.message;
  return 'Unbekannter Fehler.';
}

function countDuplicates(items: PreviewItem[]): number {
  const seen = new Map<string, number>();
  for (const it of items) {
    const key = it.basename.normalize('NFKC').toLowerCase();
    seen.set(key, (seen.get(key) ?? 0) + 1);
  }
  let dup = 0;
  for (const n of seen.values()) if (n > 1) dup += n - 1;
  return dup;
}

async function newMutationToken(): Promise<string> {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

export function ImportPanel(): JSX.Element {
  const { studio, notify } = useStudio();
  const { state, refreshItemsAndCandidates, selectItem } = useStudioStore();

  const [busyScope, setBusyScope] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [lastImport, setLastImport] = useState<{ count: number; errors: number } | null>(null);
  const [lastCommitErrors, setLastCommitErrors] = useState<PreviewProblem[]>([]);
  const [copyMode, setCopyMode] = useState<'copy' | 'reference'>('copy');
  const [preflight, setPreflight] = useState(true);
  const [preview, setPreview] = useState<PreviewEntry | null>(null);
  const [showPreflight, setShowPreflight] = useState(false);

  const busyRef = useRef(false);
  const previewRef = useRef<PreviewEntry | null>(null);
  previewRef.current = preview;
  const sessionGenRef = useRef(state.projectId);
  useEffect(() => {
    sessionGenRef.current = state.projectId;
  }, [state.projectId]);

  const commit = useCallback(
    async (entry: SourceEntry) => {
      if (!studio) {
        setError(errorText('STUDIO_UNAVAILABLE'));
        return;
      }
      if (busyRef.current) return;
      busyRef.current = true;
      const session = sessionGenRef.current;
      setBusyScope(entry.key);
      setError(null);
      setLastCommitErrors([]);
      try {
        const mutation_token = await newMutationToken();
        const params: Record<string, unknown> = {
          path_token: entry.token,
          kind: entry.kind,
          copy_mode: copyMode,
          recurse: entry.kind === 'folder',
          mutation_token,
        };
        const res = (await studio.call('import.commit', params)) as CommitResult;
        const items = Array.isArray(res?.items) ? res.items : [];
        const errs = Array.isArray(res?.errors) ? res.errors : [];
        setLastImport({ count: items.length, errors: errs.length });
        const problems: PreviewProblem[] = errs.slice(0, 20).map((e) => ({
          name: e.basename || entry.names[0] || 'Quelle',
          text: errorText(e.code ?? e.message),
        }));
        setLastCommitErrors(problems);
        notify(
          `Import: ${items.length} ${items.length === 1 ? 'Quelle' : 'Quellen'}${
            errs.length ? `, ${errs.length} Fehler` : ''
          }`,
          errs.length ? 'error' : 'info',
        );
        if (sessionGenRef.current !== session) return;
        const firstId = items[0]?.assignment_id ?? null;
        await refreshItemsAndCandidates(firstId);
        if (sessionGenRef.current !== session) return;
        if (firstId) await selectItem(firstId);
        if (errs.length) {
          setError(
            problems
              .slice(0, 3)
              .map((p) => `${p.name}: ${p.text}`)
              .join(' · '),
          );
        }
        setPreview(null);
        setShowPreflight(false);
      } catch (err) {
        const text = messageOf(err);
        setError(text);
        notify(`Import fehlgeschlagen: ${text}`, 'error');
        if (codeOf(err) === 'IMPORT_PARTIAL' && sessionGenRef.current === session) {
          try {
            await refreshItemsAndCandidates(null);
          } catch {
            // Teilimport bleibt sichtbar; Aktualisierung kann später erneut erfolgen.
          }
        }
      } finally {
        busyRef.current = false;
        setBusyScope(null);
      }
    },
    [studio, copyMode, notify, refreshItemsAndCandidates, selectItem],
  );

  const runPreview = useCallback(
    async (entry: SourceEntry): Promise<PreviewEntry | null> => {
      if (!studio) {
        setError(errorText('STUDIO_UNAVAILABLE'));
        return null;
      }
      if (busyRef.current) return null;
      busyRef.current = true;
      setBusyScope(entry.key);
      setError(null);
      setLastCommitErrors([]);
      const base: PreviewEntry = {
        ...entry,
        busy: true,
        done: false,
        itemCount: 0,
        totalBytes: 0,
        items: [],
        warnings: [],
        errors: [],
        failed: null,
      };
      setPreview(base);
      setShowPreflight(true);
      try {
        const res = (await studio.call('import.preview', {
          path_token: entry.token,
          kind: entry.kind,
          recurse: entry.kind === 'folder',
        })) as PreviewResult;
        const items = Array.isArray(res?.items) ? res.items : [];
        const errs = Array.isArray(res?.errors) ? res.errors : [];
        const problems: PreviewProblem[] = errs.slice(0, 50).map((e) => ({
          name: e.basename || 'Quelle',
          text: errorText(e.code ?? e.message),
        }));
        const totalBytes = items.reduce((sum, it) => sum + (Number(it.size_bytes) || 0), 0);
        const dupCount = countDuplicates(items);
        const warnings: PreviewProblem[] = [];
        if (dupCount > 0) {
          warnings.push({
            name: `${dupCount} ${dupCount === 1 ? 'Datei' : 'Dateien'}`,
            text: 'Gleicher Dateiname in der Auswahl (möglicher Duplikatname).',
          });
        }
        const done: PreviewEntry = {
          ...base,
          busy: false,
          done: true,
          itemCount: items.length,
          totalBytes,
          items,
          warnings,
          errors: problems,
        };
        setPreview(done);
        return done;
      } catch (err) {
        const text = messageOf(err);
        const failed: PreviewEntry = { ...base, busy: false, done: true, failed: text };
        setPreview(failed);
        notify(`Vorschau fehlgeschlagen: ${text}`, 'error');
        return failed;
      } finally {
        busyRef.current = false;
        setBusyScope(null);
      }
    },
    [studio, notify],
  );

  const startFromEntry = useCallback(
    async (entry: SourceEntry, kind: SourceKind) => {
      if (busyRef.current) return;
      if (preflight) {
        await runPreview(entry);
      } else {
        await commit(entry);
      }
      // keep kind referenced for clarity; no-op otherwise
      void kind;
    },
    [preflight, runPreview, commit],
  );

  const pickFiles = useCallback(async () => {
    if (!studio) {
      setError(errorText('STUDIO_UNAVAILABLE'));
      return;
    }
    setError(null);
    try {
      const choice = await studio.choose('files');
      if (!choice) return;
      const entry: SourceEntry = {
        key: `files:${choice.token}`,
        token: choice.token,
        kind: 'files',
        names: choice.names ?? [],
      };
      await startFromEntry(entry, 'files');
    } catch (err) {
      setError(messageOf(err));
    }
  }, [studio, startFromEntry]);

  const pickFolder = useCallback(async () => {
    if (!studio) {
      setError(errorText('STUDIO_UNAVAILABLE'));
      return;
    }
    setError(null);
    try {
      const choice = await studio.choose('folder');
      if (!choice) return;
      const entry: SourceEntry = {
        key: `folder:${choice.token}`,
        token: choice.token,
        kind: 'folder',
        names: choice.names ?? [],
      };
      await startFromEntry(entry, 'folder');
    } catch (err) {
      setError(messageOf(err));
    }
  }, [studio, startFromEntry]);

  const onDrop = useCallback(
    async (files: FileList | null) => {
      if (!studio || !files || files.length === 0) return;
      setError(null);
      try {
        const dropped = Array.from(files);
        const res = (await studio.drop(dropped)) as ImportErrorShape;
        if (!res?.token) {
          setError(errorText('DROP_INVALID'));
          return;
        }
        const entry: SourceEntry = {
          key: `files:${res.token}`,
          token: res.token,
          kind: 'files',
          names: res.names ?? [],
        };
        await startFromEntry(entry, 'files');
      } catch (err) {
        const text = messageOf(err);
        setError(text);
        notify(`Drop fehlgeschlagen: ${text}`, 'error');
      }
    },
    [studio, startFromEntry, notify],
  );

  const confirmPreview = useCallback(async () => {
    const cur = previewRef.current;
    if (!cur || !cur.done || cur.busy) return;
    const entry: SourceEntry = {
      key: cur.key,
      token: cur.token,
      kind: cur.kind,
      names: cur.names,
    };
    await commit(entry);
  }, [commit]);

  const cancelPreview = useCallback(() => {
    if (busyRef.current) return;
    setPreview(null);
    setShowPreflight(false);
  }, []);

  const busy = busyScope !== null;
  const previewItems = useMemo(() => preview?.items.slice(0, 60) ?? [], [preview]);

  return (
    <section className="panel panel--import" aria-label="Import">
      <header className="panel__head">
        <h2>
          <Icon name="import" size={16} /> Import
        </h2>
        <div className="import-panel__actions">
          <button
            type="button"
            className="btn btn--accent btn--sm"
            onClick={() => void pickFiles()}
            disabled={busy || !studio}
            data-testid="import-files"
          >
            Dateien wählen…
          </button>
          <button
            type="button"
            className="btn btn--sm"
            onClick={() => void pickFolder()}
            disabled={busy || !studio}
            data-testid="import-folder"
            title="Ordner als Quelle auswählen (nur erlaubte lokale Medien)"
          >
            Ordner wählen…
          </button>
        </div>
      </header>

      <div
        className={`dropzone ${dragOver ? 'dropzone--over' : ''}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragOver(true);
        }}
        onDragLeave={() => setDragOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragOver(false);
          void onDrop(e.dataTransfer.files);
        }}
      >
        <Icon name="import" size={22} />
        <div>
          <strong>Medien hierher ziehen</strong>
          <span>oder „Dateien wählen…" / „Ordner wählen…" verwenden</span>
        </div>
      </div>

      <div className="import-options" role="group" aria-label="Importoptionen">
        <label className="import-option">
          <input
            type="checkbox"
            checked={copyMode === 'reference'}
            onChange={(e) => setCopyMode(e.target.checked ? 'reference' : 'copy')}
            disabled={busy}
            data-testid="import-copy-mode"
          />
          <span>Nur referenzieren statt kopieren</span>
          <small>
            {copyMode === 'reference'
              ? 'Original bleibt an seinem Ort; Änderungen/Umbenennen sind dann ungültig. Standard ist Kopie.'
              : 'Standard: Datei wird in das Projekt kopiert und verifiziert.'}
          </small>
        </label>
        <label className="import-option">
          <input
            type="checkbox"
            checked={preflight}
            onChange={(e) => setPreflight(e.target.checked)}
            disabled={busy}
            data-testid="import-preflight"
          />
          <span>Vor dem Import Vorschau anzeigen</span>
          <small>Zeigt Anzahl, Größe, Duplikate und Fehler je Quelle.</small>
        </label>
      </div>

      <BusyBar active={busy} label={showPreflight && preview?.busy ? 'Vorschau läuft …' : 'Import läuft …'} />
      {lastImport ? (
        <div className="import-summary" role="status">
          <span>
            {lastImport.count} {lastImport.count === 1 ? 'Quelle' : 'Quellen'} importiert
          </span>
          {lastImport.errors ? <span className="badge badge--warn">{lastImport.errors} Fehler</span> : null}
        </div>
      ) : null}
      {error ? (
        <div className="inline-error" role="alert">
          <Icon name="alert" size={14} />
          <span>{error}</span>
        </div>
      ) : null}
      {lastCommitErrors.length > 0 ? (
        <ul className="import-problems import-problems--error" aria-label="Fehler je Quelle">
          {lastCommitErrors.map((p, i) => (
            <li key={`${p.name}-${i}`}>
              <Icon name="alert" size={12} /> <strong>{p.name}</strong>: {p.text}
            </li>
          ))}
        </ul>
      ) : null}

      {showPreflight && preview ? (
        <div className="import-preview" role="region" aria-label="Import-Vorschau">
          <div className="import-preview__head">
            <strong>Vorschau</strong>
            <span className="import-preview__meta">
              {preview.kind === 'folder' ? 'Ordner' : 'Dateien'}
              {preview.names.length ? ` · ${preview.names.slice(0, 2).join(', ')}${preview.names.length > 2 ? ' …' : ''}` : ''}
            </span>
          </div>
          {preview.failed ? (
            <div className="inline-error" role="alert">
              <Icon name="alert" size={14} />
              <span>{preview.failed}</span>
            </div>
          ) : preview.done ? (
            <>
              <div className="import-preview__stats">
                <span>
                  <strong>{preview.itemCount}</strong> {preview.itemCount === 1 ? 'Datei' : 'Dateien'}
                </span>
                <span>geschätzte Größe: <strong>{sizeLabel(preview.totalBytes)}</strong></span>
                <span className={preview.errors.length ? 'import-preview__bad' : ''}>
                  <strong>{preview.errors.length}</strong> {preview.errors.length === 1 ? 'Fehler' : 'Fehler'}
                </span>
              </div>
              {preview.warnings.length > 0 ? (
                <ul className="import-problems import-problems--warn" aria-label="Hinweise">
                  {preview.warnings.map((w, i) => (
                    <li key={`w-${i}`}>
                      <Icon name="alert" size={12} /> <strong>{w.name}</strong>: {w.text}
                    </li>
                  ))}
                </ul>
              ) : null}
              {preview.errors.length > 0 ? (
                <ul className="import-problems import-problems--error" aria-label="Fehler in der Vorschau">
                  {preview.errors.map((e, i) => (
                    <li key={`e-${i}`}>
                      <Icon name="alert" size={12} /> <strong>{e.name}</strong>: {e.text}
                    </li>
                  ))}
                </ul>
              ) : null}
              {previewItems.length > 0 ? (
                <ul className="import-preview__list" aria-label="Erkannte Quellen">
                  {previewItems.map((it, i) => (
                    <li key={`${it.basename}-${i}`}>
                      <span className="import-preview__name" title={it.basename}>
                        {it.basename}
                      </span>
                      <span className="import-preview__size">{sizeLabel(Number(it.size_bytes) || 0)}</span>
                    </li>
                  ))}
                  {preview.items.length > previewItems.length ? (
                    <li className="import-preview__more">
                      … {preview.items.length - previewItems.length} weitere
                    </li>
                  ) : null}
                </ul>
              ) : null}
              <div className="import-preview__actions">
                <button
                  type="button"
                  className="btn btn--accent btn--sm"
                  onClick={() => void confirmPreview()}
                  disabled={busy || preview.itemCount === 0}
                  data-testid="import-confirm"
                >
                  {copyMode === 'reference' ? 'Referenzieren' : 'Importieren'} ({preview.itemCount})
                </button>
                <button
                  type="button"
                  className="btn btn--sm"
                  onClick={cancelPreview}
                  disabled={busy}
                  data-testid="import-cancel"
                >
                  Abbrechen
                </button>
              </div>
            </>
          ) : (
            <BusyBar active label="Vorschau läuft …" />
          )}
        </div>
      ) : null}

      <div className="panel__section-head" aria-hidden="true">
        <span>Quellen</span>
        <span>{state.items.length}</span>
      </div>
      {state.itemsLoading ? (
        <BusyBar active label="Quellen laden …" />
      ) : state.itemsError ? (
        <div className="inline-error" role="alert">
          <Icon name="alert" size={14} />
          <span>{state.itemsError}</span>
        </div>
      ) : state.items.length === 0 ? (
        <EmptyState
          title="Noch keine Quellen"
          body="Importiere Videos oder Audiodateien, um Tracks und Kandidaten zu erzeugen."
        />
      ) : (
        <ul className="source-list" role="list">
          {state.items.map((item) => {
            const isActive = item.assignment_id === state.selectedAssignmentId;
            const seconds = item.rate > 0 ? (item.frames / item.rate).toFixed(2) : '—';
            return (
              <li key={item.assignment_id}>
                <button
                  type="button"
                  className={`source-row ${isActive ? 'is-active' : ''}`}
                  onClick={() => void selectItem(item.assignment_id)}
                  aria-pressed={isActive}
                  aria-label={`Quelle ${item.basename}`}
                >
                  <Icon name="wave" size={16} />
                  <span className="source-row__name" title={item.basename}>
                    {item.basename}
                  </span>
                  <span className="source-row__meta">
                    {item.channels}ch · {seconds}s
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
