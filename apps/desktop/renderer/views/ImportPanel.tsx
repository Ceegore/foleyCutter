import { useCallback, useRef, useState } from 'react';
import { useStudio } from '../state/StudioProvider';
import { useStudioStore } from '../state/StudioStore';
import { Icon } from '../components/Icon';
import { BusyBar, EmptyState } from '../components/Busy';
import type { ImportedItem } from '../state/studio-api';

interface CommitResult {
  items?: ImportedItem[];
  errors?: Array<{ basename?: string; path?: string; code?: string; message?: string }>;
}

interface ImportErrorShape {
  token?: string;
  names?: string[];
}

async function newMutationToken(): Promise<string> {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

export function ImportPanel(): JSX.Element {
  const { studio, notify } = useStudio();
  const { state, refreshItemsAndCandidates, selectItem } = useStudioStore();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [lastImport, setLastImport] = useState<{ count: number; errors: number } | null>(null);
  const busyRef = useRef(false);

  const commit = useCallback(
    async (token: string, names: string[]) => {
      if (!studio) return;
      if (busyRef.current) return;
      busyRef.current = true;
      setBusy(true);
      setError(null);
      try {
        const mutation_token = await newMutationToken();
        const res = (await studio.call('import.commit', {
          path_token: token,
          copy_mode: 'copy',
          recurse: true,
          mutation_token,
        })) as CommitResult;
        const items = Array.isArray(res?.items) ? res.items : [];
        const errors = Array.isArray(res?.errors) ? res.errors : [];
        setLastImport({ count: items.length, errors: errors.length });
        notify(
          `Import: ${items.length} ${items.length === 1 ? 'Datei' : 'Dateien'}${
            errors.length ? `, ${errors.length} Fehler` : ''
          }`,
          errors.length ? 'error' : 'info',
        );
        const firstId = items[0]?.assignment_id ?? null;
        await refreshItemsAndCandidates(firstId);
        if (firstId) await selectItem(firstId);
        if (errors.length) {
          setError(
            errors
              .slice(0, 3)
              .map((e) => `${e.basename ?? e.path ?? names[0] ?? 'Datei'}: ${e.message ?? e.code ?? 'Fehler'}`)
              .join(' · '),
          );
        }
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'Import fehlgeschlagen';
        setError(msg);
        notify(`Import fehlgeschlagen: ${msg}`, 'error');
      } finally {
        busyRef.current = false;
        setBusy(false);
      }
    },
    [studio, notify, refreshItemsAndCandidates, selectItem],
  );

  const pickFiles = useCallback(async () => {
    if (!studio) return;
    setError(null);
    try {
      const choice = await studio.choose('files');
      if (!choice) return;
      await commit(choice.token, choice.names);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Dialogfehler');
    }
  }, [studio, commit]);

  const onDrop = useCallback(
    async (files: FileList | null) => {
      if (!studio || !files || files.length === 0) return;
      setError(null);
      try {
        const dropped = Array.from(files);
        const res = (await studio.drop(dropped)) as ImportErrorShape;
        if (!res?.token) {
          setError('Datei-Drop konnte nicht autorisiert werden.');
          return;
        }
        await commit(res.token, res.names ?? []);
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Drop fehlgeschlagen');
      }
    },
    [studio, commit],
  );

  return (
    <section className="panel panel--import" aria-label="Import">
      <header className="panel__head">
        <h2>
          <Icon name="import" size={16} /> Import
        </h2>
        <button
          type="button"
          className="btn btn--accent btn--sm"
          onClick={() => void pickFiles()}
          disabled={busy || !studio}
          data-testid="import-files"
        >
          Dateien wählen…
        </button>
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
          <span>oder „Dateien wählen…“ verwenden</span>
        </div>
      </div>

      <BusyBar active={busy} label="Import läuft …" />
      {lastImport ? (
        <div className="import-summary">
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
