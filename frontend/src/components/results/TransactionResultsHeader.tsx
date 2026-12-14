import type { CatalogueEntry } from '../../api/types';
import { Icon } from '../Icons';
import { PageBanner } from '../PageBanner';
import { ExportMenuButton, type ExportRequestOptions } from './ExportDialog';
import { TransactionInfoPopover } from './TransactionInfoPopover';

interface TransactionResultsHeaderProps {
  tcodeKey: string;
  tcode: string;
  entry: CatalogueEntry | undefined;
  dataSource: string | undefined;
  synthetic: boolean;
  summary: React.ReactNode;
  canExport: boolean;
  exporting: boolean;
  hasPendingPreview: boolean;
  filtersInvalid: boolean;
  hasGridFilters: boolean;
  currentPageCount: number;
  selectedCount: number;
  onHome: () => void;
  onBack: () => void;
  onCustomExport: (options: ExportRequestOptions) => void;
  onCancelExport: () => void;
}

export function TransactionResultsHeader({
  tcodeKey,
  tcode,
  entry,
  dataSource,
  synthetic,
  summary,
  canExport,
  exporting,
  hasPendingPreview,
  filtersInvalid,
  hasGridFilters,
  currentPageCount,
  selectedCount,
  onHome,
  onBack,
  onCustomExport,
  onCancelExport,
}: TransactionResultsHeaderProps): React.JSX.Element {
  return (
    <PageBanner
      crumbs={[
        { label: 'Home', onClick: onHome },
        ...(entry?.module ? [{ label: entry.module }] : []),
        { label: `${tcode} — Selection`, onClick: onBack },
        { label: 'Results' },
      ]}
      title={entry ? entry.title : tcodeKey}
      code={tcode}
      info={
        <TransactionInfoPopover
          tcodeKey={tcodeKey}
          tcode={tcode}
          entry={entry}
          dataSource={dataSource}
          synthetic={synthetic}
        />
      }
      flags={
        synthetic ? (
          <p className="flag flag--synthetic badge--synthetic" role="status">
            Synthetic development data — not real archived SAP records
            {dataSource ? ` (${dataSource})` : ''}.
          </p>
        ) : undefined
      }
      detail={summary}
      actionsLabel="Result actions"
      actions={
        <>
          <button type="button" className="toolbar__btn" onClick={onBack}>
            <Icon name="back" /> Back <kbd>F3</kbd>
          </button>
          <ExportMenuButton
            disabled={!canExport}
            exporting={exporting}
            hasPendingPreview={hasPendingPreview}
            filtersInvalid={filtersInvalid}
            hasGridFilters={hasGridFilters}
            currentPageCount={currentPageCount}
            selectedCount={selectedCount}
            onCustomExport={onCustomExport}
            onCancelInFlight={onCancelExport}
          />
        </>
      }
    />
  );
}
