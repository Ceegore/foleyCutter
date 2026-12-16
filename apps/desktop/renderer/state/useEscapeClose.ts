import { useEffect, useRef } from 'react';

/**
 * Schliesst den aktiven Dialog mit Escape. Gesperrte Dialoge ignorieren die
 * Taste, solange eine Aktion laeuft; der Fokus bleibt unberuehrt.
 */
export function useEscapeClose(active: boolean, onClose: () => void, disabled = false): void {
  const closeRef = useRef(onClose);
  const disabledRef = useRef(disabled);
  closeRef.current = onClose;
  disabledRef.current = disabled;

  useEffect(() => {
    if (!active) return undefined;
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key !== 'Escape' || ev.defaultPrevented) return;
      if (ev.altKey || ev.ctrlKey || ev.metaKey) return;
      if (disabledRef.current) return;
      ev.preventDefault();
      closeRef.current();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [active]);
}
