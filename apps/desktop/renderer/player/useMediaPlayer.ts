import { useCallback, useEffect, useMemo, useRef } from 'react';
import { useStudio } from '../state/StudioProvider';
import type { Candidate, Studio } from '../state/studio-api';

export type PlayerMode = 'single' | 'sequence' | 'loop';

export interface PlayItem {
  /** Artefakt-ID der abzuspielenden Datei. */
  id: string;
  /** Quellframe, an dem Sekunde 0 der Datei liegt. */
  originFrame: number;
  /** Rate der Quelle, auf die sich `originFrame` bezieht. */
  sourceRate: number;
  candidate?: Candidate;
  /** Teil einer Liste: die Auswahl folgt der Wiedergabe. */
  follow?: boolean;
  /** Ausschnitt innerhalb der Datei in Sekunden. */
  range?: { start: number; end: number };
}

export interface Playing {
  item: PlayItem;
  mode: PlayerMode;
}

export interface PlayerHandle {
  playList(items: PlayItem[], mode: PlayerMode, nextRound?: () => Promise<PlayItem[]>): Promise<void>;
  pause(): void;
  resume(): Promise<void>;
  stop(): void;
  /** Es läuft etwas und ist nicht pausiert. */
  isActive(): boolean;
  isPaused(): boolean;
}

interface UsePlayerOptions {
  onPlaying?: (playing: Playing | null) => void;
  onError?: (message: string) => void;
  onProgress?: (item: PlayItem, seconds: number) => void;
}

interface Voice {
  pause(): void;
  resume(): Promise<void>;
}

// Main erlaubt genau eine Medienanfrage zur Zeit (MEDIA_BUSY). Anfragen laufen
// deshalb nacheinander; überholte werden übersprungen, die letzte gewinnt.
let mediaChain: Promise<unknown> = Promise.resolve();
// Nur die zuletzt ausgegebene URL ist gültig, höchstens fünf Minuten lang.
let lastUrl: { id: string; url: string; at: number } | null = null;
const URL_REUSE_MS = 240000;

function acquireUrl(studio: Studio, id: string, signal: AbortSignal, fresh = false): Promise<string | null> {
  const run = mediaChain.then(async () => {
    if (signal.aborted) return null;
    if (!fresh && lastUrl?.id === id && Date.now() - lastUrl.at < URL_REUSE_MS) return lastUrl.url;
    const url = await studio.media(id);
    lastUrl = { id, url, at: Date.now() };
    return url;
  });
  mediaChain = run.catch(() => undefined);
  return run;
}

/**
 * Nahtloses Schleifen braucht die Bytes der Datei. Das geht erst, wenn die CSP
 * `connect-src foley:` erlaubt; sonst schleift das Audioelement selbst.
 */
function canFetchMedia(): boolean {
  const meta = document.querySelector('meta[http-equiv="Content-Security-Policy"]');
  return /connect-src[^;]*\bfoley:/.test(meta?.getAttribute('content') ?? '');
}
let bufferLoopFailed = false;

/**
 * Ein ausgeschaltetes Funkgerät bleibt für Windows vorhanden, nimmt aber keine
 * Daten ab: die Wiedergabe „läuft“, ohne voranzukommen. Meldet das einmal.
 */
const STALL_MS = 4000;
function watchClock(running: () => boolean, clock: () => number, onStall: () => void): () => void {
  let last = clock();
  let moved = performance.now();
  const timer = window.setInterval(() => {
    const now = clock();
    if (!running() || now !== last) {
      last = now;
      moved = performance.now();
    } else if (performance.now() - moved >= STALL_MS) {
      window.clearInterval(timer);
      onStall();
    }
  }, 500);
  return () => window.clearInterval(timer);
}

export function useSharedMediaPlayer(opts: UsePlayerOptions): PlayerHandle {
  const { studio } = useStudio();
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const generationRef = useRef(0);
  const voiceRef = useRef<Voice | null>(null);
  const runningRef = useRef(false);
  const pausedRef = useRef(false);
  const optsRef = useRef(opts);
  optsRef.current = opts;

  const fail = useCallback((err: unknown) => {
    optsRef.current.onError?.(err instanceof Error ? err.message : 'PLAYBACK_FAILED');
  }, []);

  const releaseCurrent = useCallback(() => {
    voiceRef.current = null;
    const el = audioRef.current;
    if (!el) return;
    try {
      el.pause();
    } catch {
      /* ignore */
    }
    el.loop = false;
    el.removeAttribute('src');
    el.load();
  }, []);

  const invalidate = useCallback(() => {
    generationRef.current += 1;
    abortRef.current?.abort();
    abortRef.current = null;
    runningRef.current = false;
    pausedRef.current = false;
    releaseCurrent();
  }, [releaseCurrent]);

  /** Spielt ein Element bis zum Ende, Bereichsende oder Abbruch. */
  const playElement = useCallback(
    async (item: PlayItem, signal: AbortSignal, loop: boolean): Promise<void> => {
      if (!studio) throw new Error('CONTROLLER_UNAVAILABLE');
      const url = await acquireUrl(studio, item.id, signal);
      if (signal.aborted || url === null) return;
      const el = (audioRef.current ??= new Audio());
      el.preload = 'auto';
      const { range } = item;
      await new Promise<void>((resolve, reject) => {
        let settled = false;
        let ready = false;
        let retried = false;
        let raf = 0;
        let endTimer = 0;
        // Nur mit geladenen Daten; eine langsame Platte ist kein Gerätefehler.
        const unwatch = watchClock(
          () => ready && !el.paused && !el.ended && el.readyState >= HTMLMediaElement.HAVE_FUTURE_DATA,
          () => el.currentTime,
          () => finish(new Error('AUDIO_DEVICE_STALLED')),
        );
        const finish = (err?: Error) => {
          if (settled) return;
          settled = true;
          unwatch();
          if (voiceRef.current === voice) voiceRef.current = null;
          cancelAnimationFrame(raf);
          window.clearTimeout(endTimer);
          signal.removeEventListener('abort', onAbort);
          el.removeEventListener('loadedmetadata', onMeta);
          el.removeEventListener('seeked', begin);
          el.removeEventListener('playing', onPlaying);
          el.removeEventListener('timeupdate', check);
          el.removeEventListener('ended', onEnded);
          el.removeEventListener('error', onError);
          if (err) reject(err);
          else resolve();
        };
        const onAbort = () => finish();
        const onEnded = () => finish();
        // `timeupdate` kommt nur etwa viermal je Sekunde. Das Bereichsende wird
        // deshalb je Bild geprüft und das letzte Stück mit einem Timer getroffen.
        function check() {
          if (settled || !ready) return;
          optsRef.current.onProgress?.(item, el.currentTime);
          if (!range) return;
          const left = range.end - el.currentTime;
          if (left <= 0.001) {
            try {
              el.pause();
            } catch {
              /* ignore */
            }
            finish();
          } else if (left < 0.05 && !endTimer && !el.paused) {
            endTimer = window.setTimeout(() => {
              endTimer = 0;
              check();
            }, left * 1000);
          }
        }
        const frame = () => {
          raf = 0;
          check();
          if (!settled && !el.paused) raf = requestAnimationFrame(frame);
        };
        const onPlaying = () => {
          if (!raf) raf = requestAnimationFrame(frame);
        };
        const start = async () => {
          try {
            await el.play();
          } catch (err) {
            // Pause oder Stopp während des Anlaufens ist kein Fehler.
            if (settled || signal.aborted || pausedRef.current) return;
            // Den Ladefehler meldet `error`; dort ist ein zweiter Versuch möglich.
            if (el.error) return;
            finish(err instanceof Error ? err : new Error('PLAYBACK_FAILED'));
          }
        };
        function begin() {
          if (settled || ready) return;
          ready = true;
          if (!pausedRef.current) void start();
        }
        function onMeta() {
          if (range && range.start > 0) el.currentTime = range.start;
          else begin();
        }
        const load = (source: string) => {
          ready = false;
          el.loop = loop;
          el.src = source;
          // Ohne Startversatz sofort anlaufen lassen; sonst erst nach dem Sprung,
          // damit der Dateianfang nicht kurz zu hören ist.
          if (!range) begin();
        };
        function onError() {
          if (settled) return;
          if (retried || signal.aborted || !studio) {
            finish(new Error('PLAYBACK_FAILED'));
            return;
          }
          // Eine wiederverwendete URL kann inzwischen widerrufen sein.
          retried = true;
          acquireUrl(studio, item.id, signal, true).then(
            (next) => (next === null || settled ? finish() : load(next)),
            (err: unknown) => finish(err instanceof Error ? err : new Error('PLAYBACK_FAILED')),
          );
        }
        el.addEventListener('loadedmetadata', onMeta);
        el.addEventListener('seeked', begin);
        el.addEventListener('playing', onPlaying);
        el.addEventListener('timeupdate', check);
        el.addEventListener('ended', onEnded);
        el.addEventListener('error', onError);
        signal.addEventListener('abort', onAbort, { once: true });
        const voice: Voice = {
          pause: () => el.pause(),
          resume: async () => {
            if (ready) await start();
          },
        };
        voiceRef.current = voice;
        load(url);
      });
    },
    [studio],
  );

  /** Samplegenaue Schleife über WebAudio. false = hier nicht möglich. */
  const playBufferLoop = useCallback(
    async (item: PlayItem, signal: AbortSignal): Promise<boolean> => {
      if (!studio || bufferLoopFailed || !canFetchMedia()) return false;
      const url = await acquireUrl(studio, item.id, signal);
      if (signal.aborted || url === null) return true;
      let ctx: AudioContext | null = null;
      try {
        const response = await fetch(url, { signal });
        if (!response.ok) return false;
        const bytes = await response.arrayBuffer();
        // In der Rate der Datei dekodieren: ein Resampling des Puffers würde
        // genau an der Naht eine eigene Störung erzeugen.
        const head = new DataView(bytes);
        const isWav = bytes.byteLength > 28 && head.getUint32(0) === 0x52494646;
        ctx = isWav ? new AudioContext({ sampleRate: head.getUint32(24, true) }) : new AudioContext();
        const buffer = await ctx.decodeAudioData(bytes);
        if (signal.aborted) return true;
        const context = ctx;
        const node = context.createBufferSource();
        node.buffer = buffer;
        node.loop = true;
        node.connect(context.destination);
        voiceRef.current = { pause: () => void context.suspend(), resume: () => context.resume() };
        if (pausedRef.current) await context.suspend();
        const startedAt = context.currentTime;
        node.start(startedAt);
        await new Promise<void>((resolve, reject) => {
          let raf = 0;
          const unwatch = watchClock(
            () => !pausedRef.current,
            () => context.currentTime,
            () => {
              signal.removeEventListener('abort', end);
              end();
              reject(new Error('AUDIO_DEVICE_STALLED'));
            },
          );
          const tick = () => {
            optsRef.current.onProgress?.(item, (context.currentTime - startedAt) % buffer.duration);
            raf = requestAnimationFrame(tick);
          };
          tick();
          function end() {
            unwatch();
            cancelAnimationFrame(raf);
            node.stop();
            if (signal.aborted) resolve();
          }
          if (signal.aborted) end();
          else signal.addEventListener('abort', end, { once: true });
        });
        return true;
      } catch (err) {
        if (signal.aborted) return true;
        if (err instanceof Error && err.message === 'AUDIO_DEVICE_STALLED') throw err;
        bufferLoopFailed = true;
        voiceRef.current = null;
        return false;
      } finally {
        void ctx?.close();
      }
    },
    [studio],
  );

  const playList = useCallback(
    async (items: PlayItem[], mode: PlayerMode, nextRound?: () => Promise<PlayItem[]>) => {
      if (!items.length) return;
      invalidate();
      const generation = generationRef.current;
      const ctrl = new AbortController();
      abortRef.current = ctrl;
      runningRef.current = true;
      const current = () => generation === generationRef.current;
      const done = () => {
        runningRef.current = false;
        pausedRef.current = false;
        releaseCurrent();
        optsRef.current.onPlaying?.(null);
      };
      let queue = mode === 'single' ? items.slice(0, 1) : items.slice();
      // Eine einzelne Variante schleift ohne neues Laden je Runde.
      const seamless = mode === 'loop' && queue.length === 1 && !nextRound;
      for (;;) {
        let successes = 0;
        for (const item of queue) {
          optsRef.current.onPlaying?.({ item, mode });
          if (!current()) return;
          try {
            if (!(seamless && (await playBufferLoop(item, ctrl.signal)))) {
              if (!current()) return;
              await playElement(item, ctrl.signal, seamless);
            }
            if (!current()) return;
            successes += 1;
          } catch (err) {
            if (!current()) return;
            fail(err);
            if (err instanceof Error && err.message === 'AUDIO_DEVICE_STALLED') {
              // Betrifft jede weitere Datei der Liste genauso.
              done();
              return;
            }
          }
        }
        if (!successes || mode !== 'loop') {
          done();
          return;
        }
        await new Promise<void>((resolve) => setTimeout(resolve, 0));
        if (!current()) return;
        if (nextRound) {
          // Neue Runde: abgelehnte oder entfernte Varianten fallen heraus.
          try {
            queue = await nextRound();
          } catch (err) {
            if (!current()) return;
            fail(err);
            queue = [];
          }
          if (!current()) return;
          if (!queue.length) {
            done();
            return;
          }
        }
      }
    },
    [invalidate, releaseCurrent, playElement, playBufferLoop, fail],
  );

  const pause = useCallback(() => {
    if (!runningRef.current) return;
    // Gilt auch, solange die Datei noch lädt: sie startet dann erst bei resume.
    pausedRef.current = true;
    try {
      voiceRef.current?.pause();
    } catch {
      /* ignore */
    }
  }, []);

  const resume = useCallback(async () => {
    if (!runningRef.current || !pausedRef.current) return;
    pausedRef.current = false;
    try {
      await voiceRef.current?.resume();
    } catch (err) {
      fail(err);
    }
  }, [fail]);

  const stop = useCallback(() => {
    if (!runningRef.current) return;
    invalidate();
    optsRef.current.onPlaying?.(null);
  }, [invalidate]);

  const isActive = useCallback(() => runningRef.current && !pausedRef.current, []);
  const isPaused = useCallback(() => runningRef.current && pausedRef.current, []);

  useEffect(() => {
    return () => {
      invalidate();
      audioRef.current = null;
    };
  }, [invalidate]);

  // Stabiles Objekt: darf in Effekt-Abhängigkeiten stehen.
  return useMemo(
    () => ({ playList, pause, resume, stop, isActive, isPaused }),
    [playList, pause, resume, stop, isActive, isPaused],
  );
}
