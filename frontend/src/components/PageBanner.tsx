/**
 * The header of a working screen: one breadcrumb line, then the title row -
 * "Business Title (TCODE) ⓘ" on the left, the screen's actions on the right -
 * then, optionally, one line of detail (the criteria a result ran with).
 *
 * Redesign 2026-12-06: the header is two to three short lines and no card.
 * Supporting detail moves behind the ⓘ button (`InfoPopover`), but two kinds
 * of information are NEVER moved there:
 *   - `flags`: always-visible markers, e.g. "Synthetic development data";
 *   - the NUMBER of archive notices, printed on the ⓘ button itself, so the
 *     existence of a limitation is visible without a click.
 *
 * The heading is a real `<h2>`. `actions` render inside a `role="toolbar"`
 * named by `actionsLabel`.
 */

import { InfoPopover } from './InfoPopover';

interface Crumb {
  label: string;
  onClick?: () => void;
}

interface PageBannerProps {
  crumbs: Crumb[];
  title: string;
  /** Shown in brackets after the title: "Vendor Line Items (FBL1N)". */
  code?: string;
  /** A short line under the title when there is no `detail`. */
  subtitle?: string;
  actions?: React.ReactNode;
  actionsLabel?: string;
  /** A second line under the title, e.g. the criteria a result ran with. */
  detail?: React.ReactNode;
  /** Markers that must stay on screen (never behind a click). */
  flags?: React.ReactNode;
  /** Supporting information behind the ⓘ button. */
  info?: React.ReactNode;
  /** How many notices `info` holds, printed on the button. */
  infoCount?: number;
  infoLabel?: string;
}

export function PageBanner({
  crumbs,
  title,
  code,
  subtitle,
  actions,
  actionsLabel = 'Screen actions',
  detail,
  flags,
  info,
  infoCount,
  infoLabel,
}: PageBannerProps): React.JSX.Element {
  return (
    <div className="page-head">
      <nav className="breadcrumb" aria-label="Breadcrumb">
        <ol>
          {crumbs.map((crumb, index) => {
            const last = index === crumbs.length - 1;
            return (
              <li key={`${crumb.label}-${index}`}>
                {crumb.onClick && !last ? (
                  <a
                    href="#/"
                    onClick={(event) => {
                      event.preventDefault();
                      crumb.onClick?.();
                    }}
                  >
                    {crumb.label}
                  </a>
                ) : (
                  <span aria-current={last ? 'page' : undefined}>{crumb.label}</span>
                )}
              </li>
            );
          })}
        </ol>
      </nav>
      <div className="page-head__row">
        <div className="page-head__title">
          <h2>
            {title}
            {code && <span className="page-head__code"> ({code})</span>}
          </h2>
          {info && (
            <InfoPopover
              label={infoLabel ?? `About ${title}`}
              {...(infoCount !== undefined ? { count: infoCount } : {})}
            >
              {info}
            </InfoPopover>
          )}
          {flags}
        </div>
        {actions && (
          <div className="page-head__actions" role="toolbar" aria-label={actionsLabel}>
            {actions}
          </div>
        )}
      </div>
      {detail ?? (subtitle ? <p className="page-head__subtitle">{subtitle}</p> : null)}
    </div>
  );
}
