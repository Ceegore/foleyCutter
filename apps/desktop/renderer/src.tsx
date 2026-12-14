import { StrictMode, useCallback, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './studio.css';
import { StudioProvider } from './state/StudioProvider';
import { StudioStoreProvider } from './state/StudioStore';
import { AppView } from './views/AppView';
import { readStudio } from './state/studio-api';

declare global {
  namespace JSX {
    type Element = import('react').JSX.Element;
  }
}

const rootEl = document.getElementById('root');
if (!rootEl) {
  throw new Error('Wurzelelement fehlt.');
}

function Boot(): JSX.Element {
  const [fatal, setFatal] = useState<string | null>(null);
  const checked = useRef(false);

  const bootCheck = useCallback(() => {
    if (checked.current) return;
    checked.current = true;
    const studio = readStudio();
    if (!studio) {
      setFatal('Die Desktop-Brücke ist nicht verfügbar. Bitte die Anwendung im Electron-Fenster starten.');
      return;
    }
    studio
      .call('hello', { protocol_version: 1 })
      .then((res) => {
        const version = (res as { protocol_version?: unknown } | null | undefined)?.protocol_version;
        if (version !== 1) {
          setFatal('Der Controller meldet ein inkompatibles Protokoll.');
        }
      })
      .catch((err: unknown) => {
        const message = err instanceof Error ? err.message : 'Unbekannter Fehler';
        setFatal(`Der Controller antwortet nicht: ${message}`);
      });
  }, []);

  useEffect(() => {
    bootCheck();
  }, [bootCheck]);

  if (fatal) {
    return (
      <div className="boot-error" role="alert">
        <h1>Foley Sound Studio</h1>
        <p>{fatal}</p>
      </div>
    );
  }

  return (
    <StudioProvider>
      <StudioStoreProvider>
        <AppView />
      </StudioStoreProvider>
    </StudioProvider>
  );
}

createRoot(rootEl).render(
  <StrictMode>
    <Boot />
  </StrictMode>,
);
