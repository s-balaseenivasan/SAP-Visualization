import type { CatalogueEntry } from '../../api/types';
import { formatDate } from '../../format';

interface TransactionInfoPopoverProps {
  tcodeKey: string;
  tcode: string;
  entry: CatalogueEntry | undefined;
  dataSource: string | undefined;
  synthetic: boolean;
}

export function TransactionInfoPopover({
  tcodeKey,
  tcode,
  entry,
  dataSource,
  synthetic,
}: TransactionInfoPopoverProps): React.JSX.Element {
  const coverage =
    entry?.coverage?.from && entry?.coverage?.to
      ? `${formatDate(entry.coverage.from)} to ${formatDate(entry.coverage.to)}`
      : null;

  return (
    <>
      <dl className="info-pop__facts">
        <dt>T-Code</dt>
        <dd>{tcode}</dd>
        <dt>Dataset key</dt>
        <dd>{tcodeKey}</dd>
        {entry && (
          <>
            <dt>Description</dt>
            <dd>{entry.description || entry.title}</dd>
            <dt>SAP module</dt>
            <dd>{entry.module}</dd>
            <dt>Company code</dt>
            <dd>{entry.company_code}</dd>
          </>
        )}
        {coverage && (
          <>
            <dt>Coverage</dt>
            <dd>{coverage}</dd>
          </>
        )}
        {dataSource && (
          <>
            <dt>Source</dt>
            <dd>{dataSource}</dd>
          </>
        )}
        <dt>Access</dt>
        <dd>
          {synthetic
            ? 'Read-only · synthetic development fixture'
            : 'Read-only · archived historical records'}
        </dd>
      </dl>
    </>
  );
}
