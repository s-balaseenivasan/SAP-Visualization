import type { AttachmentFilterValue, OutputField } from '../../api/types';
import type { ParsedFilter } from '../../results/columnFilters';
import { Icon } from '../Icons';

interface ActiveFilterBarProps {
  activeFilters: Array<[OutputField, Extract<ParsedFilter, { kind: 'ok' }>]>;
  attachmentFilter: AttachmentFilterValue[];
  attachmentLabel: string;
  hiddenFields: readonly string[];
  onClearField: (field: string) => void;
  onClearAttachments: () => void;
  onClearAll: () => void;
}

export function ActiveFilterBar({
  activeFilters,
  attachmentFilter,
  attachmentLabel,
  hiddenFields,
  onClearField,
  onClearAttachments,
  onClearAll,
}: ActiveFilterBarProps): React.JSX.Element | null {
  if (activeFilters.length === 0 && attachmentFilter.length === 0) {
    return null;
  }

  return (
    <div className="active-filter-bar">
      <span className="active-filter-bar__label">Active filters:</span>
      <div className="filter-chips" role="group" aria-label="Column filters in force">
        {attachmentFilter.length > 0 && (
          <span className="filter-chip">
            <strong>Attachments:</strong> {attachmentLabel}
            <button
              type="button"
              aria-label="Remove the attachment filter"
              onClick={onClearAttachments}
            >
              <Icon name="close" />
            </button>
          </span>
        )}
        {activeFilters.map(([field, parsed]) => {
          const hidden = hiddenFields.includes(field.field);
          return (
            <span key={field.field} className="filter-chip">
              <strong>{field.label}:</strong> {parsed.summary}
              {hidden && <em className="filter-chip__hidden"> (hidden column)</em>}
              <button
                type="button"
                aria-label={`Remove the ${field.label} filter`}
                onClick={() => onClearField(field.field)}
              >
                <Icon name="close" />
              </button>
            </span>
          );
        })}
        <button type="button" className="filter-chips__clear" onClick={onClearAll}>
          Clear all
        </button>
      </div>
    </div>
  );
}
