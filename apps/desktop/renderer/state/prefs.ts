import { DEFAULT_LANG, isLang, type Lang } from '../i18n/index.ts';

export interface ReviewPrefs {
  autoPlay: boolean;
  advance: boolean;
}

const KEY = 'foley.review';
const LANG_KEY = 'foley.lang';

export function loadPrefs(): ReviewPrefs {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) ?? '{}') as Partial<ReviewPrefs> | null;
    return { autoPlay: raw?.autoPlay !== false, advance: raw?.advance !== false };
  } catch {
    return { autoPlay: true, advance: true };
  }
}

export function savePrefs(prefs: ReviewPrefs): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(prefs));
  } catch {
    /* ohne Speicher gelten beim nächsten Start die Standardwerte */
  }
}

/**
 * Sprache für das erste Bild. Main legt sie beim Öffnen des Fensters fest; nach
 * einem Neuladen des Fensters gilt die in dieser Sitzung gewählte.
 */
export function startLang(fromMain: unknown): Lang {
  try {
    const chosen = sessionStorage.getItem(LANG_KEY);
    if (isLang(chosen)) return chosen;
  } catch {
    /* ohne Speicher gilt die Vorgabe von Main */
  }
  return isLang(fromMain) ? fromMain : DEFAULT_LANG;
}

/** Nur für diese Sitzung; dauerhaft merkt sich Main die Wahl. */
export function rememberLang(lang: Lang): void {
  try {
    sessionStorage.setItem(LANG_KEY, lang);
  } catch {
    /* gilt dann nur bis zum Neuladen */
  }
}
