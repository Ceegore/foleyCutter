// Reine Tastaturregeln des Editors (node --test; einziger Laufzeit-Import sind die Texte).
import { t } from '../i18n/index.ts';

const NON_TEXT_INPUTS = new Set([
  'checkbox', 'radio', 'button', 'submit', 'reset', 'range', 'color', 'file', 'image',
]);

interface ElementLike {
  tagName?: string;
  type?: string;
  isContentEditable?: boolean;
}

/** Nur echte Texteingaben sperren Kürzel; Kästchen und Schaltflächen nicht. */
export function isTextEntry(el: ElementLike | null | undefined): boolean {
  if (!el) return false;
  if (el.isContentEditable) return true;
  const tag = el.tagName?.toUpperCase();
  if (tag === 'TEXTAREA' || tag === 'SELECT') return true;
  return tag === 'INPUT' && !NON_TEXT_INPUTS.has((el.type ?? 'text').toLowerCase());
}

const NUDGE: Record<string, { edge: 'start' | 'end'; sign: -1 | 1 }> = {
  KeyQ: { edge: 'start', sign: -1 },
  KeyW: { edge: 'start', sign: 1 },
  KeyE: { edge: 'end', sign: -1 },
  KeyR: { edge: 'end', sign: 1 },
};

/** Q/W = Start früher/später, E/R = Ende früher/später; mit Umschalt 10 ms. */
export function nudgeFor(code: string, shift: boolean): { edge: 'start' | 'end'; ms: number } | null {
  const hit = NUDGE[code];
  return hit ? { edge: hit.edge, ms: hit.sign * (shift ? 10 : 1) } : null;
}

/** Tastenlegende in der aktuellen Sprache: Tasten und ihre Wirkung. */
export function keyLegend(): Array<readonly [string, string]> {
  return [
    [t('review.key.space'), t('review.legend.play')],
    ['↑ ↓', t('review.legend.switch')],
    ['A D S', t('review.legend.decide')],
    ['Q W', t('review.legend.nudgeStart')],
    ['E R', t('review.legend.nudgeEnd')],
    [t('review.key.shift'), t('review.legend.nudgeCoarse')],
    ['U', t('review.legend.update')],
    ['V', t('review.legend.context')],
    ['L', t('review.legend.repeat')],
    ['B', t('review.legend.ack')],
    [t('review.key.undo'), t('review.legend.undo')],
  ];
}
