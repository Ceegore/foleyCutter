import { useCallback, useState } from 'react';
import { useStudioStore } from '../state/StudioStore';
import { useStudio } from '../state/StudioProvider';
import { Icon } from '../components/Icon';
import { LogoMark } from '../components/Logo';
import { BatchPanel } from './BatchPanel';
import LoopPanel from './LoopPanel';
import RequestsPanel from './RequestsPanel';

export function AppHeader({ onBackToSplash }: { onBackToSplash(): void }): JSX.Element {
  const { state, closeProject, loadCandidates } = useStudioStore();
  const { notify } = useStudio();
  const [busy, setBusy] = useState(false);
  const handleBatchChange = useCallback(async () => {
    // Ein Batch erzeugt Kandidaten, aendert aber weder Quellenartefakte noch
    // die Trackachse. Ein voller items/loaded-Refresh wuerde die gewaehlte
    // Quelle und Variante zuruecksetzen.
    await loadCandidates();
  }, [loadCandidates]);

  const handleClose = async () => {
    setBusy(true);
    try {
      await closeProject();
      onBackToSplash();
      notify('Projekt geschlossen');
    } catch (err) {
      notify(
        `Projekt schließen fehlgeschlagen: ${err instanceof Error ? err.message : 'Unbekannter Fehler'}`,
        'error',
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <header className="app-header">
      <div className="app-header__brand">
        <LogoMark size={26} />
        <div>
          <div className="app-header__title">Foley Sound Studio</div>
          <div className="app-header__sub">{state.projectName || '—'}</div>
        </div>
      </div>
      <div className="app-header__meta">
        <span className="badge badge--muted">Projekt {state.projectId ? state.projectId.slice(0, 8) : '—'}</span>
      </div>
      <div className="app-header__actions">
        <RequestsPanel onChange={handleBatchChange} />
        <BatchPanel onChange={handleBatchChange} />
        <LoopPanel />
        <button type="button" className="btn btn--ghost" onClick={() => void handleClose()} disabled={busy}>
          <Icon name="close" size={14} />
          Projekt schließen
        </button>
      </div>
    </header>
  );
}
