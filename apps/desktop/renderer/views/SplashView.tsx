import { useCallback, useEffect, useRef, useState } from 'react';
import { t } from '../i18n/index.ts';
import { useStudio } from '../state/StudioProvider';
import { useStudioStore } from '../state/StudioStore';
import type { ChooseResult, RecentProject } from '../state/studio-api';
import { Icon } from '../components/Icon';
import { LogoMark, WaveIllustration } from '../components/Logo';
import { BusyBar } from '../components/Busy';
import { InlineError } from '../components/InlineError';
import { rawError } from './panelBridge';
import { SettingsButton } from './SettingsButton';
import './splash.css';

interface ProjectResult {
  project_id?: string;
  name?: string;
  root?: string;
}

export function SplashView({ onReady }: { onReady(): void }): JSX.Element {
  const { studio, connected, helloError, notify } = useStudio();
  const { openProject } = useStudioStore();
  const [busy, setBusy] = useState<'create' | 'open' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [recent, setRecent] = useState<RecentProject[]>([]);
  const busyRef = useRef(false);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    const read = studio?.recent;
    read?.().then(
      (list) => {
        if (mountedRef.current) setRecent(list);
      },
      () => undefined, // Komfort; öffnen geht auch über den Dialog
    );
    return () => {
      mountedRef.current = false;
    };
  }, [studio]);

  const run = useCallback(
    async (kind: 'create' | 'open', pick: () => Promise<ChooseResult | null>) => {
      if (!studio || busyRef.current) return;
      busyRef.current = true;
      setError(null);
      setBusy(kind);
      try {
        const choice = await pick();
        if (!choice) return;
        const res = (await studio.call(kind === 'create' ? 'project.create' : 'project.open', {
          path_token: choice.token,
        })) as ProjectResult;
        if (!res || typeof res.project_id !== 'string' || !res.project_id) throw new Error('BAD_RESULT');
        await openProject(res);
        onReady();
        notify(
          res.name
            ? t(kind === 'create' ? 'common.projectCreatedNamed' : 'common.projectOpenedNamed', { name: res.name })
            : t(kind === 'create' ? 'common.projectCreated' : 'common.projectOpened'),
        );
      } catch (err) {
        if (mountedRef.current) setError(rawError(err));
      } finally {
        busyRef.current = false;
        if (mountedRef.current) setBusy(null);
      }
    },
    [studio, openProject, notify, onReady],
  );

  const forget = useCallback(
    async (id: string) => {
      try {
        const list = await studio?.forgetRecent(id);
        if (list && mountedRef.current) setRecent(list);
      } catch (err) {
        if (mountedRef.current) setError(rawError(err));
      }
    },
    [studio],
  );

  const disabled = !connected || busy !== null;
  return (
    <div className="splash" aria-label={t('common.startScreen')}>
      <div className="splash__brand">
        <LogoMark size={52} />
        <div>
          <div className="splash__title">Foley Sound Studio</div>
          <div className="splash__subtitle">{t('common.tagline')}</div>
        </div>
        <span className={`splash__status splash__status--${connected ? 'ok' : helloError ? 'bad' : 'pending'}`}>
          <span className="splash__status-dot" />
          {t(connected ? 'common.engineConnected' : helloError ? 'common.engineOffline' : 'common.engineConnecting')}
        </span>
        <SettingsButton />
      </div>

      <div className="splash__hero" aria-hidden="true">
        <WaveIllustration />
      </div>

      <div className="splash__panel">
        <div className="splash__copy">
          <h1>{t('common.startProject')}</h1>
          <p>{t('common.startProjectHint')}</p>
        </div>
        <div className="splash__actions">
          <button
            type="button"
            className="btn btn--accent"
            onClick={() => void run('create', () => studio!.choose('create'))}
            disabled={disabled}
            data-testid="project-create"
          >
            <Icon name="folderNew" />
            {t('common.createProject')}
          </button>
          <button
            type="button"
            className="btn"
            onClick={() => void run('open', () => studio!.choose('open'))}
            disabled={disabled}
            data-testid="project-open"
          >
            <Icon name="folder" />
            {t('common.openProject')}
          </button>
        </div>
        {recent.length > 0 ? (
          <section className="splash-recent" aria-labelledby="splash-recent-title">
            <h2 id="splash-recent-title">{t('common.recentProjects')}</h2>
            <ul>
              {recent.map((p) => (
                <li key={p.id}>
                  <button
                    type="button"
                    className="splash-recent__open"
                    onClick={() => void run('open', () => studio!.openRecent(p.id))}
                    disabled={disabled}
                    title={p.folder}
                    data-testid="project-recent"
                  >
                    <strong>{p.name}</strong>
                    <span>{p.folder}</span>
                  </button>
                  <button
                    type="button"
                    className="btn btn--icon btn--ghost"
                    onClick={() => void forget(p.id)}
                    disabled={disabled}
                    aria-label={t('common.forgetProject', { name: p.name })}
                    title={t('common.forgetProjectHint')}
                  >
                    <Icon name="close" size={12} />
                  </button>
                </li>
              ))}
            </ul>
          </section>
        ) : null}
        {busy ? (
          <BusyBar active label={t(busy === 'create' ? 'common.creatingProject' : 'common.openingProject')} />
        ) : null}
        {error ? <InlineError error={error} /> : null}
      </div>

      <div className="splash__footer">
        <span>{t('common.privacyNote')}</span>
      </div>
    </div>
  );
}
