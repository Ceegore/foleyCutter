// Reine Zeit-, Frame- und Auswahlrechnung des Editors. Einziger Laufzeit-Import
// sind die Texte, damit `node --test` die Datei direkt laden kann.
import { locale, t } from '../i18n/index.ts';

export interface FrameRange {
  start: number;
  end: number;
}

export const ROLL_SECONDS = 0.5;

/** `12.345 s`; ab einer Minute `2:03.456`. */
export function formatTime(frame: number | null | undefined, rate: number | null | undefined): string {
  if (frame == null || !Number.isFinite(frame) || !rate || rate <= 0) return '—';
  const totalMs = Math.round((frame / rate) * 1000);
  if (totalMs < 60000) return `${(totalMs / 1000).toFixed(3)} s`;
  const minutes = Math.floor(totalMs / 60000);
  const rest = (totalMs % 60000) / 1000;
  return `${minutes}:${rest.toFixed(3).padStart(6, '0')}`;
}

export function frameTitle(frame: number | null | undefined): string {
  if (frame == null) return '';
  const count = Math.round(frame);
  return t('editor.frames', { count, n: count.toLocaleString(locale()) });
}

/**
 * Liest `1.5`, `1,5 s`, `250 ms`, `2 min`, `1:02.5` oder `48000 f` und liefert Frames.
 * Unlesbare oder negative Eingaben ergeben null.
 */
export function parseTime(raw: string, rate: number): number | null {
  if (!(rate > 0)) return null;
  const text = raw.trim().toLowerCase().replace(',', '.');
  const frames = /^(\d+)\s*f(?:rames)?$/.exec(text);
  if (frames) return Number(frames[1]);
  const ms = /^(\d+(?:\.\d+)?)\s*ms$/.exec(text);
  if (ms) return Math.round((Number(ms[1]) * rate) / 1000);
  const minutes = /^(\d+(?:\.\d+)?)\s*min$/.exec(text);
  if (minutes) return Math.round(Number(minutes[1]) * 60 * rate);
  const clock = /^(?:(\d+):)?(\d+(?:\.\d*)?|\.\d+)\s*(?:s|(?<=:.*)min)?$/.exec(text);
  if (!clock) return null;
  const seconds = Number(clock[2]);
  if (clock[1] !== undefined && seconds >= 60) return null;
  return Math.round((Number(clock[1] ?? 0) * 60 + seconds) * rate);
}

export function msToFrames(ms: number, rate: number): number {
  return Math.max(0, Math.round((ms * rate) / 1000));
}

export function framesToMs(frames: number, rate: number): number {
  return rate > 0 ? (frames * 1000) / rate : 0;
}

/** Gültige Auswahl 0 <= start < end <= total. */
export function clampSelection(start: number, end: number, total: number): FrameRange {
  const max = total > 0 ? Math.floor(total) : Number.MAX_SAFE_INTEGER;
  const s = Math.min(Math.max(0, Math.floor(start)), max - 1);
  const e = Math.min(Math.max(s + 1, Math.ceil(end)), max);
  return { start: s, end: e };
}

/**
 * Neuer Start aus dem Eingabefeld. Liegt er hinter dem Ende, wandert der
 * Bereich mit gleicher Länge mit; sonst bleibt das Ende stehen.
 */
export function commitStart(sel: FrameRange | null, start: number, total: number): FrameRange | string {
  if (total > 0 && start >= total) return t('editor.startAfterSource');
  if (!sel) return clampSelection(start, total > 0 ? total : start + 1, total);
  if (start < sel.end) return clampSelection(start, sel.end, total);
  return clampSelection(start, start + (sel.end - sel.start), total);
}

export function commitEnd(sel: FrameRange | null, end: number, total: number): FrameRange | string {
  const start = sel?.start ?? 0;
  if (end <= start) return t('editor.endBeforeStart');
  if (total > 0 && end > total) return t('editor.endAfterSource');
  return clampSelection(start, end, total);
}

/** Verschiebt genau eine Kante um `ms` Millisekunden. */
export function nudgeEdge(
  sel: FrameRange,
  edge: 'start' | 'end',
  ms: number,
  rate: number,
  total: number,
): FrameRange {
  const step = Math.sign(ms) * Math.max(1, msToFrames(Math.abs(ms), rate));
  if (edge === 'start') {
    return { start: Math.max(0, Math.min(sel.end - 1, sel.start + step)), end: sel.end };
  }
  const max = total > 0 ? total : Number.MAX_SAFE_INTEGER;
  return { start: sel.start, end: Math.min(max, Math.max(sel.start + 1, sel.end + step)) };
}

export function isFullSelection(sel: FrameRange | null, total: number): boolean {
  return !!sel && sel.start <= 0 && sel.end >= total;
}

/** Sichtfenster um einen Schnitt mit etwas Umfeld auf beiden Seiten. */
export function contextView(sel: FrameRange, rate: number, total: number): FrameRange {
  const pad = Math.max(rate * 0.15, (sel.end - sel.start) * 0.4);
  return {
    start: Math.max(0, Math.floor(sel.start - pad)),
    end: Math.min(total, Math.ceil(sel.end + pad)),
  };
}

/** Der Schnitt ist bereits gut sichtbar; das Fenster muss nicht springen. */
export function viewShows(view: FrameRange, sel: FrameRange): boolean {
  return (
    sel.start >= view.start &&
    sel.end <= view.end &&
    (sel.end - sel.start) / Math.max(1, view.end - view.start) >= 0.2
  );
}

export type DragKind = 'create' | 'start' | 'end' | 'move';

/**
 * Entscheidet, was ein Griff an Position `px` bedeutet. Außerhalb einer Kante
 * gelten 10 px Fangbereich, innen 8 px. Schmale Auswahlen (< 24 px) haben innen
 * nur Kanten, sonst wäre eine der beiden nicht erreichbar.
 */
export function dragKindAt(
  px: number,
  sel: FrameRange | null,
  view: FrameRange,
  width: number,
  total: number,
  forceCreate = false,
): DragKind {
  if (forceCreate || !sel || isFullSelection(sel, total)) return 'create';
  const span = Math.max(1, view.end - view.start);
  const a = ((sel.start - view.start) / span) * width;
  const b = ((sel.end - view.start) / span) * width;
  if (px < a) return a - px <= 10 ? 'start' : 'create';
  if (px > b) return px - b <= 10 ? 'end' : 'create';
  if (b - a < 24) return px - a <= b - px ? 'start' : 'end';
  if (px - a <= 8) return 'start';
  if (b - px <= 8) return 'end';
  return 'move';
}

/**
 * Quellframe zur Abspielposition. Sekunden bleiben beim Resampling gleich,
 * deshalb zählt immer die Rate der Quelle, nie die der gerenderten Datei.
 */
export function playheadFrame(originFrame: number, seconds: number, sourceRate: number): number {
  return Math.round(originFrame + Math.max(0, seconds) * sourceRate);
}

export function withRoll(sel: FrameRange, rate: number, total: number, seconds = ROLL_SECONDS): FrameRange {
  const pad = Math.round(seconds * rate);
  return { start: Math.max(0, sel.start - pad), end: Math.min(total, sel.end + pad) };
}

/**
 * Bereich für feinere Peaks. null, solange die Übersicht das Fenster schon
 * ausreichend auflöst. Am Raster ausgerichtet, damit kleines Verschieben den
 * Cache trifft.
 */
export function detailRange(view: FrameRange, total: number, overviewBins: number): FrameRange | null {
  const span = view.end - view.start;
  if (total <= 0 || span <= 0 || total <= overviewBins) return null;
  if ((span / total) * overviewBins >= 1600) return null;
  const grid = Math.max(1, 2 ** Math.ceil(Math.log2(span / 4)));
  return {
    start: Math.max(0, Math.floor((view.start - span / 2) / grid) * grid),
    end: Math.min(total, Math.ceil((view.end + span / 2) / grid) * grid),
  };
}

/**
 * Mögliche Längen der gerenderten Datei. Das DTO nennt sie nicht; die größere
 * zuerst, weil eine zu große Länge abgelehnt wird und eine zu kleine still nur
 * einen Teil zeigen würde.
 */
export function renderedFrameGuesses(frames: number, rate: number): number[] {
  const at48k = Math.ceil((frames * 48000) / rate);
  return Array.from(new Set([Math.max(frames, at48k), Math.min(frames, at48k)]));
}

export interface RangePeaks {
  min: number[];
  max: number[];
}

/**
 * Leise Frames an beiden Enden eines Schnitts (Quellrate). Als leise gilt ein
 * Abschnitt mindestens 40 dB unter der Spitze des Schnitts. Angebrochene
 * Abschnitte zählen nicht mit.
 */
export function quietEdges(peaks: RangePeaks, frames: number): { pre: number; tail: number } {
  const bins = Math.min(peaks.min.length, peaks.max.length);
  if (!bins) return { pre: 0, tail: 0 };
  const level = (i: number) => Math.max(Math.abs(peaks.min[i] ?? 0), Math.abs(peaks.max[i] ?? 0));
  let top = 0;
  for (let i = 0; i < bins; i += 1) top = Math.max(top, level(i));
  if (top <= 0) return { pre: 0, tail: 0 };
  const limit = top * 0.01;
  let head = 0;
  while (head < bins && level(head) <= limit) head += 1;
  let tail = 0;
  while (tail < bins - head && level(bins - 1 - tail) <= limit) tail += 1;
  return {
    pre: Math.floor((head * frames) / bins),
    tail: Math.floor((tail * frames) / bins),
  };
}
