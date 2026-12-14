/**
 * Per-currency totals: one compact strip, one entry per currency.
 *
 * Owner brief 2026-12-07 (§8): no large KPI card per currency. The
 * entries sit in one line beside the selection summary, and the
 * aggregation note moves behind an ⓘ popover.
 *
 * WHAT A CARD NEVER SAYS
 * ----------------------
 * - No cross-currency figure. There is no element here that could hold one.
 * - No business label for the sign. "Net payable" / "net credit" would give
 *   the sign of a total a meaning nobody has verified for this archive; a
 *   negative amount is shown as negative, in the danger colour, and that is
 *   all.
 * - No basis left implicit (R-68). The card header names the amount the
 *   server summed - "Amount in Company Currency" - from the server's own
 *   descriptor, because this report family sums different amounts per
 *   dataset.
 *
 * ISOLATING A CURRENCY IS THE ORDINARY COLUMN FILTER
 * --------------------------------------------------
 * Choosing a card sets `=CODE` on the column the server named as the totals'
 * currency column. So the grid, the totals and the export are narrowed by
 * the one path that already keeps them identical (I8), and the filter shows
 * up as a chip like any other. Where the server names no filterable column
 * the cards are display-only.
 *
 * WHY THE TABLE CARRIES EXPLICIT ROLES
 * ------------------------------------
 * The markup stays a real table - currency, records, amount, in that order,
 * which the §9 acceptance pins parse - but CSS lays its rows out as cards.
 * Changing `display` on table elements can drop their table semantics in
 * some engines, so the roles are stated rather than inherited.
 */

import type { CurrencyTotal, TotalsBasis } from '../api/types';
import { formatDecimalString, formatInteger, isNegativeAmount } from '../format';
import { InfoPopover } from './InfoPopover';

interface CurrencyCardsProps {
  totals: CurrencyTotal[];
  basis: TotalsBasis | null;
  note: string;
  /** The currency the grid is isolated to, or null. */
  active: string | null;
  onIsolate: (currency: string | null) => void;
  busy: boolean;
}

export function CurrencyCards({
  totals,
  basis,
  note,
  active,
  onIsolate,
  busy,
}: CurrencyCardsProps): React.JSX.Element {
  const isolatable = Boolean(basis?.currency_field);
  return (
    <section className="results__totals totals-strip currency-cards" aria-label="Totals per currency">
      <div className="currency-cards__head">
        <span className="currency-cards__title">Totals</span>
        {basis?.amount_label && (
          <span className="currency-cards__basis">{basis.amount_label}</span>
        )}
        {note && (
          // The explanation sits behind ⓘ rather than taking a line of the
          // workspace (owner brief 2026-12-07, §8); it is never dropped.
          <InfoPopover label="About these totals">
            <p className="currency-cards__note">{note}</p>
          </InfoPopover>
        )}
        {active && (
          <button
            type="button"
            className="link-btn currency-cards__all"
            disabled={busy}
            onClick={() => onIsolate(null)}
          >
            Show all currencies
          </button>
        )}
      </div>
      <table role="table" className="totals-table currency-cards__table">
        <caption className="visually-hidden">
          Totals per currency over the whole selection
          {basis?.amount_label ? `, summing ${basis.amount_label}` : ''}
        </caption>
        <thead className="visually-hidden" role="rowgroup">
          <tr role="row">
            <th role="columnheader" scope="col">Currency</th>
            <th role="columnheader" scope="col">Records</th>
            <th role="columnheader" scope="col">Amount</th>
            {isolatable && <th role="columnheader" scope="col">Show</th>}
          </tr>
        </thead>
        <tbody role="rowgroup">
          {totals.map((total) => {
            const isActive = active === total.currency;
            // A total re-keyed to its reporting code (Q19: RMB shown as CNY)
            // cannot be isolated: `=CNY` on a column holding RMB matches
            // nothing, so offering it would empty the grid.
            const sources = total.source_currencies ?? [];
            const rowIsolatable = isolatable && sources.length === 0;
            return (
              <tr
                key={total.currency}
                role="row"
                className={`currency-card${isActive ? ' is-active' : ''}${
                  rowIsolatable ? ' is-isolatable' : ''
                }`}
                // A mouse convenience only: the keyboard route is the
                // button in the last cell, which carries the state.
                onClick={
                  rowIsolatable && !busy ? () => onIsolate(isActive ? null : total.currency) : undefined
                }
              >
                <td role="cell" className="totals-table__currency">
                  {total.currency}
                </td>
                {/* The cell's TEXT is the count alone: the §9 acceptance pin
                    parses it as a number. The unit is drawn by CSS. */}
                <td
                  role="cell"
                  className="numeric totals-table__count"
                  data-unit={total.row_count === 1 ? 'record' : 'records'}
                >
                  {formatInteger(total.row_count)}
                </td>
                <td
                  role="cell"
                  className={
                    isNegativeAmount(total.total)
                      ? 'numeric numeric--negative totals-table__amount'
                      : 'numeric totals-table__amount'
                  }
                >
                  {formatDecimalString(total.total)}
                </td>
                {isolatable && sources.length > 0 && (
                  <td role="cell" className="currency-card__action">
                    <span
                      className="currency-card__source"
                      title={`Reported as ${total.currency} (Q19). The rows carry the currency code as delivered: ${sources.join(', ')}. No amount is converted.`}
                    >
                      Reported from {sources.join(', ')}
                    </span>
                  </td>
                )}
                {rowIsolatable && (
                  <td role="cell" className="currency-card__action">
                    <button
                      type="button"
                      className="currency-card__toggle"
                      aria-pressed={isActive}
                      disabled={busy}
                      aria-label={
                        isActive
                          ? `Showing only ${total.currency} records; show all currencies`
                          : `Show only ${total.currency} records`
                      }
                      onClick={(event) => {
                        event.stopPropagation();
                        onIsolate(isActive ? null : total.currency);
                      }}
                    >
                      {isActive ? 'Showing only' : 'Show only'}
                    </button>
                  </td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}
