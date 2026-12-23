import { memo, useEffect, useRef, useState } from 'react';
import { useLang } from '../i18n/useLang.ts';
import { loadThumb } from '../state/peaks';
import type { Candidate, PeaksResult, Studio } from '../state/studio-api';

const WIDTH = 60;
const HEIGHT = 20;

function pathOf(peaks: PeaksResult): string {
  const bins = Math.min(peaks.min.length, peaks.max.length);
  let top = 0;
  for (let i = 0; i < bins; i += 1) {
    top = Math.max(top, Math.abs(peaks.min[i] ?? 0), Math.abs(peaks.max[i] ?? 0));
  }
  if (!bins || top <= 0) return `M0 ${HEIGHT / 2}H${WIDTH}`;
  const mid = HEIGHT / 2;
  const scale = (mid - 1) / top;
  let d = '';
  for (let i = 0; i < bins; i += 1) {
    const x = (((i + 0.5) * WIDTH) / bins).toFixed(1);
    const hi = mid - (peaks.max[i] ?? 0) * scale - 0.4;
    const lo = mid - (peaks.min[i] ?? 0) * scale + 0.4;
    d += `M${x} ${hi.toFixed(1)}V${lo.toFixed(1)}`;
  }
  return d;
}

/** Kleine, auf ihre Spitze normierte Wellenform; lädt erst bei Sichtbarkeit. */
export const ClipThumb = memo(function ClipThumb({
  studio,
  candidate,
  sourceArtifactId,
}: {
  studio: Studio | undefined;
  candidate: Candidate;
  sourceArtifactId: string | null;
}): JSX.Element {
  useLang();
  const ref = useRef<SVGSVGElement | null>(null);
  const [path, setPath] = useState('');
  const candidateRef = useRef(candidate);
  candidateRef.current = candidate;

  useEffect(() => {
    const el = ref.current;
    if (!studio || !el) return undefined;
    let visible = false;
    let done = false;
    let live = true;
    setPath('');
    const observer = new IntersectionObserver((entries) => {
      visible = entries[entries.length - 1]?.isIntersecting ?? false;
      if (!visible || done) return;
      done = true;
      void loadThumb(studio, candidateRef.current, sourceArtifactId, () => live && visible).then((peaks) => {
        if (!live) return;
        if (peaks) setPath(pathOf(peaks));
        // Vor dem Laden wieder weggescrollt: beim nächsten Mal erneut versuchen.
        else if (!visible) done = false;
      });
    });
    observer.observe(el);
    return () => {
      live = false;
      observer.disconnect();
    };
  }, [studio, candidate.artifact_id, sourceArtifactId]);

  return (
    <svg ref={ref} className="clip-thumb" viewBox={`0 0 ${WIDTH} ${HEIGHT}`} width={WIDTH} height={HEIGHT} aria-hidden="true">
      <path d={path} />
    </svg>
  );
});
