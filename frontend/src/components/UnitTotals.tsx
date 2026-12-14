/**
 * Per-UNIT quantity totals, for a quantity report (ZFI114, stock transfers).
 *
 * The quantity counterpart of `CurrencyCards`, under the same rule: a total
 * never crosses its basis. 10 KG and 10 EA are not 20 of anything, so there
 * is no element here that could hold a figure across units.
 *
 * WHY A DISCLOSURE AND NOT A STRIP
 * --------------------------------
 * A currency report has one to a few currencies and one amount each; a
 * stock transfer selection can hold ~20 units with THREE quantities each
 * (challan, goods issued, goods received). That does not fit the one-line
 * context strip, so the strip carries a button and the table opens beneath.
 *
 * "UNIT NOT STATED"
 * -----------------
 * Rows whose source carried no unit are a group of their own, named as
 * such and listed last. Folding them into any unit would invent one; leaving
 * them out would make the totals disagree with the grid (I8).
 */

import { useEffect, useId, useRef, useState } from 'react';

import type { QuantityBasis, UnitTotal } from '../api/types';
import { formatInteger, formatQuantityString, isNegativeAmount } from '../format';

interface UnitTotalsProps {
  totals: UnitTotal[];
  basis: QuantityBasis | null;
  note: string;
}

export const UNIT_NOT_STATED = 'Unit not stated';

export function UnitTotals({ totals, basis, note }: UnitTotalsProps): React.JSX.Element {
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const rootRef = useRef<HTMLElement | null>(null);
  const quantities = basis?.quantities ?? [];
  const units = totals.length;

  useEffect(() => {
    if (!open) return undefined;
    const onPointer = (event: PointerEvent): void => {
      if (!(event.target instanceof Node) || !rootRef.current?.contains(event.target)) setOpen(false);
    };
    window.addEventListener('pointerdown', onPointer);
    return () => window.removeEventListener('pointerdown', onPointer);
  }, [open]);

  return (
    <section
      ref={rootRef}
      className="results__totals unit-totals"
      aria-label="Quantity totals per unit"
      onKeyDown={(event) => {
        if (event.key === 'Escape' && open) {
          event.stopPropagation();
          setOpen(false);
        }
      }}
    >
      <button
        type="button"
        className="unit-totals__toggle"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((value) => !value)}
      >
        Quantity totals
        <span className="unit-totals__count">
          {' · '}
          {units} {units === 1 ? 'unit' : 'units'}
        </span>
      </button>
      {open && (
        <div id={panelId} className="unit-totals__panel">
          {note && <p className="unit-totals__note">{note}</p>}
          <table className="totals-table unit-totals__table">
            <caption className="visually-hidden">
              Quantity totals per unit of measure over the whole selection
            </caption>
            <thead>
              <tr>
                <th scope="col">{basis?.unit_label ?? 'Unit'}</th>
                <th scope="col" className="numeric">
                  Records
                </th>
                {quantities.map((q) => (
                  <th key={q.field} scope="col" className="numeric">
                    {q.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {totals.map((total) => (
                <tr key={total.unit ?? '\u0000none'} className={total.unit === null ? 'unit-totals__none' : undefined}>
                  <th scope="row">{total.unit ?? UNIT_NOT_STATED}</th>
                  <td className="numeric">{formatInteger(total.row_count)}</td>
                  {quantities.map((q) => {
                    const value = total.quantities[q.field] ?? null;
                    return (
                      <td
                        key={q.field}
                        className={isNegativeAmount(value) ? 'numeric numeric--negative' : 'numeric'}
                      >
                        {formatQuantityString(value)}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
