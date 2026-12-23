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
