// Texte für Fehler- und Warncodes in der aktuellen Sprache; sie stehen in
// i18n/locales/*/errors.json. Der Rohcode gehört in den Tooltip (`codeOf`).
import { hasKey, t } from '../i18n/index.ts';

/** Text zum Code aus einer Tabelle von errors.json, sonst null. */
function known(table: 'code' | 'warning' | 'importWarning' | 'exportReason', code: string): string | null {
  const key = `errors.${table}.${code}`;
  return hasKey(key) ? t(key) : null;
}

const CODE = /^[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*(?=$|:)/;

function rawText(err: unknown): string {
  if (err instanceof Error) return err.message;
  if (typeof err === 'string') return err;
  return '';
}

/** Rohcode für Tooltip und `data-code`; null bei bereits lesbarem Text. */
export function codeOf(err: unknown): string | null {
  return CODE.exec(rawText(err))?.[0] ?? null;
}

export function describeError(err: unknown): string {
  const raw = rawText(err);
  if (!raw) return t('errors.unknown');
  const code = codeOf(raw);
  if (!code) return raw;
  const text = known('code', code);
  if (text) return text;
  // `CODE: Text` der Engine; `CODE:wert` ist nur eine Zusatzangabe.
  const sent = raw.startsWith(': ', code.length) ? raw.slice(code.length + 2).trim() : '';
  return sent || t('errors.unexpected', { raw });
}

export function describeWarning(code: string): string {
  return known('warning', code) ?? code;
}

/** Vorschau und Importergebnis nennen dieselben Warncodes. */
export function describeImportWarning(code: string): string {
  return known('importWarning', code) ?? code;
}

/** Gründe je Variante in der Exportvorschau und Befunde von „Export prüfen“. */
export function describeExportReason(code: string): string {
  const text = known('exportReason', code);
  if (text) return text;
  if (code.startsWith('artifact_')) return t('errors.artifactUnavailable');
  if (code.startsWith('review_')) return t('errors.notAccepted');
  return describeError(code);
}
