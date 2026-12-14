/**
 * The header's T-Code field: type a code, pick from the AUTHORISED catalogue,
 * press Enter.
 *
 * It follows the WAI-ARIA combobox pattern (input + listbox, focus stays in
 * the input, the highlighted option is announced through
 * `aria-activedescendant`). Every suggestion comes from `GET /catalogue`,
 * which the server has already filtered by the session's grants, so the list
 * can never name a transaction the user may not open - and typing a code that
 * is not in it is refused here and again by the server.
 *
 * Ctrl+K focuses the field from anywhere, the SAP command-field habit.
 */

import { useEffect, useId, useMemo, useRef, useState } from 'react';

import type { CatalogueEntry } from '../api/types';
import { Icon } from './Icons';

interface TcodeFieldProps {
  entries: CatalogueEntry[] | null;
  /** The transaction on screen, shown as the placeholder. */
  current: CatalogueEntry | undefined;
  onOpen: (key: string) => void;
}

const MAX_SUGGESTIONS = 8;

export function TcodeField({ entries, current, onOpen }: TcodeFieldProps): React.JSX.Element {
  const [text, setText] = useState('');
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const listId = useId();

  const suggestions = useMemo((): CatalogueEntry[] => {
    const wanted = text.trim().toUpperCase();
    if (!wanted) return [];
    const all = entries ?? [];
    // Codes that START with the typed text first, then title matches: a
    // user typing "FBL" means a code, one typing "vendor" means a title.
    const byCode = all.filter((entry) => entry.t_code.toUpperCase().startsWith(wanted));
    const byTitle = all.filter(
      (entry) =>
        !byCode.includes(entry) &&
        (entry.title.toUpperCase().includes(wanted) || entry.key.toUpperCase().includes(wanted)),
    );
    return [...byCode, ...byTitle].slice(0, MAX_SUGGESTIONS);
  }, [entries, text]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent): void => {
      if ((event.ctrlKey || event.metaKey) && !event.shiftKey && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        inputRef.current?.focus();
        inputRef.current?.select();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const expanded = open && suggestions.length > 0;
  const optionId = (index: number): string => `${listId}-option-${index}`;

  function choose(entry: CatalogueEntry): void {
    setText('');
    setOpen(false);
    setError(null);
    onOpen(entry.key);
  }

  function submit(): void {
    const typed = text.trim();
    if (!typed) return;
    if (expanded) {
      const highlighted = suggestions[active];
      if (highlighted) {
        choose(highlighted);
        return;
      }
    }
    const wanted = typed.toUpperCase();
    const match = (entries ?? []).find(
      (entry) => entry.t_code.toUpperCase() === wanted || entry.key.toUpperCase() === wanted,
    );
    if (!match) {
      setError(`No authorised transaction "${wanted}"`);
      setOpen(false);
      return;
    }
    choose(match);
  }

  return (
    <form
      className="topbar__command"
      role="search"
      aria-label="Open a transaction"
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
    >
      <Icon name="terminal" className="topbar__command-icon" />
      <input
        ref={inputRef}
        id="topbar-tcode"
        type="text"
        role="combobox"
        autoComplete="off"
        spellCheck={false}
        aria-label="Transaction code"
        aria-autocomplete="list"
        aria-expanded={expanded}
        aria-controls={listId}
        aria-activedescendant={expanded ? optionId(active) : undefined}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${listId}-error` : undefined}
        title={error ?? 'Enter a T-Code and press Enter (Ctrl+K)'}
        placeholder={current ? current.t_code : 'T-Code'}
        value={text}
        onChange={(event) => {
          setText(event.target.value);
          setActive(0);
          setOpen(true);
          setError(null);
        }}
        onBlur={() => setOpen(false)}
        onKeyDown={(event) => {
          if (event.key === 'ArrowDown') {
            event.preventDefault();
            setOpen(true);
            setActive((index) => (suggestions.length ? (index + 1) % suggestions.length : 0));
          } else if (event.key === 'ArrowUp') {
            event.preventDefault();
            setOpen(true);
            setActive((index) =>
              suggestions.length ? (index - 1 + suggestions.length) % suggestions.length : 0,
            );
          } else if (event.key === 'Escape') {
            if (expanded) {
              event.preventDefault();
              setOpen(false);
            } else if (text) {
              event.preventDefault();
              setText('');
              setError(null);
            }
          }
        }}
      />
      {/* The shortcut, shown while the field is idle. Hidden from assistive
          technology: the input's own title already names it, and a "Ctrl K"
          read out between the field and its button is noise. */}
      {!text && (
        <kbd className="topbar__command-key" aria-hidden="true">
          Ctrl + K
        </kbd>
      )}
      <button type="submit" className="topbar__command-go" aria-label="Execute T-Code" title="Execute T-Code">
        <Icon name="play" />
      </button>
      <ul
        id={listId}
        role="listbox"
        aria-label="Matching transactions"
        className="tcode-suggest"
        hidden={!expanded}
      >
        {suggestions.map((entry, index) => (
          <li
            key={entry.key}
            id={optionId(index)}
            role="option"
            aria-selected={index === active}
            className="tcode-suggest__option"
            // mousedown, not click: a click fires after the input's blur has
            // already closed the list.
            onMouseDown={(event) => {
              event.preventDefault();
              choose(entry);
            }}
            onMouseEnter={() => setActive(index)}
          >
            <span className="tcode-suggest__code">{entry.t_code}</span>
            <span className="tcode-suggest__title">{entry.title}</span>
            <span className="tcode-suggest__company">{entry.company_code}</span>
          </li>
        ))}
      </ul>
      {error && (
        <span className="topbar__command-error" id={`${listId}-error`} role="alert">
          {error}
        </span>
      )}
    </form>
  );
}
