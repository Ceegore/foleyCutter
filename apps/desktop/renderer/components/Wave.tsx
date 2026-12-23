import { useEffect, useMemo, useRef, useState } from 'react';
import type { PeaksResult } from '../state/studio-api';
import { locale, t } from '../i18n/index.ts';
import { contextView, dragKindAt, formatTime, viewShows, type DragKind, type FrameRange } from '../state/timing';

export type WaveSelection = FrameRange;

export interface WaveFocus extends FrameRange {
  nonce: number;
}

interface WaveProps {
  peaks: PeaksResult | null;
  /** Feinere Peaks für einen Teilbereich; ersetzt die Übersicht, wo sie reicht. */
  detail?: PeaksResult | null;
  selection: WaveSelection | null;
  playhead: number | null;
  totalFrames: number;
  rate: number;
  /** Wechsel (andere Quelle) setzt den Zoom zurück. */
  resetKey?: string;
  /** Neue `nonce` holt den Bereich mit Umfeld ins Bild. */
  focus?: WaveFocus | null;
  onViewChange?(view: FrameRange): void;
  onChange(sel: WaveSelection): void;
  onSeek?(frame: number): void;
  height?: number;
  ariaLabel?: string;
}

interface Drag {
  kind: DragKind;
  originX: number;
  originFrame: number;
  from: WaveSelection;
  moved: boolean;
}

type Viewport = FrameRange;

const DRAG_THRESHOLD_PX = 3;

function frameAt(
  clientX: number,
  rect: DOMRect,
  totalFrames: number,
  view: Viewport,
): number {
  const rel = Math.min(Math.max(0, clientX - rect.left), rect.width);
  const ratio = rect.width === 0 ? 0 : rel / rect.width;
  return Math.max(0, Math.min(totalFrames, Math.round(view.start + ratio * (view.end - view.start))));
}

function tickLabel(secs: number, step: number): string {
  const digits = step >= 1 ? 0 : Math.min(3, Math.ceil(-Math.log10(step)));
  if (secs < 60) return `${secs.toFixed(digits)} s`;
  const minutes = Math.floor(secs / 60 + 1e-9);
  const rest = Math.max(0, secs - minutes * 60).toFixed(digits);
  return `${minutes}:${rest.padStart(digits ? digits + 3 : 2, '0')}`;
}

export function Wave({
  peaks,
  detail = null,
  selection,
  playhead,
  totalFrames: frames,
  rate,
  resetKey = '',
  focus = null,
  onViewChange,
  onChange,
  onSeek,
  height = 220,
  ariaLabel = t('editor.waveform'),
}: WaveProps): JSX.Element {
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const dragRef = useRef<Drag | null>(null);
  const [hoverKind, setHoverKind] = useState<DragKind>('create');
  const [hoverFrame, setHoverFrame] = useState<number | null>(null);
  const [zoom, setZoom] = useState<Viewport | null>(null);
  const [seen, setSeen] = useState<{ key: string; nonce: number }>({ key: resetKey, nonce: 0 });
  const disabled = frames <= 0;

  // Viewport (sichtbarer Frame-Bereich) wird bei Größen-/Datenwechsel gültig geklemmt.
  const view = useMemo<Viewport>(() => {
    if (!zoom || frames <= 0) return { start: 0, end: Math.max(1, frames) };
    const start = Math.max(0, Math.min(Math.floor(zoom.start), Math.max(0, frames - 1)));
    const end = Math.max(start + 1, Math.min(frames, Math.ceil(zoom.end)));
    return { start, end };
  }, [zoom, frames]);

  // Zustand beim Rendern nachziehen statt im Effekt: so erscheint nie ein Bild
  // mit neuer Quelle und altem Zoom.
  const nonce = focus?.nonce ?? 0;
  if (seen.key !== resetKey || seen.nonce !== nonce) {
    const newSource = seen.key !== resetKey;
    setSeen({ key: resetKey, nonce });
    if (focus && nonce !== seen.nonce && frames > 0) {
      if (newSource || !viewShows(view, focus)) setZoom(contextView(focus, rate, frames));
    } else if (newSource) {
      setZoom(null);
    }
  }

  useEffect(() => {
    onViewChange?.(view);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view]);

  const span = Math.max(1, view.end - view.start);
  const isZoomed = view.start > 0 || view.end < frames;

  const clampView = (start: number, end: number): Viewport => {
    const maxSpan = Math.max(1, frames);
    let s = start;
    let e = end;
    if (e - s < 1) e = s + 1;
    if (e - s > maxSpan) {
      e = s + maxSpan;
    }
    if (s < 0) {
      e -= s;
      s = 0;
    }
    if (e > maxSpan) {
      s -= e - maxSpan;
      e = maxSpan;
    }
    return { start: Math.max(0, Math.round(s)), end: Math.max(1, Math.round(e)) };
  };

  const applyZoom = (next: Viewport | null) => {
    if (frames <= 0) return;
    if (!next) {
      setZoom(null);
      return;
    }
    const clamped = clampView(next.start, next.end);
    if (clamped.start <= 0 && clamped.end >= frames) setZoom(null);
    else setZoom(clamped);
  };

  const zoomBy = (factor: number, aroundFrame?: number) => {
    if (frames <= 0) return;
    // Ohne Mausposition um den sichtbaren Teil der Auswahl zoomen.
    const mid = selection ? (selection.start + selection.end) / 2 : NaN;
    const anchor =
      aroundFrame ?? (mid >= view.start && mid <= view.end ? Math.round(mid) : Math.round((view.start + view.end) / 2));
    const currentSpan = view.end - view.start;
    const nextSpan = Math.max(16, Math.min(frames, Math.round(currentSpan * factor)));
    const ratio = currentSpan === 0 ? 0.5 : (anchor - view.start) / currentSpan;
    const start = anchor - ratio * nextSpan;
    applyZoom({ start, end: start + nextSpan });
  };

  const panBy = (deltaFrames: number) => {
    if (!isZoomed) return;
    applyZoom({ start: view.start + deltaFrames, end: view.end + deltaFrames });
  };

  const followPlayhead = (frame: number) => {
    if (!isZoomed) return;
    if (frame < view.start || frame > view.end) {
      const len = view.end - view.start;
      applyZoom({ start: frame - len / 2, end: frame + len / 2 });
    }
  };

  useEffect(() => {
    if (playhead != null && isZoomed && !dragRef.current) followPlayhead(playhead);
    // followPlayhead hängt vom aktuellen view ab; gewollt nur bei Playhead-Änderung.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playhead]);

  // Wheel muss nativ und nicht-passiv registriert werden, damit preventDefault
  // fuer Zoom/Pan wirkt und keine Browser-Warnung entsteht.
  useEffect(() => {
    const wrap = wrapRef.current;
    if (!wrap) return undefined;
    const onWheel = (ev: WheelEvent) => {
      if (disabled || frames <= 0) return;
      if (ev.ctrlKey) {
        ev.preventDefault();
        const rect = wrap.getBoundingClientRect();
        const anchor = frameAt(ev.clientX, rect, frames, view);
        zoomBy(ev.deltaY > 0 ? 1.25 : 0.8, anchor);
      } else if (isZoomed) {
        ev.preventDefault();
        const delta = Math.round((ev.deltaY !== 0 ? ev.deltaY : ev.deltaX) * (span / 400));
        panBy(delta);
      }
    };
    wrap.addEventListener('wheel', onWheel, {passive: false});
    return () => wrap.removeEventListener('wheel', onWheel);
  });

  useEffect(() => {
    const canvas = canvasRef.current;
    const wrap = wrapRef.current;
    if (!canvas || !wrap) return undefined;
    const draw = () => {
      const dpr = window.devicePixelRatio || 1;
      const rect = wrap.getBoundingClientRect();
      const w = Math.max(1, Math.floor(rect.width));
      const h = Math.max(1, Math.floor(rect.height));
      canvas.width = Math.floor(w * dpr);
      canvas.height = Math.floor(h * dpr);
      canvas.style.width = `${w}px`;
      canvas.style.height = `${h}px`;
      const ctx = canvas.getContext('2d');
      if (!ctx) return;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, w, h);

      const vStart = view.start;
      const vEnd = view.end;
      const vSpan = Math.max(1, vEnd - vStart);

      // Zeitlineal oben
      const rulerH = 20;
      ctx.fillStyle = 'rgba(10, 16, 14, 0.92)';
      ctx.fillRect(0, 0, w, rulerH);
      ctx.strokeStyle = 'rgba(164, 180, 176, 0.22)';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(0, rulerH + 0.5);
      ctx.lineTo(w, rulerH + 0.5);
      ctx.stroke();

      const secPerFrame = rate > 0 ? 1 / rate : 0;
      const visibleSecs = secPerFrame > 0 ? vSpan * secPerFrame : 0;
      if (secPerFrame > 0 && visibleSecs > 0) {
        const targetTicks = Math.max(4, Math.min(12, Math.floor(w / 90)));
        const rawStep = visibleSecs / targetTicks;
        const steps = [0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 30, 60, 120, 300, 600];
        const step = steps.find((s) => s >= rawStep) ?? steps[steps.length - 1] ?? 1;
        const firstSec = Math.ceil((vStart * secPerFrame) / step) * step;
        ctx.font = '10px "Cascadia Mono", Consolas, monospace';
        ctx.textBaseline = 'middle';
        for (let i = 0; firstSec + i * step <= vEnd * secPerFrame + 1e-9; i += 1) {
          const s = firstSec + i * step;
          const frameAtTick = s / secPerFrame;
          const rel = (frameAtTick - vStart) / vSpan;
          if (rel < 0 || rel > 1) continue;
          const x = Math.round(rel * w) + 0.5;
          ctx.strokeStyle = 'rgba(164, 180, 176, 0.35)';
          ctx.beginPath();
          ctx.moveTo(x, rulerH - 7);
          ctx.lineTo(x, rulerH);
          ctx.stroke();
          ctx.fillStyle = 'rgba(164, 180, 176, 0.85)';
          const label = tickLabel(s, step);
          ctx.fillText(label, Math.min(Math.max(4, x + 4), w - ctx.measureText(label).width - 4), rulerH / 2);
        }
      }

      // feine Rasterlinien im Wellenbereich
      ctx.strokeStyle = 'rgba(164, 180, 176, 0.06)';
      for (let i = 1; i < 8; i += 1) {
        const x = (w * i) / 8;
        ctx.beginPath();
        ctx.moveTo(x + 0.5, rulerH);
        ctx.lineTo(x + 0.5, h);
        ctx.stroke();
      }

      const waveTop = rulerH;
      const waveH = Math.max(1, h - rulerH);
      const mid = waveTop + waveH / 2;
      const peaksHeight = waveH * 0.42;

      // Auswahlband (in sichtbaren Bereich projiziert)
      if (selection && frames > 0) {
        const sStart = Math.max(vStart, Math.min(vEnd, selection.start));
        const sEnd = Math.max(vStart, Math.min(vEnd, selection.end));
        if (sEnd > sStart) {
          const sx = Math.round(((sStart - vStart) / vSpan) * w);
          const ex = Math.round(((sEnd - vStart) / vSpan) * w);
          ctx.fillStyle = 'rgba(127, 240, 205, 0.10)';
          ctx.fillRect(sx, waveTop, Math.max(1, ex - sx), waveH);
          ctx.fillStyle = 'rgba(127, 240, 205, 0.85)';
          // Kanten mit Griffen; nur zeichnen, wenn die Kante im Fenster liegt.
          if (selection.start >= vStart) {
            ctx.fillRect(sx, waveTop, 1, waveH);
            ctx.fillRect(sx - 5, h - 16, 6, 16);
          }
          if (selection.end <= vEnd) {
            ctx.fillRect(ex - 1, waveTop, 1, waveH);
            ctx.fillRect(ex - 1, h - 16, 6, 16);
          }
        }
      }

      // Wellenform mit amplitude-relativer Darstellung und Dynamik-Erhalt
      const spanOf = (p: PeaksResult) => {
        const from = p.start_frame ?? 0;
        return { from, to: p.end_frame_exclusive ?? (p.frames > 0 ? p.frames : frames) };
      };
      const covers = detail ? spanOf(detail) : null;
      const data =
        detail && covers && covers.from <= vStart && covers.to >= vEnd
          ? detail
          : peaks?.min && peaks.max
            ? peaks
            : null;
      if (data) {
        const bins = Math.min(data.min.length, data.max.length);
        const { from, to } = spanOf(data);
        const peakFrames = Math.max(1, to - from);
        const xStartBin = ((vStart - from) / peakFrames) * bins;
        const pxPerBin = ((vSpan / peakFrames) * bins) / Math.max(1, w);

        // echte Spitzenampitude im sichtbaren Bereich für relative Skalierung
        let visiblePeak = 0;
        if (bins > 0) {
          const b0 = Math.max(0, Math.floor(xStartBin));
          const b1 = Math.min(bins - 1, Math.ceil(xStartBin + pxPerBin * w));
          for (let i = b0; i <= b1; i += 1) {
            const lo = Math.abs(data.min[i] ?? 0);
            const hi = Math.abs(data.max[i] ?? 0);
            if (lo > visiblePeak) visiblePeak = lo;
            if (hi > visiblePeak) visiblePeak = hi;
          }
        }
        // Bei sehr leisen Signalen (< 2 % Vollausschlag) relativ anheben, um Dynamik zu zeigen.
        // Keine Verstärkung, wenn Spitze bereits groß genug ist; Stille bleibt flach.
        const useGain = visiblePeak > 0 ? Math.max(1, Math.min(250, 0.86 / visiblePeak)) : 1;

        ctx.fillStyle = 'rgba(127, 240, 205, 0.78)';
        const cols = Math.max(1, Math.floor(w));
        let prevLo: number | null = null;
        let prevHi = 0;
        for (let x = 0; x < cols; x += 1) {
          const binStart = xStartBin + x * pxPerBin;
          const binEnd = binStart + pxPerBin;
          const i0 = Math.max(0, Math.floor(binStart));
          const i1 = Math.min(bins - 1, Math.max(i0, Math.floor(binEnd)));
          let lo = 1;
          let hi = -1;
          for (let i = i0; i <= i1; i += 1) {
            const v0 = data.min[i] ?? 0;
            const v1 = data.max[i] ?? 0;
            if (v0 < lo) lo = v0;
            if (v1 > hi) hi = v1;
          }
          if (hi < lo) continue;
          // Tief gezoomt besteht jede Spalte aus Einzelwerten; mit der Nachbarspalte
          // verbinden, damit eine Linie statt loser Punkte entsteht.
          const ownLo = lo;
          const ownHi = hi;
          if (prevLo !== null && pxPerBin < 2) {
            if (prevHi < lo) lo = prevHi;
            if (prevLo > hi) hi = prevLo;
          }
          prevLo = ownLo;
          prevHi = ownHi;
          lo = Math.max(-1, Math.min(1, lo * useGain));
          hi = Math.max(-1, Math.min(1, hi * useGain));
          const yTop = mid - hi * peaksHeight;
          const yBot = mid - lo * peaksHeight;
          ctx.fillRect(x, yTop, 1, Math.max(1, yBot - yTop));
        }
      }

      // Kennlinie Mitte
      ctx.strokeStyle = 'rgba(164, 180, 176, 0.20)';
      ctx.beginPath();
      ctx.moveTo(0, mid + 0.5);
      ctx.lineTo(w, mid + 0.5);
      ctx.stroke();

      // Playhead (nur wenn sichtbar)
      if (playhead != null && frames > 0 && playhead >= vStart && playhead <= vEnd) {
        const px = Math.round(((playhead - vStart) / vSpan) * w);
        ctx.fillStyle = '#f3a55c';
        ctx.fillRect(px, waveTop, 2, waveH);
        ctx.beginPath();
        ctx.moveTo(px - 5, waveTop);
        ctx.lineTo(px + 7, waveTop);
        ctx.lineTo(px + 1, waveTop + 8);
        ctx.closePath();
        ctx.fill();
      }
    };
    draw();
    const ro = new ResizeObserver(draw);
    ro.observe(wrap);
    return () => ro.disconnect();
  }, [peaks, detail, selection, playhead, frames, view, rate]);

  const kindAt = (ev: React.PointerEvent<HTMLDivElement>, rect: DOMRect): DragKind =>
    dragKindAt(ev.clientX - rect.left, selection, view, rect.width, frames, ev.shiftKey);

  const onPointerDown = (ev: React.PointerEvent<HTMLDivElement>) => {
    const wrap = wrapRef.current;
    if (disabled || !wrap || ev.button !== 0) return;
    wrap.setPointerCapture(ev.pointerId);
    const rect = wrap.getBoundingClientRect();
    const f = frameAt(ev.clientX, rect, frames, view);
    dragRef.current = {
      kind: kindAt(ev, rect),
      originX: ev.clientX,
      originFrame: f,
      from: selection ?? { start: f, end: f },
      moved: false,
    };
  };

  const onPointerMove = (ev: React.PointerEvent<HTMLDivElement>) => {
    const wrap = wrapRef.current;
    if (!wrap || disabled) return;
    const rect = wrap.getBoundingClientRect();
    const f = frameAt(ev.clientX, rect, frames, view);
    setHoverFrame(f);
    const drag = dragRef.current;
    if (!drag) {
      setHoverKind(kindAt(ev, rect));
      return;
    }
    // Ein Klick ohne Bewegung verändert die Auswahl nicht.
    if (!drag.moved && Math.abs(ev.clientX - drag.originX) < DRAG_THRESHOLD_PX) return;
    drag.moved = true;
    const delta = f - drag.originFrame;
    const { start, end } = drag.from;
    if (drag.kind === 'create') {
      const a = Math.min(drag.originFrame, f);
      onChange({ start: a, end: Math.max(a + 1, drag.originFrame, f) });
    } else if (drag.kind === 'start') {
      onChange({ start: Math.max(0, Math.min(end - 1, start + delta)), end });
    } else if (drag.kind === 'end') {
      onChange({ start, end: Math.min(frames, Math.max(start + 1, end + delta)) });
    } else {
      const shift = Math.max(-start, Math.min(frames - end, delta));
      onChange({ start: start + shift, end: end + shift });
    }
  };

  const endDrag = () => {
    dragRef.current = null;
  };

  const onDoubleClick = (ev: React.MouseEvent<HTMLDivElement>) => {
    if (!onSeek) return;
    const wrap = wrapRef.current;
    if (!wrap) return;
    const rect = wrap.getBoundingClientRect();
    onSeek(frameAt(ev.clientX, rect, frames, view));
  };

  // Nur Zoom und Verschieben; alles andere (auch ungezoomte Pfeiltasten)
  // bleibt bei den globalen Kürzeln.
  const onKeyDown = (ev: React.KeyboardEvent<HTMLDivElement>) => {
    if (disabled || ev.ctrlKey || ev.metaKey) return;
    const pan = (share: number) => panBy(Math.sign(share) * Math.max(1, Math.round(span * Math.abs(share))));
    let action: (() => void) | null = null;
    if (ev.key === '+' || ev.key === '=') action = () => zoomBy(0.8);
    else if (ev.key === '-' || ev.key === '_') action = () => zoomBy(1.25);
    else if (ev.key === '0') action = () => applyZoom(null);
    else if (isZoomed) {
      const step = ev.altKey ? 0.1 : 0.05;
      if (ev.key === 'ArrowLeft') action = () => pan(-step);
      else if (ev.key === 'ArrowRight') action = () => pan(step);
      else if (ev.key === 'PageUp') action = () => pan(-0.5);
      else if (ev.key === 'PageDown') action = () => pan(0.5);
      else if (ev.key === 'Home') action = () => panBy(-frames);
      else if (ev.key === 'End') action = () => panBy(frames);
    }
    if (!action) return;
    ev.preventDefault();
    action();
  };

  const overlay = useMemo(() => {
    if (hoverFrame == null || frames <= 0) return null;
    return { frame: hoverFrame };
  }, [hoverFrame, frames]);

  return (
    <div
      ref={wrapRef}
      className={`wave wave--grab-${hoverKind} ${disabled ? 'wave--disabled' : ''} ${isZoomed ? 'wave--zoomed' : ''}`}
      style={{ height }}
      role="application"
      aria-label={t(isZoomed ? 'editor.waveAriaZoomed' : 'editor.waveAriaFull', {
        label: ariaLabel,
        from: formatFrameLabel(view.start, rate),
        to: formatFrameLabel(view.end, rate),
      })}
      tabIndex={0}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={endDrag}
      onPointerCancel={endDrag}
      onPointerLeave={() => setHoverFrame(null)}
      onDoubleClick={onDoubleClick}
      onKeyDown={onKeyDown}
    >
      <canvas ref={canvasRef} className="wave__canvas" />
      {overlay ? (
        <div className="wave__cursor" aria-hidden="true">
          <span>{formatFrameLabel(overlay.frame, rate)}</span>
        </div>
      ) : null}
      <div
        className="wave__zoom"
        role="group"
        aria-label={t('editor.zoomAria')}
        // Buttons im Overlay duerfen keinen Auswahl-Drag der Wellenform starten;
        // sonst wird der Klick per Pointer-Capture verschluckt und zoomt nicht.
        onPointerDown={(e) => e.stopPropagation()}
        onDoubleClick={(e) => e.stopPropagation()}
      >
        <button
          type="button"
          className="wave__zoombtn"
          onClick={() => zoomBy(1.25)}
          disabled={disabled || frames <= 1}
          aria-label={t('editor.zoomOut')}
          title={t('editor.zoomOutTitle')}
        >
          −
        </button>
        <button
          type="button"
          className="wave__zoombtn"
          onClick={() => zoomBy(0.8)}
          disabled={disabled || frames <= 1 || span <= 16}
          aria-label={t('editor.zoomIn')}
          title={t('editor.zoomInTitle')}
        >
          +
        </button>
        <button
          type="button"
          className="wave__zoombtn wave__zoombtn--wide"
          onClick={() => applyZoom(null)}
          disabled={disabled || !isZoomed}
          aria-label={t('editor.zoomFullAria')}
          title={t('editor.zoomFullTitle')}
        >
          {t('editor.zoomFull')}
        </button>
      </div>
    </div>
  );
}

function formatFrameLabel(frame: number, rate: number): string {
  if (rate > 0) {
    return formatTime(frame, rate);
  }
  return t('editor.framesShort', { n: frame.toLocaleString(locale()) });
}
