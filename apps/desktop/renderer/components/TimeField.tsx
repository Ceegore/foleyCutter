import { useEffect, useId, useRef, useState } from 'react';
import { formatTime, frameTitle, parseTime } from '../state/timing';
import { t } from '../i18n/index.ts';

/**
 * Zeitfeld in Sekunden. Getippter Text bleibt bis Enter oder Verlassen des
 * Feldes unangetastet; erst dann wird geprüft und übernommen.
 */
export function TimeField({
  label,
  frame,
  rate,
  onCommit,
  testId,
}: {
  label: string;
  frame: number | null;
  rate: number;
  /** Liefert einen Fehlertext, wenn der Wert nicht übernommen wurde. */
  onCommit(frame: number): string | null;
  testId?: string;
}): JSX.Element {
  const shown = frame == null ? '' : formatTime(frame, rate);
  const [draft, setDraft] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const errorId = useId();
  const skipBlur = useRef(false);

  // Eine Änderung von außen (Ziehen, andere Variante) ersetzt alte Eingaben.
  useEffect(() => {
    setDraft(null);
    setError(null);
  }, [frame, rate]);

  const commit = () => {
    if (draft === null) return;
    if (draft.trim() === shown) {
      setDraft(null);
      setError(null);
      return;
    }
    const parsed = parseTime(draft, rate);
    const problem = parsed === null ? t('editor.timeInvalid') : onCommit(parsed);
    setError(problem);
    if (!problem) setDraft(null);
  };

  return (
    <label className="field">
      <span className="field__label">{label}</span>
      <span className="field__input">
        <input
          type="text"
          inputMode="decimal"
          spellCheck={false}
          value={draft ?? shown}
          placeholder="—"
          onChange={(e) => {
            setDraft(e.target.value);
            setError(null);
          }}
          onFocus={(e) => e.target.select()}
          onBlur={() => {
            if (!skipBlur.current) commit();
            skipBlur.current = false;
          }}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault();
              commit();
            } else if (e.key === 'Escape') {
              e.preventDefault();
              skipBlur.current = true;
              setDraft(null);
              setError(null);
              e.currentTarget.blur();
            }
          }}
          aria-label={label}
          aria-invalid={error !== null}
          aria-describedby={error ? errorId : undefined}
          title={frameTitle(frame)}
          data-testid={testId}
        />
      </span>
      {error ? (
        <span className="field__error" id={errorId} role="alert">
          {error}
        </span>
      ) : null}
    </label>
  );
}
