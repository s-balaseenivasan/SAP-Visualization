import type {
  CurrencyTotal,
  ExecuteCriteria,
  QuantityBasis,
  SelectionMode,
  TotalsBasis,
  UnitTotal,
} from '../../api/types';
import { formatInteger } from '../../format';
import { describeCriteria } from '../../results/formatting';
import { Icon } from '../Icons';
import { UnitTotals } from '../UnitTotals';
import { FinancialTotals } from './FinancialTotals';

interface TransactionSummaryProps {
  tcode: string;
  criteria: ExecuteCriteria;
  modes: SelectionMode[];
  totals: CurrencyTotal[];
  totalsBasis: TotalsBasis | null;
  totalsByUnit: UnitTotal[];
  quantityBasis: QuantityBasis | null;
  totalsNote: string;
  totalRecords: number | null;
  hasGridFilters: boolean;
  isolatedCurrency: string | null;
  onIsolateCurrency: (currency: string | null) => void;
  onEditSelection: () => void;
  busy: boolean;
}

export function TransactionSummary({
  tcode,
  criteria,
  modes,
  totals,
  totalsBasis,
  totalsByUnit,
  quantityBasis,
  totalsNote,
  totalRecords,
  hasGridFilters,
  isolatedCurrency,
  onIsolateCurrency,
  onEditSelection,
  busy,
}: TransactionSummaryProps): React.JSX.Element {
  const criteriaText = describeCriteria(criteria, modes, tcode) || 'All records in scope';
  const scopeLabel = hasGridFilters ? 'Filtered scope' : 'All records in scope';

  return (
    <div className="results__context summary-strip" role="region" aria-label="Record summary and totals">
      <button
        type="button"
        className="selection-chip toolbar__criteria"
        title="Change the selection criteria (F3)"
        onClick={onEditSelection}
      >
        <Icon name="calendar" />
        <span className="selection-chip__scope">{scopeLabel}</span>
        <span className="selection-chip__text">{criteriaText}</span>
        <Icon name="pencil" className="selection-chip__edit" />
        <span className="visually-hidden"> — change the selection</span>
      </button>

      {totals.length > 0 && (
        <FinancialTotals
          totals={totals}
          basis={totalsBasis}
          note={totalsNote}
          active={isolatedCurrency}
          onIsolate={onIsolateCurrency}
          busy={busy}
        />
      )}

      {totalsByUnit.length > 0 && (
        <UnitTotals totals={totalsByUnit} basis={quantityBasis} note={totalsNote} />
      )}

      {totals.length === 0 && totalsByUnit.length === 0 && totalRecords !== null && (
        <span className="summary-strip__records">
          <strong>{formatInteger(totalRecords)}</strong>{' '}
          {totalRecords === 1 ? 'record' : 'records'}
          {busy ? ' · Updating…' : ''}
        </span>
      )}
    </div>
  );
}
