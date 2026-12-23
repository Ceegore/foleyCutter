import { t } from '../i18n/index.ts';

export function LogoMark({ size = 28 }: { size?: number }): JSX.Element {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 40 40"
      width={size}
      height={size}
      role="img"
      aria-label={t('common.logo')}
    >
      <defs>
        <linearGradient id="logo-mint" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#7ff0cd" />
          <stop offset="1" stopColor="#3aa896" />
        </linearGradient>
      </defs>
      <circle cx="20" cy="20" r="18.5" fill="#0f1916" />
      <circle cx="20" cy="20" r="18.5" fill="none" stroke="url(#logo-mint)" strokeOpacity="0.55" strokeWidth="1.4" />
      <g stroke="#7ff0cd" strokeWidth="2.6" strokeLinecap="round" fill="none">
        <path d="M8.5 20h2" />
        <path d="M12.6 16.2v7.6" />
        <path d="M16.2 11.8v16.4" />
        <path d="M20 7.6v24.8" />
        <path d="M23.8 13v14" />
        <path d="M27.4 16.4v7.2" />
        <path d="M31.5 20h-2" />
      </g>
    </svg>
  );
}

export function WaveIllustration(): JSX.Element {
  const bars: number[] = [];
  let seed = 42;
  const next = () => {
    seed = (seed * 1103515245 + 12345) & 0x7fffffff;
    return seed / 0x7fffffff;
  };
  for (let i = 0; i < 160; i += 1) {
    const env = Math.sin((i / 160) * Math.PI);
    const noise = 0.35 + 0.65 * next();
    bars.push(Math.max(0.18, env * noise));
  }
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 640 200"
      width="100%"
      height="100%"
      role="img"
      aria-label={t('common.waveArt')}>
      <defs>
        <linearGradient id="il-mint" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#3aa896" stopOpacity="0.45" />
          <stop offset="0.5" stopColor="#7ff0cd" stopOpacity="0.95" />
          <stop offset="1" stopColor="#3aa896" stopOpacity="0.45" />
        </linearGradient>
        <linearGradient id="il-warm" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#f3a55c" stopOpacity="0.15" />
          <stop offset="0.5" stopColor="#f3a55c" stopOpacity="0.8" />
          <stop offset="1" stopColor="#f3a55c" stopOpacity="0.15" />
        </linearGradient>
      </defs>
      <g transform="translate(0 100)">
        {bars.map((h, i) => {
          const x = 8 + (i * 624) / bars.length;
          const hh = h * 78;
          return (
            <rect
              key={i}
              x={x}
              y={-hh}
              width={2.2}
              height={hh * 2}
              fill={i % 17 === 0 ? 'url(#il-warm)' : 'url(#il-mint)'}
              rx={1.1}
              opacity={0.8}
            />
          );
        })}
      </g>
    </svg>
  );
}
