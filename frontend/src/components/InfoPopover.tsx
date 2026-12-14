/**
 * An ⓘ button that opens a small, non-modal panel of supporting information.
 *
 * Closed by default; one click opens it; it closes on its Close button, a
 * click outside, or Escape (which returns focus to the button). The panel is
 * absolutely positioned, so opening it never moves the grid underneath, and
 * a long list scrolls inside the panel.
 *
 * `count` is printed ON the button ("7 notices") so that the existence of a
 * limitation is visible without opening anything - only the wording waits
 * for a click.
 */

import { useEffect, useId, useRef, useState } from 'react';

import { Icon } from './Icons';

interface InfoPopoverProps {
  label: string;
  count?: number;
  children: React.ReactNode;
}

export function InfoPopover({ label, count, children }: InfoPopoverProps): React.JSX.Element {
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const rootRef = useRef<HTMLSpanElement | null>(null);
  const buttonRef = useRef<HTMLButtonElement | null>(null);
  const panelRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return undefined;
    panelRef.current?.focus();
    const onKey = (event: KeyboardEvent): void => {
      if (event.key === 'Escape') {
        event.preventDefault();
        setOpen(false);
        buttonRef.current?.focus();
      }
    };
    const onPointer = (event: PointerEvent): void => {
      if (event.target instanceof Node && !rootRef.current?.contains(event.target)) {
        setOpen(false);
      }
    };
    window.addEventListener('keydown', onKey);
    window.addEventListener('pointerdown', onPointer);
    return () => {
      window.removeEventListener('keydown', onKey);
      window.removeEventListener('pointerdown', onPointer);
    };
  }, [open]);

  const counted = count !== undefined && count > 0;

  return (
    <span className="info-pop" ref={rootRef}>
      <button
        ref={buttonRef}
        type="button"
        className={`info-pop__button${counted ? ' info-pop__button--notices' : ''}`}
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={counted ? `${label}: ${count} archive notices` : label}
        title={label}
        onClick={() => setOpen((value) => !value)}
      >
        <Icon name="info" />
        {counted && (
          <span className="info-pop__count" aria-hidden="true">
            {count} {count === 1 ? 'notice' : 'notices'}
          </span>
        )}
      </button>
      {open && (
        <div
          ref={panelRef}
          id={panelId}
          className="info-pop__panel"
          role="dialog"
          aria-label={label}
          tabIndex={-1}
        >
          <div className="info-pop__head">
            <strong>{label}</strong>
            <button
              type="button"
              className="info-pop__close"
              aria-label="Close"
              onClick={() => {
                setOpen(false);
                buttonRef.current?.focus();
              }}
            >
              <Icon name="close" />
            </button>
          </div>
          <div className="info-pop__body">{children}</div>
        </div>
      )}
    </span>
  );
}
