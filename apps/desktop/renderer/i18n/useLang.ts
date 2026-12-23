import { useSyncExternalStore } from 'react';
import { getLang, subscribeLang, type Lang } from './index.ts';

/** Aktuelle Sprache; die Komponente rendert bei einem Wechsel neu. */
export function useLang(): Lang {
  return useSyncExternalStore(subscribeLang, getLang, getLang);
}
