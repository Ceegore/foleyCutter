import { useRef, useState } from 'react';
import { useStudioStore } from '../state/StudioStore';
import { useStudio } from '../state/StudioProvider';
import { SplashView } from './SplashView';
import { AppHeader } from './AppHeader';
import { ImportPanel } from './ImportPanel';
import { CenterView } from './CenterView';
import { RightRail } from './RightRail';
import { ActionRail } from './ActionRail';
import { Toasts } from '../components/Toasts';

export function AppView(): JSX.Element {
  const { state } = useStudioStore();
  const { helloError, connected } = useStudio();
  const [showSplash, setShowSplash] = useState(!state.projectId);
  const playbackRef = useRef<
    ((ids: string[], loop: boolean, nextRound?: () => Promise<string[]>) => void) | null
  >(null);

  if (!connected && helloError) {
    return (
      <div className="boot-error" role="alert">
        <h1>Controller nicht erreichbar</h1>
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
        <RightRail
          onSequence={(ids, loop, nextRound) => {
            playbackRef.current?.(ids, loop, nextRound);
          }}
        />
      </main>
      <ActionRail />
      <Toasts />
    </div>
  );
}
