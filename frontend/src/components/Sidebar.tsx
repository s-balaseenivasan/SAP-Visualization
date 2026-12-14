/**
 * The navigation sidebar has an expanded menu and an icon-only mode.
 *
 * The transaction menu is grouped by `entry.module` exactly as the server's
 * catalogue states it, and the catalogue is already filtered by the session's
 * grants - so a group appears only if it holds at least one transaction the
 * user may open. The administration links are shown only to `administer`
 * holders; the backend refuses everyone else regardless.
 *
 * Remembered per browser: whether the sidebar is collapsed and which module
 * groups are open. Neither is scope or data - they only fold the menu.
 */

import { useEffect, useMemo, useRef, useState } from 'react';

import type { CatalogueEntry } from '../api/types';
import { Icon, type IconName } from './Icons';

const GROUPS_KEY = 'vayona.sidebar.groups';

const MODULE_ICONS: Record<string, IconName> = {
  Controlling: 'sliders',
  'Profit Center Accounting': 'ledger',
  'Financial Accounting': 'ledger',
  'Materials Management': 'layers',
  Production: 'building',
  'Project System': 'folder',
  'Quality Management': 'shield',
  'Sales and Distribution': 'archive',
};

function readGroups(): string[] {
  try {
    const parsed: unknown = JSON.parse(window.localStorage.getItem(GROUPS_KEY) ?? '[]');
    return Array.isArray(parsed) ? parsed.filter((v): v is string => typeof v === 'string') : [];
  } catch {
    return [];
  }
}

export type SidebarSection =
  | 'landing'
  | 'admin-users'
  | null;

interface SidebarProps {
  collapsed: boolean;
  entries: CatalogueEntry[] | null;
  catalogueError: string | null;
  section: SidebarSection;
  activeKey: string | null;
  isAdmin: boolean;
  onNavigate: (hash: string) => void;
  onOpenTcode: (key: string) => void;
  onExpand: () => void;
}

/**
 * One menu row per T-Code, preserving catalogue order.
 *
 * The catalogue lists one entry per (t_code, company) pair, which is
 * correct - they are different datasets with different row counts and
 * different currencies. The MENU shows each T-Code ONCE (owner,
 * 2026-12-07: "only FBL1N, FBL3N, FBL5N under Financial Accounting"),
 * and the company is chosen on the selection screen, whose company-code
 * criterion already lists every company the user is granted for that
 * T-Code. So the company stays part of the dataset's identity - it is
 * picked explicitly before Execute and named in the screen subtitle - it
 * just no longer multiplies the menu.
 *
 * A development fixture is not a company of the transaction: when a real
 * dataset exists for the T-Code the fixture is left out of the row, as
 * the selection screen's company list already does. A T-Code catalogued
 * ONLY as a fixture still gets its row.
 */
interface TcodeRow {
  tCode: string;
  title: string;
  /** The datasets this row stands for; the first is opened on click. */
  datasets: CatalogueEntry[];
}

function byTcode(list: CatalogueEntry[]): TcodeRow[] {
  const groups = new Map<string, CatalogueEntry[]>();
  for (const entry of list) {
    groups.set(entry.t_code, [...(groups.get(entry.t_code) ?? []), entry]);
  }
  const rows: TcodeRow[] = [];
  for (const [tCode, all] of groups) {
    const real = all.filter((entry) => entry.execution_class !== 'SYNTHETIC_FIXTURE');
    const datasets = real.length > 0 ? real : all;
    const first = datasets[0];
    if (first) rows.push({ tCode, title: first.title, datasets });
  }
  return rows;
}

export function Sidebar({
  collapsed,
  entries,
  catalogueError,
  section,
  activeKey,
  isAdmin,
  onNavigate,
  onOpenTcode,
  onExpand,
}: SidebarProps): React.JSX.Element {
  const navRef = useRef<HTMLElement | null>(null);
  const [openGroups, setOpenGroups] = useState<string[]>(readGroups);

  const menu = useMemo(() => {
    const groups = new Map<string, CatalogueEntry[]>();
    for (const entry of entries ?? []) {
      groups.set(entry.module, [...(groups.get(entry.module) ?? []), entry]);
    }
    return [...groups.entries()]
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([module, list]) => [module, byTcode(list)] as const);
  }, [entries]);

  // The T-Code on screen, whichever company (or fixture) of it is open.
  const activeTcode = useMemo(
    () => (entries ?? []).find((entry) => entry.key === activeKey)?.t_code,
    [entries, activeKey],
  );

  // The group holding the transaction on screen opens by itself, so the
  // highlighted item is never folded out of sight.
  const activeModule = useMemo(
    () => (entries ?? []).find((entry) => entry.key === activeKey)?.module,
    [entries, activeKey],
  );
  useEffect(() => {
    if (activeModule && !openGroups.includes(activeModule)) {
      setOpenGroups((groups) => [...groups, activeModule]);
    }
    // Only a change of ACTIVE module re-opens a group; closing it by hand
    // while it is active must stick until the user navigates away.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeModule]);

  useEffect(() => {
    if (collapsed || !activeKey) return;
    const current = navRef.current?.querySelector<HTMLElement>('[aria-current="page"]');
    current?.scrollIntoView({ block: 'nearest' });
  }, [activeKey, collapsed, openGroups]);

  useEffect(() => {
    try {
      window.localStorage.setItem(GROUPS_KEY, JSON.stringify(openGroups));
    } catch {
      // Storage disabled: the menu still works, it just forgets.
    }
  }, [openGroups]);

  function toggleGroup(module: string): void {
    if (collapsed) {
      // An icon-only group has nowhere to unfold: widen the sidebar instead.
      onExpand();
      if (!openGroups.includes(module)) setOpenGroups([...openGroups, module]);
      return;
    }
    setOpenGroups(
      openGroups.includes(module)
        ? openGroups.filter((name) => name !== module)
        : [...openGroups, module],
    );
  }

  function link(hash: string, name: SidebarSection, icon: IconName, label: string): React.JSX.Element {
    return (
      <a
        className="sidebar__link"
        aria-current={section === name ? 'page' : undefined}
        href={hash}
        title={collapsed ? label : undefined}
        onClick={(event) => {
          event.preventDefault();
          onNavigate(hash);
        }}
      >
        <Icon name={icon} />
        <span className="sidebar__label">{label}</span>
      </a>
    );
  }

  return (
    <aside id="app-sidebar" className="sidebar" data-collapsed={collapsed || undefined}>
      <nav ref={navRef} className="sidebar__nav" aria-label="Main">
        {link('#/', 'landing', 'home', 'Home')}

        <p className="sidebar__heading">Transactions</p>
        {entries === null && !catalogueError && <p className="sidebar__note">Loading…</p>}
        {catalogueError && <p className="sidebar__note">Menu unavailable</p>}
        {entries !== null && entries.length === 0 && (
          <p className="sidebar__note">No transactions granted</p>
        )}
        <ul className="sidebar__tree">
          {menu.map(([module, rows]) => {
            const label = module === 'Production' ? 'Production Planning' : module;
            const open = openGroups.includes(module) && !collapsed;
            const id = `sidebar-group-${module.replace(/\W+/g, '-').toLowerCase()}`;
            const holdsActive = module === activeModule;
            return (
              <li key={module}>
                <button
                  type="button"
                  className="sidebar__link sidebar__group"
                  aria-expanded={open}
                  // Only while the list is rendered: a collapsed group has no
                  // element with this id (frontend audit F13).
                  aria-controls={open ? id : undefined}
                  data-active={holdsActive || undefined}
                  title={collapsed ? `${label} (${rows.length})` : undefined}
                  onClick={() => toggleGroup(module)}
                >
                  <Icon name={MODULE_ICONS[module] ?? 'folder'} />
                  <span className="sidebar__label">{label}</span>
                  <span className="sidebar__count" aria-hidden="true">
                    {rows.length}
                  </span>
                  <Icon name={open ? 'chevron-down' : 'chevron-right'} className="sidebar__chevron" />
                </button>
                {open && (
                  <ul id={id} className="sidebar__items">
                    {rows.map(({ tCode, title, datasets }) => {
                      const [first] = datasets;
                      if (first === undefined) return null;
                      const companies = datasets.map((entry) => entry.company_code);
                      const active = tCode === activeTcode;
                      // Opening a T-Code that is already on screen keeps the
                      // company the user picked; otherwise the first one.
                      const target = active && activeKey ? activeKey : first.key;
                      // The company that will open, plus how many more the
                      // selection screen offers: "6400 +1".
                      const opens = (active ? (entries ?? []).find((e) => e.key === activeKey) : first)
                        ?.company_code ?? first.company_code;
                      const companyText =
                        companies.length === 1 ? opens : `${opens} +${companies.length - 1}`;
                      const companyName =
                        companies.length === 1
                          ? `company ${companies[0]}`
                          : `companies ${companies.join(', ')} - choose on the selection screen`;
                      return (
                        <li key={tCode}>
                          <a
                            className="sidebar__tcode"
                            href={`#/tcode/${encodeURIComponent(target)}`}
                            aria-current={active ? 'page' : undefined}
                            aria-label={`${tCode} ${title} - ${companyName}`}
                            title={`${title} - ${companyName}`}
                            onClick={(event) => {
                              event.preventDefault();
                              onOpenTcode(target);
                            }}
                          >
                            <span className="sidebar__tcode-code">{tCode}</span>
                            <span className="sidebar__tcode-title">{title}</span>
                            <span className="sidebar__tcode-company">{companyText}</span>
                          </a>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </li>
            );
          })}
        </ul>

        {isAdmin && (
          <>
            <p className="sidebar__heading">Administration</p>
            {link('#/admin/users', 'admin-users', 'users', 'Users')}
          </>
        )}
      </nav>
    </aside>
  );
}
