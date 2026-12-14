/**
 * Line icons for the application shell.
 *
 * Inline SVG on purpose: an icon font or a CDN sprite would be an external
 * request the CSP (`default-src 'self'`) refuses, and inline SVG inherits the
 * surrounding text colour through `currentColor`. Every icon is decorative -
 * `aria-hidden` - so the accessible name always comes from visible text or an
 * explicit `aria-label` on the control that holds it.
 */

type IconName =
  | 'home'
  | 'terminal'
  | 'folder'
  | 'chevron-down'
  | 'chevron-right'
  | 'archive'
  | 'users'
  | 'shield'
  | 'upload'
  | 'search'
  | 'play'
  | 'back'
  | 'reset'
  | 'download'
  | 'filter'
  | 'clock'
  | 'info'
  | 'check'
  | 'database'
  | 'calendar'
  | 'building'
  | 'alert'
  | 'layers'
  | 'close'
  | 'ledger'
  | 'plus'
  | 'columns'
  | 'chevron-up'
  | 'menu'
  | 'refresh'
  | 'first'
  | 'sliders'
  | 'copy'
  | 'attachment'
  | 'maximize'
  | 'minimize'
  | 'pencil'
  | 'lock'
  | 'eye'
  | 'eye-off'
  | 'search-off'
  | 'pin'
  | 'keyboard'
  | 'more'
  | 'save';

const PATHS: Record<IconName, React.JSX.Element> = {
  home: <path d="M3 11.5 12 4l9 7.5M5.5 9.8V20h13V9.8M10 20v-5.5h4V20" />,
  terminal: (
    <>
      <path d="M4 7l5 5-5 5" />
      <path d="M12 18h8" />
    </>
  ),
  folder: <path d="M3 7.5A1.5 1.5 0 0 1 4.5 6H9l2 2.2h8.5A1.5 1.5 0 0 1 21 9.7v8.8a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18.5Z" />,
  'chevron-down': <path d="M6 9l6 6 6-6" />,
  'chevron-up': <path d="M6 15l6-6 6 6" />,
  columns: (
    <>
      <rect x="3.5" y="4.5" width="17" height="15" rx="1.5" />
      <path d="M9.5 4.5v15M14.5 4.5v15" />
    </>
  ),
  'chevron-right': <path d="M9 6l6 6-6 6" />,
  archive: (
    <>
      <rect x="3" y="4" width="18" height="5" rx="1.2" />
      <path d="M5 9v10a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V9M10 13h4" />
    </>
  ),
  users: (
    <>
      <circle cx="9" cy="8" r="3.5" />
      <path d="M2.5 19.5c1-3.4 3.6-5.2 6.5-5.2s5.5 1.8 6.5 5.2" />
      <path d="M16 4.8a3.5 3.5 0 0 1 0 6.4M18.5 14.6c1.6.8 2.6 2.4 3 4.9" />
    </>
  ),
  shield: (
    <>
      <path d="M12 3l7.5 3v5.5c0 4.4-3.1 8.1-7.5 9.5-4.4-1.4-7.5-5.1-7.5-9.5V6Z" />
      <path d="M8.8 12l2.2 2.2 4.2-4.4" />
    </>
  ),
  upload: (
    <>
      <path d="M12 15V4M7.5 8.5 12 4l4.5 4.5" />
      <path d="M4 14v4.5A1.5 1.5 0 0 0 5.5 20h13a1.5 1.5 0 0 0 1.5-1.5V14" />
    </>
  ),
  search: (
    <>
      <circle cx="11" cy="11" r="6.5" />
      <path d="M16 16l4.5 4.5" />
    </>
  ),
  play: <path d="M8 5.5v13l10.5-6.5Z" />,
  back: <path d="M15 5l-7 7 7 7" />,
  reset: (
    <>
      <path d="M4.5 12a7.5 7.5 0 1 0 2.2-5.3" />
      <path d="M4 4.5v4h4" />
    </>
  ),
  download: (
    <>
      <path d="M12 4v11M7.5 10.5 12 15l4.5-4.5" />
      <path d="M4 17v1.5A1.5 1.5 0 0 0 5.5 20h13a1.5 1.5 0 0 0 1.5-1.5V17" />
    </>
  ),
  filter: <path d="M4 5h16l-6.2 7.4V19l-3.6-1.8v-4.8Z" />,
  clock: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 7.5V12l3 2" />
    </>
  ),
  info: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 11v5.5M12 7.8v.1" />
    </>
  ),
  check: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M8.3 12.2l2.5 2.5 5-5.2" />
    </>
  ),
  database: (
    <>
      <ellipse cx="12" cy="6" rx="7.5" ry="2.8" />
      <path d="M4.5 6v12c0 1.5 3.4 2.8 7.5 2.8s7.5-1.3 7.5-2.8V6M4.5 12c0 1.5 3.4 2.8 7.5 2.8s7.5-1.3 7.5-2.8" />
    </>
  ),
  calendar: (
    <>
      <rect x="4" y="5.5" width="16" height="14.5" rx="1.8" />
      <path d="M4 10h16M8.5 3.5v4M15.5 3.5v4" />
    </>
  ),
  building: (
    <>
      <path d="M4.5 20.5V5.5l8-2.5v17.5M12.5 8.5h7v12M3 20.5h18" />
      <path d="M7.5 8.5h2M7.5 12h2M7.5 15.5h2M15.5 12h1.5M15.5 15.5h1.5" />
    </>
  ),
  alert: (
    <>
      <path d="M12 4 21 19.5H3Z" />
      <path d="M12 10v4.5M12 17v.1" />
    </>
  ),
  layers: (
    <>
      <path d="M12 4 21 8.5 12 13 3 8.5Z" />
      <path d="M3 12.5 12 17l9-4.5M3 16.5 12 21l9-4.5" />
    </>
  ),
  close: <path d="M6 6l12 12M18 6 6 18" />,
  menu: <path d="M4 6.5h16M4 12h16M4 17.5h16" />,
  refresh: (
    <>
      <path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3" />
      <path d="M20 4.5v4h-4" />
    </>
  ),
  first: <path d="M17 6l-6 6 6 6M7 6v12" />,
  maximize: <path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" />,
  minimize: <path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5" />,
  sliders: <path d="M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4" />,
  attachment: <path d="M16.5 7.5 9.4 14.6a2 2 0 0 0 2.8 2.8l7.1-7.1a4 4 0 0 0-5.7-5.7l-7.4 7.4a6 6 0 0 0 8.5 8.5l6.4-6.4" />,
  copy: (
    <>
      <rect x="8.5" y="8.5" width="11" height="11" rx="1.5" />
      <path d="M15.5 8.5V6a1.5 1.5 0 0 0-1.5-1.5H6A1.5 1.5 0 0 0 4.5 6v8A1.5 1.5 0 0 0 6 15.5h2.5" />
    </>
  ),
  plus: <path d="M12 5v14M5 12h14" />,
  pencil: <path d="M4 20h4L19 9l-4-4L4 16Zm9.5-13.5 4 4" />,
  lock: <><rect x="5" y="11" width="14" height="9" rx="2" /><path d="M8 11V8a4 4 0 1 1 8 0v3m-4 3.5v2" /></>,
  eye: <><path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6S2 12 2 12Z" /><circle cx="12" cy="12" r="2.5" /></>,
  'eye-off': <path d="m3 3 18 18M9.5 6.3A11 11 0 0 1 12 6c6.5 0 10 6 10 6a15 15 0 0 1-3 3.5M6.5 7.5A16 16 0 0 0 2 12s3.5 6 10 6c1.3 0 2.5-.2 3.6-.6" />,
  'search-off': <path d="M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13ZM15.2 15.2 20 20M8 8.5l5 5M13 8.5l-5 5" />,
  ledger: (
    <>
      <rect x="5" y="3.5" width="14" height="17" rx="1.6" />
      <path d="M8.5 8h7M8.5 12h7M8.5 16h4" />
    </>
  ),
  pin: <path d="M9 4.5h6l-1.2 4.8 3.2 2.7v1.5H7V12l3.2-2.7Zm3 9V20" />,
  keyboard: (
    <>
      <rect x="2.5" y="5.5" width="19" height="13" rx="2" />
      <path d="M6 9.5h1M9.5 9.5h1M13 9.5h1M16.5 9.5h1M6 12.5h1M16.5 12.5h1M8.5 15h7" />
    </>
  ),
  more: (
    <>
      <circle cx="12" cy="5.5" r="1.3" />
      <circle cx="12" cy="12" r="1.3" />
      <circle cx="12" cy="18.5" r="1.3" />
    </>
  ),
  save: (
    <>
      <path d="M5 4.5h11.5L19.5 7.5V19a1 1 0 0 1-1 1h-13a1 1 0 0 1-1-1V5.5a1 1 0 0 1 1-1Z" />
      <path d="M8.5 4.5v5h6v-5M8 20v-6h8v6" />
    </>
  ),
};

export function Icon({
  name,
  className,
}: {
  name: IconName;
  className?: string;
}): React.JSX.Element {
  return (
    <svg
      className={className ? `icon ${className}` : 'icon'}
      viewBox="0 0 24 24"
      aria-hidden="true"
      focusable="false"
    >
      {PATHS[name]}
    </svg>
  );
}

export type { IconName };
