import { t } from '../i18n/index.ts';

export function BusyBar({ active, label }: { active: boolean; label?: string }): JSX.Element | null {
  if (!active) return null;
  return (
    <div className="busybar" role="status" aria-live="polite">
      <span className="busybar__dot" />
      <span>{label ?? t('common.pleaseWait')}</span>
    </div>
  );
}

export function EmptyState({
  title,
  body,
  children,
}: {
  title: string;
  body: string;
  children?: React.ReactNode;
}): JSX.Element {
  return (
    <div className="empty">
      <div className="empty__title">{title}</div>
      <p className="empty__body">{body}</p>
      {children}
    </div>
  );
}
