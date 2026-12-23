export function formatRate(rate: number | null | undefined): string {
  if (!rate) return '—';
  if (Math.abs(rate - Math.round(rate)) < 0.001) return `${Math.round(rate)} Hz`;
  return `${rate.toFixed(2)} Hz`;
}
