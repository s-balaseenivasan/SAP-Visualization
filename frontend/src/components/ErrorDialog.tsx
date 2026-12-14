import { useId, useLayoutEffect, useRef, type ReactNode } from 'react';
import { createPortal } from 'react-dom';

import { Icon } from './Icons';

interface ErrorAction {
  label: string;
  onClick: () => void;
}

interface ErrorDialogProps {
  title: string;
  children: ReactNode;
  primary: ErrorAction;
  secondary?: ErrorAction;
  onClose: () => void;
}

export function ErrorDialog({ title, children, primary, secondary, onClose }: ErrorDialogProps): React.JSX.Element {
  const id = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const primaryButton = useRef<HTMLButtonElement>(null);

  useLayoutEffect(() => {
    const host = dialog.current;
    if (!host) return;
    const opener = document.activeElement;
    host.showModal();
    primaryButton.current?.focus();
    return () => {
      host.close();
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
    };
  }, []);

  return createPortal(
    <dialog
      ref={dialog}
      className="error-dialog"
      role="alertdialog"
      aria-labelledby={`${id}-title`}
      aria-describedby={`${id}-message`}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onKeyDown={(event) => {
        if (event.key !== 'Tab') return;
        const first = closeButton.current;
        const last = primaryButton.current;
        const from = event.shiftKey ? first : last;
        const to = event.shiftKey ? last : first;
        if (document.activeElement === from && to) {
          event.preventDefault();
          to.focus();
        }
      }}
    >
      <header className="error-dialog__head">
        <Icon name="alert" />
        <h2 id={`${id}-title`}>{title}</h2>
        <button ref={closeButton} type="button" aria-label="Close" onClick={onClose}>
          <Icon name="close" />
        </button>
      </header>
      <div className="error-dialog__message" id={`${id}-message`}>{children}</div>
      <footer className="error-dialog__foot">
        {secondary && <button type="button" className="btn btn--ghost" onClick={secondary.onClick}>{secondary.label}</button>}
        <button ref={primaryButton} type="button" className="btn btn--primary" onClick={primary.onClick}>{primary.label}</button>
      </footer>
    </dialog>,
    document.body,
  );
}
