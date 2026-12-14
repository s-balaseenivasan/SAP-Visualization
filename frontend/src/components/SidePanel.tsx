/**
 * A right-hand panel over the working screen: the archive notices and the
 * row detail.
 *
 * Built on the native modal `<dialog>`, as the Columns drawer is, so the
 * browser supplies what a hand-rolled overlay gets wrong: focus is held
 * inside while it is open, Escape closes it, and the rest of the page is
 * inert to assistive technology. On close, focus returns to whatever opened
 * it - the native element does this for `showModal()`.
 */

import { useEffect, useId, useRef } from 'react';

import { Icon } from './Icons';

interface SidePanelProps {
  open: boolean;
  title: string;
  /** A short line under the title, e.g. a document key. */
  subtitle?: React.ReactNode;
  onClose: () => void;
  children: React.ReactNode;
  /** `wide` for the row detail, which holds a field list and a file table. */
  size?: 'normal' | 'wide';
  className?: string;
  /**
   * Where focus goes when the panel closes. The native element returns
   * focus to whatever was focused when `showModal()` ran, but WebKit does
   * not focus a button on click, so after a mouse click there is nothing
   * to return to and a keyboard user lands on the page body (measured in
   * the WebKit run). Naming the opener makes the return explicit.
   */
  returnFocus?: React.RefObject<HTMLElement | null>;
  /** Controls drawn in the header before Close (e.g. previous / next). */
  headActions?: React.ReactNode;
}

export function SidePanel({
  open,
  title,
  subtitle,
  onClose,
  children,
  size = 'normal',
  className,
  returnFocus,
  headActions,
}: SidePanelProps): React.JSX.Element {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const wasOpen = useRef(false);
  const titleId = useId();

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
    // On the open -> closed transition only, so a first render with the
    // panel closed never steals focus.
    if (!open && wasOpen.current) returnFocus?.current?.focus();
    wasOpen.current = open;
  }, [open, returnFocus]);

  const classes = ['side-panel', size === 'wide' ? 'side-panel--wide' : '', className ?? '']
    .filter(Boolean)
    .join(' ');

  return (
    <dialog
      ref={dialogRef}
      className={classes}
      aria-labelledby={titleId}
      onClose={onClose}
      onClick={(event) => {
        // A click on the backdrop lands on the dialog element itself.
        if (event.target === dialogRef.current) onClose();
      }}
    >
      {open && (
        <div className="side-panel__body">
          <header className="side-panel__head">
            <div className="side-panel__titles">
              <h2 id={titleId}>{title}</h2>
              {subtitle && <p className="side-panel__subtitle">{subtitle}</p>}
            </div>
            {headActions && <div className="side-panel__head-actions">{headActions}</div>}
            <button
              type="button"
              className="side-panel__close"
              aria-label="Close"
              onClick={onClose}
            >
              <Icon name="close" />
            </button>
          </header>
          <div className="side-panel__content">{children}</div>
        </div>
      )}
    </dialog>
  );
}
