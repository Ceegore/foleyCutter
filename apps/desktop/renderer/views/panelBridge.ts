// Kleine Helfer der Seitenpanels.
import { codeOf } from '../state/errors';

/** Vollständige Fehlerangabe zum Anzeigen: `CODE` oder `CODE: Text der Engine`. */
export function rawError(err: unknown): string {
  return err instanceof Error ? err.message : String(err ?? '');
}

export function rawCode(err: unknown): string {
  return codeOf(err) ?? rawError(err);
}

/** Rohcode nur, wenn es wirklich einer ist (für `title` und `data-code`). */
export function codeProps(err: unknown): { title?: string; 'data-code'?: string } {
  const code = codeOf(err);
  return code === null ? {} : { title: code, 'data-code': code };
}

export function readLocal(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function writeLocal(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* Merkhilfe */
  }
}
