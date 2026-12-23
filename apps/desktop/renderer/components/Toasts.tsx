import { t } from '../i18n/index.ts';
import { useStudio } from '../state/StudioProvider';
import { Icon } from './Icon';

export function Toasts(): JSX.Element | null {
  const { toasts, dismissToast } = useStudio();
  if (!toasts.length) return null;
  return (
    <div className="toast-stack" role="status" aria-live="polite">
      {toasts.map((toast) => (
        <div
          key={toast.id}
          className={`toast toast--${toast.tone}`}
          title={toast.code ?? undefined}
          data-code={toast.code ?? undefined}
        >
          <Icon name={toast.tone === 'error' ? 'alert' : 'dot'} size={14} />
          <span>{toast.text}</span>
          <button
            type="button"
            className="toast__close"
            aria-label={t('common.closeNotice')}
            onClick={() => dismissToast(toast.id)}
          >
            <Icon name="close" size={12} />
          </button>
        </div>
      ))}
    </div>
  );
}
