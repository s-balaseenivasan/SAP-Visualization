import type { OutputField, TotalsBasis } from '../../api/types';
import { renderCell } from '../../results/formatting';
import { Icon } from '../Icons';
import { RowDetail, documentKeyOf } from '../RowDetail';
import { SidePanel } from '../SidePanel';

interface RecordDetailsDrawerProps {
  tcodeKey: string;
  detailRow: Record<string, unknown> | null;
  detailIndex: number;
  pageRowCount: number;
  gridColumns: OutputField[] | null;
  hiddenFields: readonly string[];
  totalsBasis: TotalsBasis | null;
  onStep: (delta: -1 | 1) => void;
  onClose: () => void;
}

export function RecordDetailsDrawer({
  tcodeKey,
  detailRow,
  detailIndex,
  pageRowCount,
  gridColumns,
  hiddenFields,
  totalsBasis,
  onStep,
  onClose,
}: RecordDetailsDrawerProps): React.JSX.Element {
  return (
    <SidePanel
      open={detailRow !== null}
      size="wide"
      title="Line item detail"
      subtitle={(() => {
        const key = detailRow ? documentKeyOf(detailRow) : null;
        return key
          ? `Document ${key.document_number} · company ${key.company_code} · fiscal year ${key.fiscal_year}`
          : undefined;
      })()}
      onClose={onClose}
      headActions={
        detailIndex >= 0 ? (
          <>
            <span className="side-panel__position">
              Record {detailIndex + 1} of {pageRowCount} on this page
            </span>
            <button
              type="button"
              className="side-panel__step"
              aria-label="Previous record"
              title="Previous record"
              disabled={detailIndex <= 0}
              onClick={() => onStep(-1)}
            >
              <Icon name="chevron-up" />
            </button>
            <button
              type="button"
              className="side-panel__step"
              aria-label="Next record"
              title="Next record"
              disabled={detailIndex >= pageRowCount - 1}
              onClick={() => onStep(1)}
            >
              <Icon name="chevron-down" />
            </button>
          </>
        ) : undefined
      }
    >
      {detailRow && gridColumns && (
        <RowDetail
          tcodeKey={tcodeKey}
          row={detailRow}
          columns={gridColumns}
          hidden={hiddenFields}
          amountField={totalsBasis?.amount_field ?? null}
          currencyField={totalsBasis?.currency_field ?? null}
          render={renderCell}
        />
      )}
    </SidePanel>
  );
}
