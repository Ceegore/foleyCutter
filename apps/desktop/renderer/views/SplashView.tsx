import { useCallback, useState } from 'react';
import { useStudio } from '../state/StudioProvider';
import { useStudioStore } from '../state/StudioStore';
import { Icon } from '../components/Icon';
import { LogoMark, WaveIllustration } from '../components/Logo';
import { BusyBar } from '../components/Busy';

interface ProjectResult {
  project_id?: string;
  name?: string;
  root?: string;
  epoch?: string;
  schema_version?: number;
}

export function SplashView({ onReady }: { onReady(): void }): JSX.Element {
  const { studio, connected, helloError, notify } = useStudio();
  const { openProject } = useStudioStore();
  const [busy, setBusy] = useState<'create' | 'open' | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handle = useCallback(
    async (kind: 'create' | 'open') => {
      if (!studio) {
        setError('Desktop-Brücke nicht verfügbar.');
        return;
      }
      setError(null);
      setBusy(kind);
      try {
        const choice = await studio.choose(kind);
        if (!choice) {
          setBusy(null);
          return;
        }
        const method = kind === 'create' ? 'project.create' : 'project.open';
        const res = (await studio.call(method, { path_token: choice.token })) as ProjectResult;
        if (!res || typeof res.project_id !== 'string' || !res.project_id) {
          throw new Error('Controller lieferte keine gültige Projekt-ID.');
        }
        await openProject(res);
        onReady();
        notify(
          kind === 'create'
            ? `Projekt angelegt${res.name ? `: ${res.name}` : ''}`
            : `Projekt geöffnet${res.name ? `: ${res.name}` : ''}`,
        );
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'Unbekannter Fehler';
        setError(msg);
        notify(`Projekt ${kind === 'create' ? 'erstellen' : 'öffnen'} fehlgeschlagen: ${msg}`, 'error');
      } finally {
        setBusy(null);
      }
    },
    [studio, openProject, notify, onReady],
  );

  const disabled = !connected || !!busy;
  return (
    <div className="splash" aria-label="Startbildschirm">
      <div className="splash__brand">
        <LogoMark size={52} />
        <div>
          <div className="splash__title">Foley Sound Studio</div>
          <div className="splash__subtitle">Lokale Foley-Aufbereitung · P0c / P1d</div>
        </div>
        <span className={`splash__status splash__status--${connected ? 'ok' : helloError ? 'bad' : 'pending'}`}>
          <span className="splash__status-dot" />
          {connected ? 'Controller verbunden' : helloError ? 'Controller offline' : 'Verbinde …'}
        </span>
      </div>

      <div className="splash__hero" aria-hidden="true">
        <WaveIllustration />
      </div>

      <div className="splash__panel">
        <div className="splash__copy">
          <h1>Projekt starten</h1>
          <p>
            Alle Audio- und Zustandsdaten bleiben im gewählten lokalen Projektordner. Für neue Projekte muss der
            Ordner leer sein oder ein neuer Unterordner gewählt werden.
          </p>
        </div>
        <div className="splash__actions">
          <button
            type="button"
            className="btn btn--accent"
            onClick={() => void handle('create')}
            disabled={disabled}
            data-testid="project-create"
          >
            <Icon name="folderNew" />
            Neues Projekt anlegen
          </button>
          <button
            type="button"
            className="btn"
            onClick={() => void handle('open')}
            disabled={disabled}
            data-testid="project-open"
          >
            <Icon name="folder" />
            Vorhandenes Projekt öffnen
          </button>
        </div>
        {busy ? <BusyBar active label={busy === 'create' ? 'Projekt wird angelegt…' : 'Projekt wird geöffnet…'} /> : null}
        {error ? (
          <div className="inline-error" role="alert">
            <Icon name="alert" size={14} />
            <span>{error}</span>
          </div>
        ) : null}
      </div>

      <div className="splash__footer">
        <span>Keine Telemetrie · Netzwerk aus</span>
        <span>Strg+Cmd / Alt · Tastaturfreundlich</span>
      </div>
    </div>
  );
}
