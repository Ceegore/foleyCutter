import { useCallback, useEffect, useMemo, useRef } from 'react';
import { useStudio } from '../state/StudioProvider';

export type PlayerMode = 'single' | 'sequence' | 'loop';

export interface PlayRange {
  start: number;
  end: number;
  frames: number;
}

export interface PlayerHandle {
  playOne(artifact_id: string, range?: PlayRange): Promise<void>;
  playList(
    ids: string[],
    mode: PlayerMode,
    range?: PlayRange,
    nextRound?: () => Promise<string[]>,
  ): Promise<void>;
  pause(): void;
  resume(): Promise<void>;
  stop(): void;
  isActive(): boolean;
}

interface UsePlayerOptions {
  onState?: (state: { status: string; id?: string }) => void;
  onError?: (message: string) => void;
  onProgress?: (current: number, duration: number) => void;
}

export function useSharedMediaPlayer(opts: UsePlayerOptions): PlayerHandle {
  const { studio } = useStudio();
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const generationRef = useRef(0);
  const currentUrlRef = useRef<string | null>(null);
  const optsRef = useRef(opts);
  useEffect(() => {
    optsRef.current = opts;
  }, [opts]);

  const emit = useCallback((state: { status: string; id?: string }) => {
    optsRef.current.onState?.(state);
  }, []);

  const ensureAudio = useCallback((): HTMLAudioElement => {
    if (!audioRef.current) {
      const el = new Audio();
      el.preload = 'none';
      el.addEventListener('timeupdate', () => {
        optsRef.current.onProgress?.(el.currentTime, el.duration || 0);
      });
      audioRef.current = el;
    }
    return audioRef.current;
  }, []);

  const releaseCurrent = useCallback(() => {
    const el = audioRef.current;
    if (!el) return;
    try {
      el.pause();
    } catch {
      /* ignore */
    }
    el.removeAttribute('src');
    el.load();
    currentUrlRef.current = null;
  }, []);

  const invalidate = useCallback(() => {
    generationRef.current += 1;
    abortRef.current?.abort();
    abortRef.current = null;
    releaseCurrent();
  }, [releaseCurrent]);

  const playOneInternal = useCallback(
    async (artifact_id: string, signal: AbortSignal, range?: PlayRange): Promise<void> => {
      if (!studio) throw new Error('Controller fehlt');
      const el = ensureAudio();
      const url = await studio.media(artifact_id);
      if (signal.aborted) return;
      const fresh = new URL(url);
      currentUrlRef.current = fresh.toString();
      el.src = fresh.toString();
      await new Promise<void>((resolve, reject) => {
        let settled = false;
        const cleanup = () => {
          el.removeEventListener('ended', onEnd);
          el.removeEventListener('error', onErr);
          el.removeEventListener('abort', onAbort);
        };
        const finish = (fn: () => void) => {
          if (settled) return;
          settled = true;
          cleanup();
          fn();
        };
        const onEnd = () => finish(resolve);
        const onErr = () => {
          finish(() => {
            if (signal.aborted) resolve();
            else reject(new Error('PLAYBACK_FAILED'));
          });
        };
        const onAbort = () => finish(resolve);
        const clampStart = (): number | null => {
          if (!range) return null;
          const dur = el.duration;
          if (!Number.isFinite(dur) || dur <= 0 || !Number.isFinite(range.frames) || range.frames <= 0) return null;
          return Math.max(0, Math.min(dur, (range.start / range.frames) * dur));
        };
        const clampEnd = (): number | null => {
          if (!range) return null;
          const dur = el.duration;
          if (!Number.isFinite(dur) || dur <= 0 || !Number.isFinite(range.frames) || range.frames <= 0) return null;
          return Math.max(0, Math.min(dur, (range.end / range.frames) * dur));
        };
        const onMetadata = () => {
          const start = clampStart();
          if (start != null) {
            try {
              el.currentTime = start;
            } catch {
              /* ignore */
            }
          }
        };
        const onTimeUpdate = () => {
          const end = clampEnd();
          if (end != null && el.currentTime >= end) {
            try {
              el.pause();
            } catch {
              /* ignore */
            }
            finish(resolve);
          }
        };
        el.addEventListener('loadedmetadata', onMetadata);
        el.addEventListener('timeupdate', onTimeUpdate);
        el.addEventListener('ended', onEnd);
        el.addEventListener('error', onErr);
        el.addEventListener('abort', onAbort);
        const cleanupRange = () => {
          el.removeEventListener('loadedmetadata', onMetadata);
          el.removeEventListener('timeupdate', onTimeUpdate);
        };
        if (signal.aborted) {
          finish(resolve);
          return;
        }
        el.play().catch((err: unknown) => {
          finish(() => reject(err instanceof Error ? err : new Error('PLAYBACK_FAILED')));
        });
        signal.addEventListener(
          'abort',
          () => {
            cleanupRange();
            finish(resolve);
          },
          { once: true },
        );
      });
    },
    [studio, ensureAudio],
  );

  const playList = useCallback(
    async (
      ids: string[],
      mode: PlayerMode,
      range?: PlayRange,
      nextRound?: () => Promise<string[]>,
    ) => {
      if (!Array.isArray(ids) || !ids.length) throw new Error('Leere Wiedergabeliste');
      if (!['single', 'sequence', 'loop'].includes(mode)) throw new Error('Unbekannter Modus');
      invalidate();
      const generation = generationRef.current;
      const ctrl = new AbortController();
      abortRef.current = ctrl;
      let queue = mode === 'single' ? ids.slice(0, 1) : ids.slice();
      const current = () => generation === generationRef.current && !ctrl.signal.aborted;
      while (current()) {
        let successes = 0;
        for (const id of queue) {
          if (!current()) return;
          emit({ status: 'playing', id });
          try {
            await playOneInternal(id, ctrl.signal, range);
            if (!current()) return;
            successes += 1;
          } catch (err) {
            if (!current()) return;
            const msg = err instanceof Error ? err.message : 'Wiedergabefehler';
            emit({ status: 'clip_error', id });
            optsRef.current.onError?.(msg);
          }
        }
        if (!current()) return;
        if (!successes) {
          emit({ status: 'all_failed' });
          return;
        }
        if (mode !== 'loop') {
          emit({ status: 'ended' });
          return;
        }
        await new Promise<void>((resolve) => setTimeout(resolve, 0));
        if (!current()) return;
        if (nextRound) {
          let fresh: string[];
          try {
            fresh = await nextRound();
          } catch (err) {
            if (!current()) return;
            const msg = err instanceof Error ? err.message : 'Wiedergabeliste nicht aktualisierbar';
            optsRef.current.onError?.(msg);
            emit({ status: 'all_failed' });
            return;
          }
          if (!current()) return;
          if (!Array.isArray(fresh) || fresh.length === 0) {
            emit({ status: 'ended' });
            return;
          }
          // Neue Runde: aktuelle Liste als Snapshot verwenden; entfernte oder
          // abgelehnte Varianten sind im frischen Snapshot nicht mehr enthalten.
          queue = fresh.slice();
        }
      }
    },
    [invalidate, emit, playOneInternal],
  );

  const playOne = useCallback(
    async (artifact_id: string, range?: PlayRange) => {
      await playList([artifact_id], 'single', range);
    },
    [playList],
  );

  const pause = useCallback(() => {
    audioRef.current?.pause();
    emit({ status: 'paused' });
  }, [emit]);

  const resume = useCallback(async () => {
    const el = audioRef.current;
    if (!el || !currentUrlRef.current || el.ended) return;
    try {
      await el.play();
      emit({ status: 'playing' });
    } catch (err) {
      optsRef.current.onError?.(err instanceof Error ? err.message : 'Resume fehlgeschlagen');
    }
  }, [emit]);

  const stop = useCallback(() => {
    invalidate();
    emit({ status: 'stopped' });
  }, [invalidate, emit]);

  const isActive = useCallback(() => {
    const el = audioRef.current;
    return !!el && !el.paused && !!currentUrlRef.current;
  }, []);

  useEffect(() => {
    return () => {
      invalidate();
      audioRef.current = null;
    };
  }, [invalidate]);

  // Stable handle: callers may keep it in effect dependency lists without
  // triggering cleanup on every render.
  return useMemo(
    () => ({ playOne, playList, pause, resume, stop, isActive }),
    [playOne, playList, pause, resume, stop, isActive],
  );
}
