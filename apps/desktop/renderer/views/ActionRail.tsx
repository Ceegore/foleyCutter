import { useCallback, useEffect, useMemo, useState } from 'react';
import { t } from '../i18n/index.ts';
import { useStudio } from '../state/StudioProvider';
import { useStudioStore } from '../state/StudioStore';
import { Icon } from '../components/Icon';
import { ExportDialog } from './ExportDialog';

export function ActionRail(): JSX.Element {
  const { studio } = useStudio();
  const { state } = useStudioStore();
  const [open, setOpen] = useState(false);
  /** Hat das Projekt ein Exportziel, und wartet dort ein unterbrochener Lauf? */
  const [last, setLast] = useState<{ pending: boolean } | null>(null);

  // Stabile Identität: der Dialog setzt seinen Fokus neu, sobald sich onClose ändert.
  const close = useCallback(() => setOpen(false), []);

  useEffect(() => {
    if (!studio || open) return undefined;
    let live = true;
    const check = async () => {
      const memory = await studio.exportMemory();
      if (!memory?.target) return null;
      const status = (await studio.call('export.status', {
        target_token: memory.target.token,
        kind: memory.kind,
      })) as { pending?: boolean };
      return { pending: status?.pending === true };
    };
    check().then(
      (next) => {
        if (live) setLast(next);
      },
      () => undefined, // der Dialog prüft das Ziel selbst und meldet Fehler
    );
    return () => {
      live = false;
    };
  }, [studio, state.projectId, open]);

  const accepted = useMemo(() => state.candidates.filter((c) => c.decision === 'accepted').length, [state.candidates]);
  const selected = state.selectedCandidateId;

  return (
    <div className="action-rail" role="contentinfo">
      <div className="action-rail__metric">
        <span className="action-rail__key">{t('common.metricSources')}</span>
        <span className="action-rail__val">{state.items.length}</span>
      </div>
      <div className="action-rail__metric">
        <span className="action-rail__key">{t('common.metricClips')}</span>
        <span className="action-rail__val">{state.candidates.length}</span>
      </div>
      <div className="action-rail__metric">
        <span className="action-rail__key">{t('common.metricReady')}</span>
        <span className="action-rail__val">{accepted}</span>
      </div>
      <div className="action-rail__metric">
        <span className="action-rail__key">{t('common.metricSelected')}</span>
        <span className="action-rail__val">{selected ? '1' : '0'}</span>
      </div>
      <div className="action-rail__spacer" />
      {last?.pending ? (
        <button
          type="button"
          className="btn"
          onClick={() => setOpen(true)}
          data-testid="recovery"
          title={t('common.recoveryHint')}
        >
          <Icon name="alert" size={14} />
          {t('common.recovery')}
        </button>
      ) : null}
      <button
        type="button"
        className="btn btn--accent"
        onClick={() => setOpen(true)}
        // Nach einem Export bleibt der Dialog erreichbar: prüfen, wiederherstellen
        // oder zurückgenommene Varianten aus einem verwalteten Ziel entfernen.
        disabled={accepted === 0 && last === null}
        data-testid="export"
        title={
          accepted > 0
            ? t('common.exportStart')
            : last
              ? t('common.exportRevisit')
              : t('common.exportNeedsClip')
        }
      >
        <Icon name="export" size={14} />
        {t('common.exportButton', { n: accepted })}
      </button>
      {open ? <ExportDialog onClose={close} /> : null}
    </div>
  );
}
