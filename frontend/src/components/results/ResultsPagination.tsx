import type { ExecuteResult } from '../../api/types';
import { Icon } from '../Icons';
import { ResultsStatusBar } from './ResultsStatusBar';

export const PAGE_SIZES = [25, 50, 100, 200, 500] as const;

interface ResultsPaginationProps {
  result: ExecuteResult;
  loading: boolean;
  page: number;
  pageSize: number;
  totalRecords: number | null;
  selectedCount: number;
  status: string | null;
  onFirst: () => void;
  onPrevious: () => void;
  onNext: () => void;
  onPageSize: (size: number) => void;
  onClearSelection: () => void;
}

export function ResultsPagination({
  result,
  loading,
  page,
  pageSize,
  totalRecords,
  selectedCount,
  status,
  onFirst,
  onPrevious,
  onNext,
  onPageSize,
  onClearSelection,
}: ResultsPaginationProps): React.JSX.Element {
  const from = result.rows.length === 0 ? 0 : (page - 1) * pageSize + 1;
  const to = from === 0 ? 0 : from + result.rows.length - 1;

  return (
    <div className="results__footer">
      <ResultsStatusBar
        totalRecords={totalRecords}
        from={from}
        to={to}
        selectedCount={selectedCount}
        status={status}
        onClearSelection={onClearSelection}
      />
      <div className="results__page-size">
        <label htmlFor="results-page-size">Rows per page</label>
        <select
          id="results-page-size"
          value={pageSize}
          onChange={(event) => onPageSize(Number(event.target.value))}
        >
          {PAGE_SIZES.map((size) => (
            <option key={size} value={size}>
              {size}
            </option>
          ))}
        </select>
      </div>
      <div className="results__paging" role="group" aria-label="Pages">
        <button
          type="button"
          className="pager-btn"
          aria-label="First page"
          title="First page"
          disabled={page <= 1 || loading}
          onClick={onFirst}
        >
          <Icon name="first" />
        </button>
        <button
          type="button"
          className="pager-btn"
          aria-label="Previous page"
          title="Previous page"
          disabled={page <= 1 || loading}
          onClick={onPrevious}
        >
          <Icon name="back" />
        </button>
        <span className="pager-current" aria-label={`Page ${page}`}>
          {page}
        </span>
        <button
          type="button"
          className="pager-btn"
          aria-label="Next page"
          title="Next page"
          disabled={!result.pagination.has_more || loading}
          onClick={onNext}
        >
          <Icon name="chevron-right" />
        </button>
      </div>
    </div>
  );
}
