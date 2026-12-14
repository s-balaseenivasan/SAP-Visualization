import { useEffect, useId, useRef, useState, type ReactNode } from 'react';

import { Icon } from './Icons';

interface AdminPanelProps {
  title: string;
  onClose: () => void;
  variant?: 'drawer' | 'dialog';
  busy?: boolean;
  discardPrompt?: string | null;
  children: (requestClose: () => void) => ReactNode;
}

export function AdminPanel({
  title, onClose, variant = 'dialog', busy = false, discardPrompt, children,
}: AdminPanelProps): React.JSX.Element {
  const ref = useRef<HTMLDialogElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const keepButton = useRef<HTMLButtonElement>(null);
  const timer = useRef<number | undefined>(undefined);
  const titleId = useId();
  const [discard, setDiscard] = useState(false);
  const [closing, setClosing] = useState(false);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    dialog.showModal();
    dialog.querySelector<HTMLElement>('[data-autofocus]')?.focus();
    return () => {
      window.clearTimeout(timer.current);
      dialog.close();
      if (opener?.isConnected) opener.focus();
    };
  }, []);

  useEffect(() => {
    if (!discardPrompt) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [discardPrompt]);

  useEffect(() => {
    if (discard) keepButton.current?.focus();
  }, [discard]);

  function close(): void {
    if (busy || closing) return;
    if (variant === 'dialog' || window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      onClose();
      return;
    }
    setClosing(true);
    timer.current = window.setTimeout(onClose, 160);
  }

  function keepEditing(): void {
    setDiscard(false);
    closeButton.current?.focus();
  }

  function requestClose(): void {
    if (busy || closing) return;
    if (discard) keepEditing();
    else if (discardPrompt) setDiscard(true);
    else close();
  }

  return (
    <dialog
      ref={ref}
      className={'account-modal account-modal--' + variant}
      data-closing={closing || undefined}
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        requestClose();
      }}
    >
      <header className="account-modal__header">
        <h3 id={titleId}>{discard ? 'Discard changes?' : title}</h3>
        <button
          ref={closeButton}
          type="button"
          className="admin-icon-button"
          aria-label="Close"
          disabled={busy || closing}
          onClick={requestClose}
        >
          <Icon name="close" />
        </button>
      </header>
      <div className="account-modal__body" hidden={discard}>
        {children(requestClose)}
      </div>
      {discard && (
        <>
          <p className="account-modal__body">{discardPrompt}</p>
          <footer className="account-form__actions">
            <button ref={keepButton} type="button" className="admin-button" onClick={keepEditing}>
              Keep editing
            </button>
            <button type="button" className="admin-button admin-button--danger" onClick={close}>
              Discard changes
            </button>
          </footer>
        </>
      )}
    </dialog>
  );
}

