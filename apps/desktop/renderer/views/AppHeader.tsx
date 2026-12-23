import { useCallback, useState } from 'react';
import { t } from '../i18n/index.ts';
import { useStudioStore } from '../state/StudioStore';
import { useStudio } from '../state/StudioProvider';
import { Icon } from '../components/Icon';
import { LogoMark } from '../components/Logo';
import { BatchPanel } from './BatchPanel';
import LoopPanel from './LoopPanel';
import RequestsPanel from './RequestsPanel';
import { SettingsButton } from './SettingsButton';

export function AppHeader({ onBackToSplash }: { onBackToSplash(): void }): JSX.Element {
  const { state, closeProject, loadCandidates } = useStudioStore();
  const { notify, notifyError } = useStudio();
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
      notify(t('common.projectClosed'));
    } catch (err) {
      notifyError(err, t('common.closeProjectFailed'));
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
      <div className="app-header__meta" />
      <div className="app-header__actions">
        <RequestsPanel onChange={handleBatchChange} />
        <BatchPanel onChange={handleBatchChange} />
        <LoopPanel />
        <button type="button" className="btn btn--ghost" onClick={() => void handleClose()} disabled={busy}>
          <Icon name="close" size={14} />
          {t('common.closeProject')}
        </button>
        <SettingsButton />
      </div>
    </header>
  );
}
