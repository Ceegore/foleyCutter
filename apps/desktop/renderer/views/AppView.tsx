import { useCallback, useRef, useState } from 'react';
import { t } from '../i18n/index.ts';
import { useStudioStore } from '../state/StudioStore';
import { useStudio } from '../state/StudioProvider';
import { SplashView } from './SplashView';
import { AppHeader } from './AppHeader';
import { ImportPanel } from './ImportPanel';
import { CenterView, type PlaySequence } from './CenterView';
import { RightRail } from './RightRail';
import { ActionRail } from './ActionRail';
import { Toasts } from '../components/Toasts';

export function AppView(): JSX.Element {
  const { state } = useStudioStore();
  const { helloError, connected } = useStudio();
  const [showSplash, setShowSplash] = useState(!state.projectId);
  const playbackRef = useRef<PlaySequence | null>(null);
  const playSequence = useCallback<PlaySequence>((candidates, loop, nextRound) => {
    playbackRef.current?.(candidates, loop, nextRound);
  }, []);

  if (!connected && helloError) {
    return (
      <div className="boot-error" role="alert">
        <h1>{t('common.engineUnreachable')}</h1>
        <p>{helloError}</p>
      </div>
    );
  }

  if (showSplash || !state.projectId) {
    return (
      <>
        <SplashView onReady={() => setShowSplash(false)} />
        <Toasts />
      </>
    );
  }

  return (
    <div className="app-shell">
      <AppHeader onBackToSplash={() => setShowSplash(true)} />
      <main className="app-grid">
        <ImportPanel />
        <CenterView playbackRef={playbackRef} />
        <RightRail onSequence={playSequence} />
      </main>
      <ActionRail />
      <Toasts />
    </div>
  );
}
