import { useEffect, useMemo, useRef, useState } from 'react';
import type { PeaksResult } from '../state/studio-api';

export interface WaveSelection {
  start: number;
  end: number;
}

interface WaveProps {
  peaks: PeaksResult | null;
  selection: WaveSelection | null;
  playhead: number | null;
  totalFrames?: number;
  onChange(sel: WaveSelection): void;
  onSeek?(frame: number): void;
  height?: number;
  ariaLabel?: string;
  disabled?: boolean;
}

type Drag = { kind: 'create' | 'start' | 'end' | 'move'; originFrame: number; anchorFrame: number } | null;

type Viewport = { start: number; end: number };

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

function formatSeconds(secs: number, totalSecs: number): string {
  const maxDigits = totalSecs >= 100 ? 0 : totalSecs >= 10 ? 1 : 2;
  return `${secs.toFixed(maxDigits)} s`;
}

export function Wave({
  peaks,
  selection,
  playhead,
  totalFrames,
  onChange,
  onSeek,
  height = 220,
  ariaLabel = 'Wellenform',
  disabled = false,
}: WaveProps): JSX.Element {
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [drag, setDrag] = useState<Drag>(null);
  const [hoverFrame, setHoverFrame] = useState<number | null>(null);
  const [zoom, setZoom] = useState<{ start: number; end: number } | null>(null);
  const rate = peaks?.rate ?? 0;
  const frames =
    totalFrames != null && totalFrames > 0
      ? totalFrames
      : selection
        ? Math.max(selection.end, peaks?.frames ?? 1)
        : peaks?.frames ?? 0;

  // Viewport (sichtbarer Frame-Bereich) wird bei Größen-/Datenwechsel gültig geklemmt.
  const view = useMemo<Viewport>(() => {
    if (!zoom || frames <= 0) return { start: 0, end: Math.max(1, frames) };
    const start = Math.max(0, Math.min(Math.floor(zoom.start), Math.max(0, frames - 1)));
    const end = Math.max(start + 1, Math.min(frames, Math.ceil(zoom.end)));
    return { start, end };
  }, [zoom, frames]);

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
    const anchor = aroundFrame ?? Math.round((view.start + view.end) / 2);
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
    if (playhead != null && isZoomed) followPlayhead(playhead);
    // followPlayhead hängt vom aktuellen view ab; gewollt nur bei Playhead-Änderung.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playhead]);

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

      const totalSpan = Math.max(1, frames);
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
        const totalSecs = frames * secPerFrame;
        ctx.font = '10px "Cascadia Mono", Consolas, monospace';
        ctx.textBaseline = 'middle';
        for (let s = firstSec; s <= vEnd * secPerFrame + 1e-9; s += step) {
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
          const label = formatSeconds(s, totalSecs);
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
          ctx.fillRect(sx, waveTop, 1, waveH);
          ctx.fillRect(ex - 1, waveTop, 1, waveH);
        }
      }

      // Wellenform mit amplitude-relativer Darstellung und Dynamik-Erhalt
      const data = peaks?.min && peaks.max ? peaks : null;
      if (data) {
        const bins = Math.min(data.min.length, data.max.length);
        const peakFrames = peaks?.frames && peaks.frames > 0 ? peaks.frames : frames || 1;
        const peakRate = peaks?.rate && peaks.rate > 0 ? peaks.rate : rate;
        const useDuration = peakRate > 0 && peakFrames > 0;
        const xStartBin = useDuration
          ? (vStart * peakRate / peakFrames) * bins
          : (vStart / totalSpan) * bins;
        const pxPerBin = useDuration
          ? ((vSpan * peakRate / peakFrames) * bins) / Math.max(1, w)
          : ((vSpan / totalSpan) * bins) / Math.max(1, w);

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
        const floorPeak = 0.004;
        const audibleScale = visiblePeak > floorPeak ? Math.min(1, 0.85 / visiblePeak) : 0;
        const gain = audibleScale >= 1 ? 1 : Math.max(1, Math.min(60, audibleScale || 0));
        const useGain = visiblePeak > floorPeak ? gain : 1;

        ctx.fillStyle = 'rgba(127, 240, 205, 0.78)';
        const cols = Math.max(1, Math.floor(w));
        const pixelsPerCol = 1;
        for (let x = 0; x < cols; x += pixelsPerCol) {
          const binStart = xStartBin + (x / w) * pxPerBin * w;
          const binEnd = binStart + (pxPerBin * w) / w;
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
  }, [peaks, selection, playhead, frames, view, rate]);

  const onPointerDown = (ev: React.PointerEvent<HTMLDivElement>) => {
    if (disabled) return;
    const wrap = wrapRef.current;
    if (!wrap) return;
    wrap.setPointerCapture(ev.pointerId);
    const rect = wrap.getBoundingClientRect();
    const f = frameAt(ev.clientX, rect, frames, view);
    if (ev.shiftKey || !selection) {
      setDrag({ kind: 'create', originFrame: f, anchorFrame: f });
      onChange({ start: f, end: Math.min(frames, f + 1) });
    } else {
      const sx = selection.start;
      const ex = selection.end;
      const bandStart = ((sx - view.start) / span) * rect.width;
      const bandEnd = ((ex - view.start) / span) * rect.width;
      const px = ev.clientX - rect.left;
      const tol = 8;
      if (Math.abs(px - bandStart) <= tol) {
        setDrag({ kind: 'start', originFrame: f, anchorFrame: sx });
      } else if (Math.abs(px - bandEnd) <= tol) {
        setDrag({ kind: 'end', originFrame: f, anchorFrame: ex });
      } else if (px > bandStart && px < bandEnd) {
        setDrag({ kind: 'move', originFrame: f, anchorFrame: sx });
      } else {
        setDrag({ kind: 'create', originFrame: f, anchorFrame: f });
        onChange({ start: f, end: Math.min(frames, f + 1) });
      }
    }
  };

  const onPointerMove = (ev: React.PointerEvent<HTMLDivElement>) => {
    const wrap = wrapRef.current;
    if (!wrap) return;
    const rect = wrap.getBoundingClientRect();
    const f = frameAt(ev.clientX, rect, frames, view);
    setHoverFrame(f);
    if (!drag) return;
    if (drag.kind === 'create') {
      const start = Math.min(drag.originFrame, f);
      const end = Math.max(drag.originFrame, f);
      onChange({ start, end: Math.max(start + 1, end) });
    } else if (drag.kind === 'start' && selection) {
      const start = Math.max(0, Math.min(f, selection.end - 1));
      onChange({ start, end: selection.end });
    } else if (drag.kind === 'end' && selection) {
      const end = Math.max(selection.start + 1, Math.min(frames, f));
      onChange({ start: selection.start, end });
    } else if (drag.kind === 'move' && selection) {
      const len = selection.end - selection.start;
      const delta = f - drag.originFrame;
      let ns = drag.anchorFrame + delta;
      if (ns < 0) ns = 0;
      if (ns + len > frames) ns = frames - len;
      onChange({ start: ns, end: ns + len });
    }
  };

  const onPointerUp = (ev: React.PointerEvent<HTMLDivElement>) => {
    if (wrapRef.current) {
      try {
        wrapRef.current.releasePointerCapture(ev.pointerId);
      } catch {
        /* ignore */
      }
    }
    setDrag(null);
  };

  const onDoubleClick = (ev: React.MouseEvent<HTMLDivElement>) => {
    if (!onSeek) return;
    const wrap = wrapRef.current;
    if (!wrap) return;
    const rect = wrap.getBoundingClientRect();
    onSeek(frameAt(ev.clientX, rect, frames, view));
  };

  const onWheel = (ev: React.WheelEvent<HTMLDivElement>) => {
    if (disabled || frames <= 0) return;
    // Strg+Mausrad = Zoom um Cursorposition, ansonsten horizontaler Pan
    if (ev.ctrlKey) {
      ev.preventDefault();
      const wrap = wrapRef.current;
      if (!wrap) return;
      const rect = wrap.getBoundingClientRect();
      const anchor = frameAt(ev.clientX, rect, frames, view);
      zoomBy(ev.deltaY > 0 ? 1.25 : 0.8, anchor);
    } else if (isZoomed) {
      ev.preventDefault();
      const delta = Math.round((ev.deltaY !== 0 ? ev.deltaY : ev.deltaX) * (span / 400));
      panBy(delta);
    }
  };

  const onKeyDown = (ev: React.KeyboardEvent<HTMLDivElement>) => {
    if (disabled || frames <= 0) return;
    const big = span > 64;
    switch (ev.key) {
      case '+':
      case '=':
        ev.preventDefault();
        zoomBy(0.8, playhead ?? undefined);
        break;
      case '-':
      case '_':
        ev.preventDefault();
        zoomBy(1.25, playhead ?? undefined);
        break;
      case '0':
        ev.preventDefault();
        applyZoom(null);
        break;
      case 'ArrowLeft':
        ev.preventDefault();
        if (isZoomed && ev.altKey) panBy(-Math.max(1, Math.round(span * 0.1)));
        else if (isZoomed) panBy(-Math.max(1, Math.round(span * 0.05)));
        else if (onSeek) onSeek(Math.max(0, (playhead ?? 0) - (big ? 1 : 1)));
        break;
      case 'ArrowRight':
        ev.preventDefault();
        if (isZoomed && ev.altKey) panBy(Math.max(1, Math.round(span * 0.1)));
        else if (isZoomed) panBy(Math.max(1, Math.round(span * 0.05)));
        else if (onSeek) onSeek(Math.min(Math.max(0, frames - 1), (playhead ?? 0) + 1));
        break;
      case 'PageUp':
        ev.preventDefault();
        panBy(-Math.max(1, Math.round(span * 0.5)));
        break;
      case 'PageDown':
        ev.preventDefault();
        panBy(Math.max(1, Math.round(span * 0.5)));
        break;
      case 'Home':
        ev.preventDefault();
        if (onSeek) onSeek(view.start);
        break;
      case 'End':
        ev.preventDefault();
        if (onSeek) onSeek(Math.max(0, view.end - 1));
        break;
      default:
        break;
    }
  };

  const overlay = useMemo(() => {
    if (hoverFrame == null || frames <= 0) return null;
    return { frame: hoverFrame };
  }, [hoverFrame, frames]);

  return (
    <div
      ref={wrapRef}
      className={`wave ${disabled ? 'wave--disabled' : ''} ${isZoomed ? 'wave--zoomed' : ''}`}
      style={{ height }}
      role="application"
      aria-label={`${ariaLabel} – ${formatFrameLabel(view.start, rate)} bis ${formatFrameLabel(view.end, rate)}, ${isZoomed ? 'gezoomt' : 'Gesamtansicht'}`}
      tabIndex={0}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerLeave={() => setHoverFrame(null)}
      onDoubleClick={onDoubleClick}
      onWheel={onWheel}
      onKeyDown={onKeyDown}
    >
      <canvas ref={canvasRef} className="wave__canvas" />
      {overlay ? (
        <div className="wave__cursor" aria-hidden="true">
          <span>{formatFrameLabel(overlay.frame, rate)}</span>
        </div>
      ) : null}
      <div className="wave__zoom" role="group" aria-label="Zoomsteuerung">
        <button
          type="button"
          className="wave__zoombtn"
          onClick={() => zoomBy(1.25, playhead ?? undefined)}
          disabled={disabled || frames <= 1}
          aria-label="Verkleinern"
          title="Verkleinern (−)"
        >
          −
        </button>
        <button
          type="button"
          className="wave__zoombtn"
          onClick={() => zoomBy(0.8, playhead ?? undefined)}
          disabled={disabled || frames <= 1 || span <= 16}
          aria-label="Vergrößern"
          title="Vergrößern (+)"
        >
          +
        </button>
        <button
          type="button"
          className="wave__zoombtn wave__zoombtn--wide"
          onClick={() => applyZoom(null)}
          disabled={disabled || !isZoomed}
          aria-label="Gesamtansicht anzeigen"
          title="Gesamtansicht (0)"
        >
          Gesamt
        </button>
      </div>
    </div>
  );
}

function formatFrameLabel(frame: number, rate: number): string {
  if (rate > 0) {
    return `${(frame / rate).toFixed(2)} s`;
  }
  return `${frame.toLocaleString('de-DE')} f`;
}
