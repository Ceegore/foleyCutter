import { codeOf, describeError } from '../state/errors';
import { Icon } from './Icon';

/** Fehlerzeile: lesbarer Text, Rohcode im Tooltip und als `data-code`. */
export function InlineError({ error, prefix }: { error: unknown; prefix?: string }): JSX.Element {
  const code = codeOf(error);
  return (
    <div className="inline-error" role="alert" title={code ?? undefined} data-code={code ?? undefined}>
      <Icon name="alert" size={14} />
      <span>
        {prefix ? `${prefix} ` : ''}
        {describeError(error)}
      </span>
    </div>
  );
}
