import type { ChangeEvent } from 'react';

export function NumberField({
  label,
  value,
  onChange,
  min,
  max,
  step = 1,
  disabled,
  suffix,
  testId,
}: {
  label: string;
  value: number;
  onChange(next: number): void;
  min?: number;
  max?: number;
  step?: number;
  disabled?: boolean;
  suffix?: string;
  testId?: string;
}): JSX.Element {
  const handle = (ev: ChangeEvent<HTMLInputElement>) => {
    const parsed = Number.parseInt(ev.target.value, 10);
    if (Number.isFinite(parsed)) onChange(parsed);
  };
  return (
    <label className="field">
      <span className="field__label">{label}</span>
      <span className="field__input">
        <input
          type="number"
          inputMode="numeric"
          min={min}
          max={max}
          step={step}
          value={value}
          onChange={handle}
          disabled={disabled}
          data-testid={testId}
          aria-label={label}
        />
        {suffix ? <span className="field__suffix">{suffix}</span> : null}
      </span>
    </label>
  );
}

export function TextField({
  label,
  value,
  onChange,
  placeholder,
  disabled,
  testId,
}: {
  label: string;
  value: string;
  onChange(next: string): void;
  placeholder?: string;
  disabled?: boolean;
  testId?: string;
}): JSX.Element {
  return (
    <label className="field">
      <span className="field__label">{label}</span>
      <span className="field__input">
        <input
          type="text"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          disabled={disabled}
          data-testid={testId}
          aria-label={label}
        />
      </span>
    </label>
  );
}
