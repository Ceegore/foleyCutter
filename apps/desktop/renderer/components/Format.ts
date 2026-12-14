export function formatFrame(frame: number | null | undefined, rate: number | null | undefined): string {
  if (frame == null || !rate || rate <= 0) return '—';
  const totalSec = frame / rate;
  const hours = Math.floor(totalSec / 3600);
  const mins = Math.floor((totalSec % 3600) / 60);
  const secs = totalSec % 60;
  const secStr = secs.toFixed(3).padStart(6, '0');
  return `${hours.toString().padStart(2, '0')}:${mins.toString().padStart(2, '0')}:${secStr}`;
}

export function formatFrameCompact(frame: number | null | undefined, rate: number | null | undefined): string {
  if (frame == null || frame == null || !rate || rate <= 0) return '—';
  const totalMs = Math.round((frame / rate) * 1000);
  const m = Math.floor(totalMs / 60000);
  const s = Math.floor((totalMs % 60000) / 1000);
  const ms = totalMs % 1000;
  return `${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}.${ms
    .toString()
    .padStart(3, '0')}`;
}

export function formatRate(rate: number | null | undefined): string {
  if (!rate) return '—';
  if (Math.abs(rate - Math.round(rate)) < 0.001) return `${Math.round(rate)} Hz`;
  return `${rate.toFixed(2)} Hz`;
}
