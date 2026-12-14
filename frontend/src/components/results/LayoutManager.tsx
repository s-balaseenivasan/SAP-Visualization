import { useEffect, useRef } from 'react';

import type { Density, PinCount } from '../../results/columnLayout';
import { Icon } from '../Icons';

const PIN_CHOICES: ReadonlyArray<[0 | PinCount, string]> = [
  [0, 'None'],
  [1, 'First column'],
  [2, 'First two columns'],
];

const DENSITY_CHOICES: ReadonlyArray<[Density, string]> = [
  ['compact', 'Compact'],
  ['standard', 'Standard'],
  ['comfortable', 'Comfortable'],
];

export function useMenuPopup(open: boolean, onOpenChange: (open: boolean) => void) {
  const rootRef = useRef<HTMLDivElement | null>(null);
  const buttonRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    if (!open) return undefined;
    rootRef.current?.querySelector<HTMLButtonElement>('[role^="menuitem"]')?.focus();
    const onKey = (event: KeyboardEvent): void => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onOpenChange(false);
        buttonRef.current?.focus();
      }
    };
    const onPointer = (event: PointerEvent): void => {
      if (event.target instanceof Node && !rootRef.current?.contains(event.target)) {
        onOpenChange(false);
      }
    };
    window.addEventListener('keydown', onKey);
    window.addEventListener('pointerdown', onPointer);
    return () => {
      window.removeEventListener('keydown', onKey);
      window.removeEventListener('pointerdown', onPointer);
    };
  }, [open, onOpenChange]);

  function menuKeys(event: React.KeyboardEvent<HTMLDivElement>): void {
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
    event.preventDefault();
    const items = [
      ...(rootRef.current?.querySelectorAll<HTMLButtonElement>(
        '[role^="menuitem"]:not(:disabled)',
      ) ?? []),
    ];
    const index = items.indexOf(document.activeElement as HTMLButtonElement);
    const step = event.key === 'ArrowDown' ? 1 : -1;
    items[(index + step + items.length) % items.length]?.focus();
  }

  return { rootRef, buttonRef, menuKeys };
}

interface LayoutManagerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  pinned: 0 | PinCount;
  density: Density;
  sorted: boolean;
  hasSavedSnapshot: boolean;
  onFit: () => void;
  onPin: (pinned: 0 | PinCount) => void;
  onDensity: (density: Density) => void;
  onClearSort: () => void;
  onSaveSnapshot: () => void;
  onLoadSnapshot: () => void;
  onReset: () => void;
}

export function LayoutManager({
  open,
  onOpenChange,
  pinned,
  density,
  sorted,
  hasSavedSnapshot,
  onFit,
  onPin,
  onDensity,
  onClearSort,
  onSaveSnapshot,
  onLoadSnapshot,
  onReset,
}: LayoutManagerProps): React.JSX.Element {
  const { rootRef, buttonRef, menuKeys } = useMenuPopup(open, onOpenChange);

  function act(action: () => void): void {
    action();
    onOpenChange(false);
    buttonRef.current?.focus();
  }

  return (
    <div className="layout-menu" ref={rootRef}>
      <button
        ref={buttonRef}
        type="button"
        className="grid-toolbar__btn"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => onOpenChange(!open)}
      >
        <Icon name="sliders" /> Layout <Icon name="chevron-down" className="grid-toolbar__caret" />
      </button>
      {open && (
        <div className="menu layout-menu__list" role="menu" aria-label="Layout" onKeyDown={menuKeys}>
          <button type="button" role="menuitem" className="menu__item" onClick={() => act(onFit)}>
            Fit column widths to content
          </button>
          <div role="group" aria-labelledby="layout-menu-pin" className="menu__group">
            <span id="layout-menu-pin" className="menu__group-label">
              Keep in view when scrolling sideways
            </span>
            {PIN_CHOICES.map(([value, label]) => (
              <button
                key={value}
                type="button"
                role="menuitemradio"
                aria-checked={pinned === value}
                className="menu__item"
                onClick={() => act(() => onPin(value))}
              >
                <span className="menu__check" aria-hidden="true">
                  {pinned === value ? '✓' : ''}
                </span>
                {label}
              </button>
            ))}
          </div>
          <div role="group" aria-labelledby="layout-menu-density" className="menu__group">
            <span id="layout-menu-density" className="menu__group-label">
              Row density
            </span>
            {DENSITY_CHOICES.map(([value, label]) => (
              <button
                key={value}
                type="button"
                role="menuitemradio"
                aria-checked={density === value}
                className="menu__item"
                onClick={() => act(() => onDensity(value))}
              >
                <span className="menu__check" aria-hidden="true">
                  {density === value ? '✓' : ''}
                </span>
                {label}
              </button>
            ))}
          </div>
          <button
            type="button"
            role="menuitem"
            className="menu__item"
            disabled={!sorted}
            onClick={() => act(onClearSort)}
          >
            Clear sorting
          </button>
          <div className="menu__group">
            <span className="menu__group-label">Personalization</span>
            <button
              type="button"
              role="menuitem"
              className="menu__item"
              onClick={() => act(onSaveSnapshot)}
            >
              Save current layout
            </button>
            <button
              type="button"
              role="menuitem"
              className="menu__item"
              disabled={!hasSavedSnapshot}
              onClick={() => act(onLoadSnapshot)}
            >
              Load saved layout
            </button>
            <button
              type="button"
              role="menuitem"
              className="menu__item"
              onClick={() => act(onReset)}
            >
              Reset layout to default
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
