import { StrictMode, useCallback, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './studio.css';
import { StudioProvider } from './state/StudioProvider';
import { StudioStoreProvider } from './state/StudioStore';
import { AppView } from './views/AppView';
import { readStudio } from './state/studio-api';
import { startLang } from './state/prefs';
import { getLang, setLang, t } from './i18n/index.ts';
import { useLang } from './i18n/useLang.ts';

declare global {
  namespace JSX {
    type Element = import('react').JSX.Element;
  }
}

const rootEl = document.getElementById('root');
if (!rootEl) {
  throw new Error('Root element is missing.');
}

// Vor dem ersten Zeichnen, damit nie kurz die andere Sprache erscheint.
setLang(startLang(readStudio()?.lang));
document.documentElement.lang = getLang();

function Boot(): JSX.Element {
  // Ein Sprachwechsel zeichnet von hier aus alles neu; der Zustand bleibt.
  useLang();
  const [fatal, setFatal] = useState<string | null>(null);
  const checked = useRef(false);

  const bootCheck = useCallback(() => {
    if (checked.current) return;
    checked.current = true;
    const studio = readStudio();
    if (!studio) {
      setFatal(t('common.boot.noBridge'));
      return;
    }
    studio
      .call('hello', { protocol_version: 1 })
      .then((res) => {
        const version = (res as { protocol_version?: unknown } | null | undefined)?.protocol_version;
        if (version !== 1) {
          setFatal(t('common.boot.badProtocol'));
        }
      })
      .catch((err: unknown) => {
        const message = err instanceof Error ? err.message : t('common.boot.unknownError');
        setFatal(t('common.boot.noAnswer', { message }));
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
