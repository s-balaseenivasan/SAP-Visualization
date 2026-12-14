import type { CurrencyTotal, TotalsBasis } from '../../api/types';
import { formatDecimalString, formatInteger, isNegativeAmount } from '../../format';
import { InfoPopover } from '../InfoPopover';

interface FinancialTotalsProps {
  totals: CurrencyTotal[];
  basis: TotalsBasis | null;
  note: string;
  active: string | null;
  onIsolate: (currency: string | null) => void;
  busy: boolean;
}

export function FinancialTotals({
  totals,
  basis,
  note,
  active,
  onIsolate,
  busy,
}: FinancialTotalsProps): React.JSX.Element {
  const isolatable = Boolean(basis?.currency_field);
  return (
    <section
      className={`results__totals totals-strip currency-cards${busy ? ' is-recalculating' : ''}`}
      aria-label="Totals per currency"
    >
      <div className="currency-cards__head">
        {basis?.amount_label ? (
          <span className="currency-cards__basis">{basis.amount_label}</span>
        ) : (
          <span className="currency-cards__title">Totals</span>
        )}
        {note && (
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
            <th role="columnheader" scope="col">
              Currency
            </th>
            <th role="columnheader" scope="col">
              Records
            </th>
            <th role="columnheader" scope="col">
              Amount
            </th>
            {isolatable && (
              <th role="columnheader" scope="col">
                Show
              </th>
            )}
          </tr>
        </thead>
        <tbody role="rowgroup">
          {totals.map((total) => {
            const isActive = active === total.currency;
            const sources = total.source_currencies ?? [];
            const rowIsolatable = isolatable && sources.length === 0;
            return (
              <tr
                key={total.currency}
                role="row"
                className={`currency-card${isActive ? ' is-active' : ''}${
                  rowIsolatable ? ' is-isolatable' : ''
                }`}
                onClick={
                  rowIsolatable && !busy
                    ? () => onIsolate(isActive ? null : total.currency)
                    : undefined
                }
              >
                <td role="cell" className="totals-table__currency">
                  {total.currency}
                </td>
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
      {busy && (
        <span className="totals-strip__busy" role="status" aria-live="polite">
          Updating…
        </span>
      )}
    </section>
  );
}
