// Sprache der Oberflaeche: Englisch ('en') oder Deutsch ('de').
//
// Texte stehen in ./locales/<sprache>/<bereich>.json als flache Tabellen.
// Ein Schluessel ist "<bereich>.<name>", zum Beispiel t('review.accept').
// Platzhalter stehen als {name} im Text. Gibt es zu einem Schluessel die
// Formen <name>_one und <name>_other, waehlt t() nach vars.count.
//
// Dieses Modul bleibt frei von React und DOM-Pflichten, damit es auch in den
// Node-Tests laeuft. Deshalb werden Module hier mit Endung importiert.
import { LOCALES } from './locales.ts';

export type Lang = 'en' | 'de';
export type Vars = Record<string, string | number>;

export const LANGS: readonly Lang[] = ['en', 'de'];
export const DEFAULT_LANG: Lang = 'en';

let current: Lang = DEFAULT_LANG;
const listeners = new Set<() => void>();

export function isLang(value: unknown): value is Lang {
  return value === 'en' || value === 'de';
}

export function getLang(): Lang {
  return current;
}

/** Stellt die Sprache um und benachrichtigt alle Abonnenten. */
export function setLang(lang: Lang): void {
  if (lang === current) return;
  current = lang;
  if (typeof document !== 'undefined') document.documentElement.lang = lang;
  for (const listener of [...listeners]) listener();
}

export function subscribeLang(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function lookup(lang: Lang, key: string): string | undefined {
  const dot = key.indexOf('.');
  if (dot < 1) return undefined;
  return LOCALES[lang][key.slice(0, dot)]?.[key.slice(dot + 1)];
}

/** Gibt es den Schluessel in der (aktuellen) Sprache? Fuer Tabellen nach Code. */
export function hasKey(key: string, lang: Lang = current): boolean {
  return lookup(lang, key) !== undefined;
}

/**
 * Text zum Schluessel in der aktuellen Sprache. Ein unbekannter Schluessel
 * kommt unveraendert zurueck: das faellt auf dem Bildschirm auf und wird vom
 * Woerterbuchtest gefunden.
 */
export function t(key: string, vars?: Vars): string {
  let text: string | undefined;
  const count = vars?.count;
  if (typeof count === 'number') text = lookup(current, `${key}_${count === 1 ? 'one' : 'other'}`);
  text ??= lookup(current, key);
  if (text === undefined) return key;
  if (!vars) return text;
  return text.replace(/\{(\w+)\}/g, (match, name: string) => (name in vars ? String(vars[name]) : match));
}

/** BCP-47-Kennung fuer Zahlen und Datumsangaben. */
export function locale(): string {
  return current === 'de' ? 'de-DE' : 'en-US';
}
