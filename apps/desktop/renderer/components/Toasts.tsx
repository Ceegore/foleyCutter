import { useStudio } from '../state/StudioProvider';
import { Icon } from './Icon';

export function Toasts(): JSX.Element | null {
  const { toasts, dismissToast } = useStudio();
  if (!toasts.length) return null;
  return (
    <div className="toast-stack" role="status" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} className={`toast toast--${t.tone}`}>
          <Icon name={t.tone === 'error' ? 'alert' : 'dot'} size={14} />
          <span>{t.text}</span>
          <button
            type="button"
            className="toast__close"
            aria-label="Hinweis schließen"
            onClick={() => dismissToast(t.id)}
          >
            <Icon name="close" size={12} />
          </button>
        </div>
      ))}
    </div>
  );
}
