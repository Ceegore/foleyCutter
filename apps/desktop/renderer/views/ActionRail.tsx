import { useMemo, useState } from 'react';
import { useStudioStore } from '../state/StudioStore';
import { Icon } from '../components/Icon';
import { ExportDialog } from './ExportDialog';

export function ActionRail(): JSX.Element {
  const { state } = useStudioStore();
  const [showExport, setShowExport] = useState(false);
  const [showRecovery, setShowRecovery] = useState(false);

  const accepted = useMemo(() => state.candidates.filter((c) => c.decision === 'accepted').length, [state.candidates]);
  const selected = state.selectedCandidateId;

  return (
    <div className="action-rail" role="contentinfo">
      <div className="action-rail__metric">
        <span className="action-rail__key">Quellen</span>
        <span className="action-rail__val">{state.items.length}</span>
      </div>
      <div className="action-rail__metric">
        <span className="action-rail__key">Varianten</span>
        <span className="action-rail__val">{state.candidates.length}</span>
      </div>
      <div className="action-rail__metric">
        <span className="action-rail__key">Exportbereit</span>
        <span className="action-rail__val">{accepted}</span>
      </div>
      <div className="action-rail__metric">
        <span className="action-rail__key">Auswahl</span>
        <span className="action-rail__val">{selected ? '1' : '0'}</span>
      </div>
      <div className="action-rail__spacer" />
      <button
        type="button"
        className="btn btn--accent"
        onClick={() => setShowExport(true)}
        disabled={accepted === 0}
        data-testid="export"
        title={accepted === 0 ? 'Mindestens eine akzeptierte Variante erforderlich' : 'Export starten'}
      >
        <Icon name="export" size={14} />
        Export ({accepted})
      </button>
      <button
        type="button"
        className="btn"
        onClick={() => setShowRecovery(true)}
        data-testid="recovery"
        title="Unterbrochenen Export prüfen und wiederherstellen"
      >
        Wiederherstellung
      </button>
      {showExport ? <ExportDialog onClose={() => setShowExport(false)} /> : null}
      {showRecovery ? <ExportDialog onClose={() => setShowRecovery(false)} /> : null}
    </div>
  );
}
