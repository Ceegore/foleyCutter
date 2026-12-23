import type { SVGProps } from 'react';

export type IconName =
  | 'wave'
  | 'folder'
  | 'folderNew'
  | 'import'
  | 'play'
  | 'pause'
  | 'stop'
  | 'loop'
  | 'check'
  | 'x'
  | 'alert'
  | 'refresh'
  | 'export'
  | 'render'
  | 'close'
  | 'chevron'
  | 'gear'
  | 'dot';

interface IconProps extends Omit<SVGProps<SVGSVGElement>, 'name'> {
  name: IconName;
  size?: number;
}

const paths: Record<IconName, JSX.Element> = {
  wave: (
    <g>
      <path d="M2 12h2.5l1.6-5 2.2 11 2.3-15 2.2 17L15 4l2 14 2.2-11 1.6 5H22" />
    </g>
  ),
  folder: (
    <g>
      <path d="M3 6.5h5l1.7 2H21l-2 9H5L3 8.5z" />
      <path d="M3 6.5V18" />
    </g>
  ),
  folderNew: (
    <g>
      <path d="M3 6.5h5l1.7 2H21l-2 9H5L3 8.5z" />
      <path d="M12 10v5M9.5 12.5h5" />
    </g>
  ),
  import: (
    <g>
      <path d="M12 3v10" />
      <path d="M8 9l4 4 4-4" />
      <path d="M4 17v3h16v-3" />
    </g>
  ),
  play: <path d="M7 4l13 8-13 8z" />,
  pause: (
    <g>
      <path d="M7 4v16M17 4v16" />
    </g>
  ),
  stop: <rect x="6" y="6" width="12" height="12" />,
  loop: (
    <g>
      <path d="M4 10a6 6 0 0 1 6-6h6l-2-2" />
      <path d="M20 14a6 6 0 0 1-6 6H8l2 2" />
    </g>
  ),
  check: <path d="M5 12l4 4 10-10" />,
  x: (
    <g>
      <path d="M6 6l12 12M18 6l-12 12" />
    </g>
  ),
  alert: (
    <g>
      <path d="M12 3l10 17H2z" />
      <path d="M12 9v5M12 17v.01" />
    </g>
  ),
  refresh: (
    <g>
      <path d="M3 12a9 9 0 0 1 15-6.7L21 8" />
      <path d="M21 3v5h-5" />
      <path d="M21 12a9 9 0 0 1-15 6.7L3 16" />
      <path d="M3 21v-5h5" />
    </g>
  ),
  export: (
    <g>
      <path d="M12 16V4" />
      <path d="M8 8l4-4 4 4" />
      <path d="M4 16v4h16v-4" />
    </g>
  ),
  render: (
    <g>
      <path d="M4 4h16v16H4z" />
      <path d="M4 12h4l2-4 3 8 2-6 2 2h3" />
    </g>
  ),
  close: (
    <g>
      <path d="M6 6l12 12M18 6l-12 12" />
    </g>
  ),
  chevron: <path d="M8 6l6 6-6 6" />,
  gear: (
    <g>
      <circle cx="12" cy="12" r="2.8" />
      <circle cx="12" cy="12" r="6.8" />
      <path d="M12 5.2V2.4M12 21.6v-2.8M5.2 12H2.4M21.6 12h-2.8" />
      <path d="M7.2 7.2l-2-2M18.8 18.8l-2-2M7.2 16.8l-2 2M18.8 5.2l-2 2" />
    </g>
  ),
  dot: <circle cx="12" cy="12" r="4" />,
};

export function Icon({ name, size = 16, ...rest }: IconProps): JSX.Element {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      {...rest}
    >
      {paths[name]}
    </svg>
  );
}
