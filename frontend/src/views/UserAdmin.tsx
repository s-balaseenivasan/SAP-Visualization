import { useRef, useState, type KeyboardEvent } from 'react';

import type { AdminUser } from '../api/admin';
import { Icon } from '../components/Icons';
import { AdminAuditLog } from './AdminAuditLog';
import { ActivationDialog, CreateUserDrawer, PasswordDialog } from './AdminUserDialogs';
import { AdminUsersTable, type UserRowAction } from './AdminUsersTable';

const TABS = ['users', 'audit'] as const;
type Tab = typeof TABS[number];
type Action = { kind: 'create' } | { kind: UserRowAction; user: AdminUser };

export function UserAdmin({ currentUserId }: { currentUserId: string }): React.JSX.Element {
  const [tab, setTab] = useState<Tab>('users');
  const [action, setAction] = useState<Action | null>(null);
  const [notice, setNotice] = useState('');
  const [revision, setRevision] = useState(0);
  const tabButtons = useRef<Partial<Record<Tab, HTMLButtonElement | null>>>({});

  function navKey(event: KeyboardEvent<HTMLButtonElement>): void {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    event.preventDefault();
    const next = event.key === 'Home' ? 'users'
      : event.key === 'End' ? 'audit' : tab === 'users' ? 'audit' : 'users';
    setTab(next);
    tabButtons.current[next]?.focus();
  }

  function openAction(next: Action): void {
    setNotice('');
    setAction(next);
  }

  function completed(message: string): void {
    setAction(null);
    setNotice(message);
    setRevision((value) => value + 1);
  }

  return (
    <section className="admin-screen" aria-labelledby="admin-title">
      <header className="admin-screen__heading">
        <div className="admin-screen__heading-copy">
          <div className="admin-screen__title">
            <h2 id="admin-title">Users</h2>
            <details className="admin-info" onKeyDown={(event) => {
              if (event.key === 'Escape' && event.currentTarget.open) {
                event.stopPropagation();
                event.currentTarget.open = false;
                event.currentTarget.querySelector('summary')?.focus();
              }
            }}>
              <summary className="admin-icon-button" aria-label="About account access" title="About account access">
                <Icon name="info" />
              </summary>
              <div className="admin-info__content">
                <strong>Account access</strong>
                <p>Active users can view all published data. Administrators can also manage accounts and review the audit log.</p>
              </div>
            </details>
          </div>
          <p>Manage user accounts, access and administrative activity.</p>
        </div>
        <button type="button" className="admin-button admin-button--primary admin-screen__create"
          onClick={() => openAction({ kind: 'create' })}>
          <Icon name="plus" /> Create user
        </button>
      </header>

      <div className="admin-tabs" role="tablist" aria-label="User management">
        {TABS.map((key) => (
          <button key={key} type="button" role="tab" id={'admin-tab-' + key}
            ref={(button) => { tabButtons.current[key] = button; }}
            aria-controls={'admin-panel-' + key} aria-selected={tab === key}
            tabIndex={tab === key ? 0 : -1} onClick={() => setTab(key)} onKeyDown={navKey}>
            <Icon name={key === 'users' ? 'users' : 'clock'} />
            {key === 'users' ? 'Users' : 'Audit Log'}
          </button>
        ))}
      </div>

      <div className="admin-tab-panel" id="admin-panel-users" role="tabpanel" aria-labelledby="admin-tab-users"
        hidden={tab !== 'users'}>
        <AdminUsersTable active={tab === 'users'} revision={revision} currentUserId={currentUserId}
          onAction={(kind, user) => openAction({ kind, user })} />
      </div>
      <div className="admin-tab-panel" id="admin-panel-audit" role="tabpanel" aria-labelledby="admin-tab-audit"
        hidden={tab !== 'audit'}>
        <AdminAuditLog active={tab === 'audit'} revision={revision} />
      </div>

      <div className="admin-notices" aria-live="polite" aria-atomic="true">
        {notice && (
          <div className="admin-toast">
            <Icon name="check" />
            <span>{notice}</span>
            <button type="button" aria-label="Dismiss notification" className="admin-icon-button" onClick={() => setNotice('')}>
              <Icon name="close" />
            </button>
          </div>
        )}
      </div>

      {action?.kind === 'create' && <CreateUserDrawer onClose={() => setAction(null)} onDone={completed} />}
      {action?.kind === 'password' && <PasswordDialog user={action.user} onClose={() => setAction(null)} onDone={completed} />}
      {action?.kind === 'activation' && <ActivationDialog user={action.user} onClose={() => setAction(null)} onDone={completed} />}
    </section>
  );
}

