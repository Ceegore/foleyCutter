import { useEffect, useState } from 'react';
import type { Candidate, PeaksResult, Studio } from './studio-api';
import { parseRecipe } from './recipes';
import { detailRange, quietEdges, renderedFrameGuesses, type FrameRange } from './timing';

const MAX_CACHE = 400;
const cache = new Map<string, Promise<PeaksResult>>();

/** Peaks eines Bereichs; gleiche Anfragen teilen sich Antwort und Cache. */
export function loadPeaks(
  studio: Studio,
  artifactId: string,
  start: number,
  end: number,
  bins: number,
): Promise<PeaksResult> {
  const key = `${artifactId}:${start}:${end}:${bins}`;
  const hit = cache.get(key);
  if (hit) {
    cache.delete(key);
    cache.set(key, hit);
    return hit;
  }
  const request = studio.call('media.peaks', {
    artifact_id: artifactId,
    start_frame: start,
    end_frame_exclusive: end,
    bins,
  }) as Promise<PeaksResult>;
  cache.set(key, request);
  // Fehler nicht merken, sonst bliebe ein kurzer Ausfall dauerhaft sichtbar.
  request.catch(() => {
    if (cache.get(key) === request) cache.delete(key);
  });
  for (const old of cache.keys()) {
    if (cache.size <= MAX_CACHE) break;
    cache.delete(old);
  }
  return request;
}

/**
 * Feine Peaks für das sichtbare Fenster. Entprellt; eine Antwort zählt nur,
 * solange Quelle und Bereich noch angefragt sind.
 */
export function useDetailPeaks(
  studio: Studio | undefined,
  artifactId: string | null,
  view: FrameRange | null,
  total: number,
  overviewBins: number,
): PeaksResult | null {
  const range = view ? detailRange(view, total, overviewBins) : null;
  const start = range?.start ?? -1;
  const end = range?.end ?? -1;
  const [detail, setDetail] = useState<{ artifactId: string; peaks: PeaksResult } | null>(null);

  useEffect(() => {
    if (!studio || !artifactId || start < 0) return undefined;
    let live = true;
    const timer = window.setTimeout(() => {
      loadPeaks(studio, artifactId, start, end, Math.min(4096, end - start)).then(
        (peaks) => {
          if (live) setDetail({ artifactId, peaks });
        },
        () => {
          /* Die Übersicht bleibt stehen; deren Ladefehler wird angezeigt. */
        },
      );
    }, 120);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [studio, artifactId, start, end]);

  return detail && detail.artifactId === artifactId ? detail.peaks : null;
}

const THUMB_BINS = 60;
let thumbChain: Promise<unknown> = Promise.resolve();

/**
 * Vorschau einer Variante aus ihrer eigenen kleinen Datei. Die Quelle dient
 * nur als Ersatz (FLAC, Loop), weil die Engine je Anfrage die ganze Datei
 * prüft. Nacheinander, damit Vorschauen andere Anfragen nicht aufhalten.
 */
export function loadThumb(
  studio: Studio,
  c: Candidate,
  sourceArtifactId: string | null,
  wanted: () => boolean,
): Promise<PeaksResult | null> {
  const run = thumbChain.then(async () => {
    if (!wanted()) return null;
    const length = c.end_frame_exclusive - c.start_frame;
    const known = parseRecipe(c.recipe);
    const guesses = known
      ? [known.rate === 'native' ? length : Math.ceil((length * 48000) / c.rate)]
      : renderedFrameGuesses(length, c.rate);
    if (c.artifact_id && !c.name.toLowerCase().endsWith('.flac')) {
      for (const frames of guesses) {
        try {
          return await loadPeaks(studio, c.artifact_id, 0, frames, Math.min(THUMB_BINS, frames));
        } catch {
          /* nächste Länge versuchen */
        }
      }
    }
    if (!sourceArtifactId) return null;
    try {
      return await loadPeaks(
        studio, sourceArtifactId, c.start_frame, c.end_frame_exclusive, Math.min(THUMB_BINS, length),
      );
    } catch {
      return null;
    }
  });
  thumbChain = run.catch(() => undefined);
  return run;
}

/** Leise Ränder eines Schnitts; ohne Messung gilt nichts als leise. */
export async function measureQuiet(
  studio: Studio,
  sourceArtifactId: string,
  start: number,
  end: number,
): Promise<{ pre: number; tail: number }> {
  try {
    const peaks = await loadPeaks(studio, sourceArtifactId, start, end, Math.min(4096, end - start));
    return quietEdges(peaks, end - start);
  } catch {
    return { pre: 0, tail: 0 };
  }
}
