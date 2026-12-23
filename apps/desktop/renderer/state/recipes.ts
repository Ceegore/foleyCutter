// Render-Rezepte: Umrechnung zwischen Bedienfeld (Millisekunden) und Engine
// (Frames der Ausgaberate). Keine Laufzeit-Importe (node --test).

export interface FormatChoice {
  container: 'wav' | 'flac';
  bits: 16 | 24;
  rate: 'native' | '48000';
  channels: 'native' | 'mono';
  dc_remove: boolean;
  fade_in_ms: number;
  fade_out_ms: number;
  peak_target_mdb: number | null;
  mode: 'one_shot' | 'loop';
  crossfade: number;
}

export interface Recipe {
  container: 'wav' | 'flac';
  bits: 16 | 24;
  rate: 'native' | '48000';
  channels: 'native' | 'mono';
  dc_remove: boolean;
  fade_in: number;
  fade_out: number;
  safe_pre: number;
  safe_tail: number;
  peak_target_mdb: number | null;
  mode: 'one_shot' | 'loop';
  crossfade: number;
}

export const initialFormat: FormatChoice = {
  container: 'wav',
  bits: 24,
  rate: '48000',
  channels: 'native',
  dc_remove: false,
  fade_in_ms: 2,
  fade_out_ms: 10,
  peak_target_mdb: null,
  mode: 'one_shot',
  crossfade: 0,
};

export const MAX_RECIPE_FRAMES = 2880000;

export function outputRate(rate: 'native' | '48000', sourceRate: number): number {
  return rate === 'native' ? sourceRate : 48000;
}

export function toRecipe(
  format: FormatChoice,
  sourceRate: number,
  quiet: { pre: number; tail: number } = { pre: 0, tail: 0 },
): Recipe {
  const out = outputRate(format.rate, sourceRate);
  const loop = format.mode === 'loop';
  const fade = (ms: number) =>
    loop ? 0 : Math.min(MAX_RECIPE_FRAMES, Math.max(0, Math.round((ms * out) / 1000)));
  const safe = (frames: number) =>
    loop || !(sourceRate > 0)
      ? 0
      : Math.min(MAX_RECIPE_FRAMES, Math.max(0, Math.floor((frames * out) / sourceRate)));
  return {
    container: format.container,
    bits: format.bits,
    rate: format.rate,
    channels: format.channels,
    dc_remove: format.dc_remove,
    fade_in: fade(format.fade_in_ms),
    fade_out: fade(format.fade_out_ms),
    safe_pre: safe(quiet.pre),
    safe_tail: safe(quiet.tail),
    peak_target_mdb: format.peak_target_mdb,
    mode: format.mode,
    crossfade: loop ? format.crossfade : 0,
  };
}

export function fromRecipe(recipe: Recipe, sourceRate: number): FormatChoice {
  const out = outputRate(recipe.rate, sourceRate);
  return {
    container: recipe.container,
    bits: recipe.bits,
    rate: recipe.rate,
    channels: recipe.channels,
    dc_remove: recipe.dc_remove,
    fade_in_ms: (recipe.fade_in * 1000) / out,
    fade_out_ms: (recipe.fade_out * 1000) / out,
    peak_target_mdb: recipe.peak_target_mdb,
    mode: recipe.mode,
    crossfade: recipe.crossfade,
  };
}

/** Prüft ein fremdes Objekt (Engine-Antwort, localStorage). */
export function parseRecipe(raw: unknown): Recipe | null {
  if (typeof raw !== 'object' || raw === null || Array.isArray(raw)) return null;
  const r = raw as Record<string, unknown>;
  const count = (v: unknown): number | null => {
    if (v === undefined) return 0;
    return typeof v === 'number' && Number.isInteger(v) && v >= 0 && v <= MAX_RECIPE_FRAMES ? v : null;
  };
  const frames = [r['fade_in'], r['fade_out'], r['safe_pre'], r['safe_tail'], r['crossfade']].map(count);
  if (frames.some((v) => v === null)) return null;
  const [fadeIn, fadeOut, safePre, safeTail, crossfade] = frames as [number, number, number, number, number];
  const peak = r['peak_target_mdb'] ?? null;
  if (peak !== null && !(typeof peak === 'number' && Number.isInteger(peak) && peak >= -60000 && peak <= -3000)) {
    return null;
  }
  const pick = <T,>(value: unknown, allowed: readonly T[], fallback: T): T | null =>
    value === undefined ? fallback : allowed.includes(value as T) ? (value as T) : null;
  const container = pick(r['container'], ['wav', 'flac'] as const, 'wav');
  const bits = pick(r['bits'], [16, 24] as const, 24);
  const rate = pick(r['rate'], ['native', '48000'] as const, '48000');
  const channels = pick(r['channels'], ['native', 'mono'] as const, 'native');
  const mode = pick(r['mode'], ['one_shot', 'loop'] as const, 'one_shot');
  const dc = pick(r['dc_remove'], [true, false] as const, false);
  if (container === null || bits === null || rate === null || channels === null || mode === null || dc === null) {
    return null;
  }
  return {
    container,
    bits,
    rate,
    channels,
    dc_remove: dc,
    fade_in: fadeIn,
    fade_out: fadeOut,
    safe_pre: safePre,
    safe_tail: safeTail,
    peak_target_mdb: peak as number | null,
    mode,
    crossfade,
  };
}

export function sameFormat(a: FormatChoice, b: FormatChoice): boolean {
  return (Object.keys(initialFormat) as Array<keyof FormatChoice>).every((key) => {
    const x = a[key];
    const y = b[key];
    return typeof x === 'number' && typeof y === 'number' ? Math.abs(x - y) < 1e-6 : x === y;
  });
}

const DEFAULT_KEY = 'foley.format';

function readJson(key: string): unknown {
  try {
    return JSON.parse(localStorage.getItem(key) ?? 'null') as unknown;
  } catch {
    return null;
  }
}

function writeJson(key: string, value: unknown): void {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* Merkhilfe; ohne Speicher gelten die Standardwerte */
  }
}

export function loadDefaultFormat(): FormatChoice {
  const raw = readJson(DEFAULT_KEY);
  // Als Rezept bei 48 kHz abgelegt, damit eine Prüfung für beides reicht.
  const recipe = parseRecipe(raw);
  if (!recipe) return { ...initialFormat };
  return { ...fromRecipe({ ...recipe, rate: '48000' }, 48000), rate: recipe.rate, mode: 'one_shot', crossfade: 0 };
}

export function saveDefaultFormat(format: FormatChoice): void {
  const plain: FormatChoice = { ...format, mode: 'one_shot', crossfade: 0 };
  writeJson(DEFAULT_KEY, { ...toRecipe({ ...plain, rate: '48000' }, 48000), rate: format.rate });
}
