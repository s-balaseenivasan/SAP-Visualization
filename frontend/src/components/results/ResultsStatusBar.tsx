import { formatInteger } from '../../format';

interface ResultsStatusBarProps {
  totalRecords: number | null;
  from: number;
  to: number;
  selectedCount: number;
  status: string | null;
  onClearSelection: () => void;
}

export function ResultsStatusBar({
  totalRecords,
  from,
  to,
  selectedCount,
  status,
  onClearSelection,
}: ResultsStatusBarProps): React.JSX.Element {
  return (
    <>
      {totalRecords !== null && (
        <span className="results__count">
          <strong>{formatInteger(totalRecords)}</strong>{' '}
          {totalRecords === 1 ? 'record' : 'records'}
        </span>
      )}
      <span className="results__range">
        Showing {formatInteger(from)}–{formatInteger(to)}
        {totalRecords !== null ? ` of ${formatInteger(totalRecords)}` : ''}
      </span>
      {selectedCount > 0 && (
        <span className="results__selected">
          <strong>{formatInteger(selectedCount)}</strong> selected{' '}
          <button type="button" className="link-btn" onClick={onClearSelection}>
            Clear
          </button>
        </span>
      )}
      <span className="results__status" role="status">
        {status}
      </span>
      {!status && selectedCount === 0 && (
        <span className="results__hint">
          Double-click or Enter for details · Ctrl+Click to select rows
        </span>
      )}
    </>
  );
}
