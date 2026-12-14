/**
 * The selection screen, built from the T-Code's own criteria definition.
 *
 * WHICH CRITERIA APPEAR
 * ---------------------
 * `selection/criteria.ts` lists, per T-Code, the criteria its screen offers.
 * This file renders that list and nothing else, so two T-Codes can have
 * different screens without either being special-cased here.
 *
 * HOW THEY REACH THE SERVER
 * -------------------------
 * The posting date is the base range (execute mode A). Every other criterion
 * becomes a server-side filter on its English business column, combined with
 * AND: several G/L accounts or fiscal years are one `in` filter (match ANY of
 * them), a document-date bound is `gte`/`lte`. Nothing is filtered in the
 * browser, so the grid, the per-currency totals and the export all answer
 * the same question - they are built from the same criteria object.
 *
 * WHY THE DATES ARE DD-MM-YYYY TEXT AND NOT `<input type="date">`
 * --------------------------------------------------------------
 * The display standard is `DD-MM-YYYY` (Q18). A native date input renders in
 * the BROWSER's locale, which on an en-US machine shows MM/DD/YYYY - the very
 * ambiguity `DateForm` refuses to have a "slash" member for. So the field is
 * text, the format is fixed and stated, and conversion to ISO happens here.
 *
 * WHY VALIDATION RUNS BEFORE THE REQUEST
 * --------------------------------------
 * `31-02-2019` is not a date, and an inverted range matches nothing. The
 * server rejects both with `SEL_001`, and that rejection is the real control;
 * this check only keeps a doomed request off the wire. It is ADDITIVE: no
 * value the server would refuse is let through here.
 */

import { useEffect, useRef, useState } from 'react';

import { ApiError, fieldValues, selectionScreen } from '../api/client';
import type {
  CatalogueEntry,
  ExecuteCriteria,
  ExecuteFilter,
  SelectionScreen,
} from '../api/types';
import { DatePicker } from '../components/DatePicker';
import { ErrorDialog } from '../components/ErrorDialog';
import { Icon } from '../components/Icons';
import { MultiValueInput } from '../components/MultiValueInput';
import { PageBanner } from '../components/PageBanner';
import { PickList } from '../components/PickList';
import { toIsoDate } from '../format';
import {
  COMPANY_ID,
  MAX_MULTI_VALUES,
  criteriaFor,
  criterionValueError,
  type CriterionDef,
  type PickOption,
} from '../selection/criteria';
import { ALL_VALUES, cleanValues, hasAllValuesConflict } from '../selection/multipleValues';

interface SelectionProps {
  tcodeKey: string;
  /** The catalogue entry, for the banner. Absent while the catalogue loads. */
  entry: CatalogueEntry | undefined;
  /** Every catalogue entry for this T-Code the user may open - one per
   *  company. The company-code criterion chooses between them. */
  companies: CatalogueEntry[];
  initialDraft?: SelectionDraft | undefined;
  onExecute: (criteria: ExecuteCriteria, draft: SelectionDraft) => void;
  onBack: () => void;
  /** Open the same T-Code for another company. */
  onSwitch: (key: string) => void;
}

/** Field-level errors, keyed by input id. */
type Errors = Partial<Record<string, string>>;

interface Range {
  from: string;
  to: string;
}

interface Values {
  multi: Record<string, string[]>;
  ranges: Record<string, Range>;
}

export interface SelectionDraft {
  companyText: string;
  values: Values;
}

const EMPTY_RANGE: Range = { from: '', to: '' };
const EMPTY_VALUES: Values = { multi: {}, ranges: {} };

/** The DOM ids of a range criterion's two inputs. The posting date keeps the
 *  ids it has always had, which journeys and evidence captures drive. */
function rangeIds(def: CriterionDef): { from: string; to: string } {
  return def.kind === 'base-date-range'
    ? { from: 'sel-start-date', to: 'sel-end-date' }
    : { from: `${def.id}-from`, to: `${def.id}-to` };
}

export function Selection({
  tcodeKey,
  entry,
  companies,
  initialDraft,
  onExecute,
  onBack,
  onSwitch,
}: SelectionProps): React.JSX.Element {
  const [loadedScreen, setLoadedScreen] = useState<{
    key: string;
    data: SelectionScreen;
  } | null>(null);
  const screen = loadedScreen?.key === tcodeKey ? loadedScreen.data : null;
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loadErrorOpen, setLoadErrorOpen] = useState(false);
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [values, setValues] = useState<Values>(EMPTY_VALUES);
  const [errors, setErrors] = useState<Errors>({});
  const [validationOpen, setValidationOpen] = useState(false);
  /** Server-provided tick-list values, by criterion id: the list, or why it
   *  could not be loaded. Absent while loading. */
  const [serverOptions, setServerOptions] = useState<
    Record<string, { options: PickOption[] } | { error: string }>
  >({});
  // The company code is TYPED (owner, 2026-12-09: "company code no dropdown
  // its input field"). What is typed is a draft until it is committed with
  // Enter or by leaving the field; only then does the screen switch to that
  // company's dataset. Switching per keystroke would open "1", "18", "188"
  // in turn, each a dataset that does not exist.
  const [companyText, setCompanyText] = useState('');
  const companySwitch = useRef<{ key: string; code: string } | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    const switched = companySwitch.current;
    companySwitch.current = null;
    setCompanyText(switched?.key === tcodeKey ? switched.code : (initialDraft?.companyText ?? ''));
    setValues(initialDraft?.values ?? EMPTY_VALUES);
    setLoadedScreen(null);
    setLoadError(null);
    setLoadErrorOpen(false);
    setErrors({});
    setValidationOpen(false);
    selectionScreen(tcodeKey, controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) setLoadedScreen({ key: tcodeKey, data: result });
      })
      .catch((caught: unknown) => {
        if (controller.signal.aborted) return;
        setLoadError(
          caught instanceof ApiError
            ? `${caught.message} (${caught.code})`
            : 'The selection screen could not be loaded.',
        );
        setLoadErrorOpen(true);
      });
    return () => controller.abort();
  }, [tcodeKey, initialDraft, loadAttempt]);

  // Tick-list values come from the PUBLISHED data of this report, so they
  // are fetched per dataset (company), after the screen has loaded.
  const screenTCode = screen?.t_code;
  useEffect(() => {
    setServerOptions({});
    if (!screenTCode) return;
    const controller = new AbortController();
    for (const def of criteriaFor(screenTCode)) {
      if (def.kind !== 'pick-list' || !def.valuesFromServer || !def.field) continue;
      fieldValues(tcodeKey, def.field, controller.signal)
        .then((found) => {
          if (controller.signal.aborted) return;
          setServerOptions((previous) => ({
            ...previous,
            [def.id]: {
              options: found.map((item) => ({
                value: item.value,
                label: item.value,
                count: item.row_count,
              })),
            },
          }));
        })
        .catch((caught: unknown) => {
          if (controller.signal.aborted) return;
          setServerOptions((previous) => ({
            ...previous,
            [def.id]: {
              // SEL_008 is not a fault: the list is read from PUBLISHED data
              // only, and this dataset has none yet. Say that plainly.
              error:
                caught instanceof ApiError && caught.code === 'SEL_008'
                  ? "No values yet: this list fills in once this company's data is published."
                  : caught instanceof ApiError
                    ? `Values could not be loaded: ${caught.message} (${caught.code})`
                    : 'Values could not be loaded.',
            },
          }));
        });
    }
    return () => controller.abort();
  }, [tcodeKey, screenTCode]);

  // F8 = Execute and F3 = Back, the SAP GUI keys the toolbar names. Read
  // through a ref so the listener is attached once and always calls the
  // CURRENT execute(), never one closed over stale values.
  const keysRef = useRef<{ execute: () => void; back: () => void } | null>(null);
  useEffect(() => {
    const onKey = (event: KeyboardEvent): void => {
      // A multiple-selection popup owns the keyboard while it is open.
      if (document.querySelector('dialog[open]')) return;
      if (event.key === 'F8') {
        event.preventDefault();
        keysRef.current?.execute();
      } else if (event.key === 'F3') {
        // F3 is the browser's find-next; on this screen it means Back.
        event.preventDefault();
        keysRef.current?.back();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const defs = screen
    ? criteriaFor(screen.t_code, entry?.company_code).filter(
      (def) => !def.needsFiscal || screen.fiscal.enabled,
    )
    : [];

  function setMulti(id: string, next: string[]): void {
    setValues((previous) => ({
      ...previous,
      multi: { ...previous.multi, [id]: next },
    }));
    setErrors({});
  }

  function setRange(id: string, side: keyof Range, value: string): void {
    setValues((previous) => ({
      ...previous,
      ranges: {
        ...previous.ranges,
        [id]: { ...(previous.ranges[id] ?? EMPTY_RANGE), [side]: value },
      },
    }));
    setErrors({});
  }

  /** Every company this transaction can be opened for. */
  const companyChoices = companies.length > 0 ? companies : entry ? [entry] : [];

  /** The catalogue entry a typed company code names, if any. Codes are
   *  compared exactly after trimming: `0640` is not `6400`, and a leading
   *  zero is significant in SAP codes. */
  function companyEntry(typed: string): CatalogueEntry | undefined {
    const code = typed.trim().toUpperCase();
    if (entry?.company_code.toUpperCase() === code) return entry;
    return companyChoices.find((candidate) => candidate.company_code.toUpperCase() === code);
  }

  function companyError(typed: string): string {
    const code = typed.trim();
    const available = companyChoices.map((candidate) => candidate.company_code).join(', ');
    return code === ''
      ? 'Enter a company code.'
      : `No archived data for company "${code}" in this transaction. Available: ${available}.`;
  }

  /** Commit the typed company: switch to its dataset, or say why not. */
  function commitCompany(showError = false): void {
    const target = companyEntry(companyText);
    if (!target) {
      setErrors((previous) => ({ ...previous, [COMPANY_ID]: companyError(companyText) }));
      if (showError) setValidationOpen(true);
      return;
    }
    setCompanyText(target.company_code);
    setErrors((previous) => {
      const { [COMPANY_ID]: _dropped, ...rest } = previous;
      return rest;
    });
    if (target.key !== tcodeKey) {
      companySwitch.current = { key: target.key, code: target.company_code };
      onSwitch(target.key);
    }
  }

  /** Validate, then either report field errors or hand back criteria. */
  function execute(): void {
    if (!screen) return;
    const found: Errors = {};
    // A typed company that was never committed, or names no dataset, must
    // stop the run: executing would silently use the PREVIOUS company while
    // the field shows another - a report labelled with the wrong company.
    if (defs.some((def) => def.kind === 'company')) {
      const target = companyEntry(companyText);
      if (!target) found[COMPANY_ID] = companyError(companyText);
      else if (target.key !== tcodeKey) {
        found[COMPANY_ID] = `Press Enter in Company code to switch to ${target.company_code} before executing.`;
      }
    }
    const defaultMode = screen.default_mode;
    const criteria: ExecuteCriteria = {
      mode: defaultMode === 'N' || defaultMode === 'M' ? defaultMode : 'A',
    };
    const filters: ExecuteFilter[] = [];

    for (const def of defs) {
      if (def.kind === 'multi-text' || def.kind === 'multi-year') {
        const list = cleanValues(values.multi[def.id] ?? []);
        if (list.length === 0) {
          if (def.required) found[def.id] = `Enter at least one ${def.itemLabel ?? def.label.toLowerCase()}.`;
          continue;
        }
        if (hasAllValuesConflict(list)) {
          found[def.id] = 'Enter * by itself to include all values.';
          continue;
        }
        if (list[0] === ALL_VALUES) {
          if (def.required && def.field) filters.push({ field: def.field, operator: 'in', value: list });
          continue;
        }
        const limit = def.maxValues ?? MAX_MULTI_VALUES;
        if (list.length > limit) {
          found[def.id] = `Select up to ${limit.toLocaleString('en-IN')} values.`;
          continue;
        }
        const bad = list.find((value) => criterionValueError(def, value) !== undefined);
        if (bad !== undefined) {
          found[def.id] = `“${bad}” · ${criterionValueError(def, bad)}`;
          continue;
        }
        if (def.kind === 'multi-year') {
          // Year columns use numeric filter values.
          filters.push({ field: def.field ?? def.id, operator: 'in', value: list.map(Number) });
        } else {
          filters.push({ field: def.field ?? def.id, operator: def.operator ?? 'in', value: list });
        }
      }

      if (def.kind === 'pick-list') {
        const list = values.multi[def.id] ?? [];
        // None ticked = no restriction: send no filter, never an empty list.
        if (list.length > 0) filters.push({ field: def.field ?? def.id, operator: 'in', value: list });
      }

      if (def.kind === 'base-date-range' || def.kind === 'date-range') {
        const ids = rangeIds(def);
        const range = values.ranges[def.id] ?? EMPTY_RANGE;
        const required = def.kind === 'base-date-range';
        const from = range.from.trim() ? toIsoDate(range.from) : null;
        const to = range.to.trim() ? toIsoDate(range.to) : null;
        if (range.from.trim() && !from) {
          found[ids.from] = 'Enter a real date as DD-MM-YYYY.';
        } else if (required && !from) {
          found[ids.from] = 'Enter a start date.';
        }
        if (range.to.trim() && !to) {
          found[ids.to] = 'Enter a real date as DD-MM-YYYY.';
        } else if (required && !to) {
          found[ids.to] = 'Enter an end date.';
        }
        if (from && to && from > to) {
          // Flag BOTH ends: an inverted range is a property of the pair.
          found[ids.from] = 'The start date is after the end date.';
          found[ids.to] = 'The end date is before the start date.';
        }
        if (found[ids.from] || found[ids.to]) continue;
        if (required) {
          if (from) criteria.start_date = from;
          if (to) criteria.end_date = to;
        } else {
          const field = def.field ?? def.id;
          if (from) filters.push({ field, operator: 'gte', value: from });
          if (to) filters.push({ field, operator: 'lte', value: to });
        }
      }
    }

    if (Object.keys(found).length > 0) {
      setErrors(found);
      setValidationOpen(true);
      return;
    }
    setErrors({});
    if (filters.length > 0) criteria.filters = filters;
    onExecute(criteria, { companyText, values });
  }

  keysRef.current = { execute, back: onBack };

  if (loadError) {
    const retry = () => {
      setLoadErrorOpen(false);
      setLoadAttempt((attempt) => attempt + 1);
    };
    return (
      <section className="selection">
        <p className="alert alert--error" role={loadErrorOpen ? undefined : 'alert'}>
          {loadError}
        </p>
        <button type="button" className="btn btn--primary" onClick={retry}>Retry</button>{' '}
        <button type="button" className="btn" onClick={onBack}>
          Back
        </button>
        {loadErrorOpen && (
          <ErrorDialog
            title="Selection screen could not load"
            primary={{ label: 'Retry', onClick: retry }}
            secondary={{ label: 'Back', onClick: onBack }}
            onClose={() => setLoadErrorOpen(false)}
          >
            {loadError}
          </ErrorDialog>
        )}
      </section>
    );
  }

  if (!screen) {
    return <p className="loading">Loading selection screen…</p>;
  }

  const invalidFields = defs.flatMap((def) => {
    if (def.kind === 'base-date-range' || def.kind === 'date-range') {
      const { from, to } = rangeIds(def);
      return [{ id: from, label: `${def.label} from` }, { id: to, label: `${def.label} to` }];
    }
    return [{ id: def.id, label: def.label }];
  }).filter((field) => Boolean(errors[field.id]));

  function reviewFields(): void {
    setValidationOpen(false);
    const first = invalidFields[0];
    if (first) requestAnimationFrame(() => document.getElementById(first.id)?.focus());
  }

  const errorText = (id: string): React.JSX.Element | null =>
    errors[id] ? (
      <p className="field__error" id={`${id}-error`}>
        {errors[id]}
      </p>
    ) : null;
  const requiredMark = <span className="criteria__required" aria-hidden="true">*</span>;

  const dateInput = (
    id: string,
    label: string,
    value: string,
    onChange: (next: string) => void,
    required: boolean,
    calendar: { defaultMonth?: string | null; coverageFrom?: string | null; coverageTo?: string | null } = {},
  ): React.JSX.Element => (
    <div className="criteria__field">
      <label htmlFor={id} className="visually-hidden">
        {label} (DD-MM-YYYY)
      </label>
      <span className="criteria__input">
        <input
          id={id}
          type="text"
          inputMode="numeric"
          autoComplete="off"
          placeholder="DD-MM-YYYY"
          value={value}
          aria-required={required || undefined}
          aria-invalid={errors[id] ? true : undefined}
          aria-describedby={errors[id] ? `${id}-error` : undefined}
          onChange={(event) => onChange(event.target.value)}
        />
        <DatePicker label={label} value={value} onChange={onChange} {...calendar} />
      </span>
      {errorText(id)}
    </div>
  );

  const renderCriterion = (def: CriterionDef): React.JSX.Element => {
    if (def.kind === 'company') {
      return (
        <div className={`criteria__row criteria__row--${def.kind}`} key={def.id}>
          <label className="criteria__label" htmlFor={def.id}>
            {def.label} {requiredMark}
          </label>
          <div className="criteria__control">
            <span className="criteria__input">
              <input
                id={def.id}
                type="text"
                autoComplete="off"
                spellCheck={false}
                maxLength={10}
                placeholder="e.g. 6400"
                value={companyText}
                aria-required="true"
                aria-invalid={errors[def.id] ? true : undefined}
                aria-describedby={errors[def.id] ? `${def.id}-error` : `${def.id}-hint`}
                onChange={(event) => {
                  setCompanyText(event.target.value);
                  setErrors({});
                }}
                onBlur={() => {
                  if (companyText.trim()) commitCompany();
                }}
                onKeyDown={(event) => {
                  // Enter commits the company. Without this it would submit
                  // the form and execute against the company still loaded.
                  if (event.key === 'Enter') {
                    event.preventDefault();
                    commitCompany(true);
                  }
                }}
              />
            </span>
            {errorText(def.id)}
            <p className="criteria__hint" id={`${def.id}-hint`}>
              {companyChoices.length > 1
                ? `Type a company code and press Enter. Available for this transaction: ${companyChoices
                    .map((candidate) => candidate.company_code)
                    .join(', ')}.`
                : `Available for this transaction: ${companyChoices[0]?.company_code ?? '—'}.`}
            </p>
          </div>
        </div>
      );
    }

    if (def.kind === 'multi-text' || def.kind === 'multi-year') {
      const hintId = `${def.id}-hint`;
      return (
        <div className={`criteria__row criteria__row--${def.kind}`} key={def.id}>
          <label className="criteria__label" htmlFor={def.id}>
            {def.label} {def.required && requiredMark}
          </label>
          <div className="criteria__control">
            <MultiValueInput
              id={def.id}
              label={def.label}
              itemLabel={def.itemLabel ?? def.label}
              values={values.multi[def.id] ?? []}
              onChange={(next) => setMulti(def.id, next)}
              maxValues={def.maxValues ?? MAX_MULTI_VALUES}
              maxValueLength={def.maxValueLength}
              validateValue={(value) => criterionValueError(def, value)}
              inputMode={def.inputMode ?? (def.kind === 'multi-year' ? 'numeric' : 'text')}
              placeholder={def.kind === 'multi-year' ? 'YYYY' : `Enter ${def.label}`}
              required={def.required}
              delimiters={def.clipboardDelimiters}
              summaryLabel={def.summaryLabel}
              allowAllValues
              invalid={Boolean(errors[def.id])}
              describedBy={errors[def.id] ? `${def.id}-error` : def.hint ? hintId : undefined}
            />
            {errorText(def.id)}
            {def.hint && <p className="criteria__hint" id={hintId}>{def.hint}</p>}
          </div>
        </div>
      );
    }

    if (def.kind === 'pick-list') {
      const hintId = `${def.id}-hint`;
      const loaded = serverOptions[def.id];
      const options: readonly PickOption[] | null = def.valuesFromServer
        ? loaded && 'options' in loaded
          ? loaded.options
          : null
        : (def.options ?? []);
      return (
        <div className={`criteria__row criteria__row--${def.kind}`} key={def.id}>
          <span className="criteria__label" id={`${def.id}-row-label`}>
            {def.label}
          </span>
          <div className="criteria__control">
            <PickList
              id={def.id}
              labelledBy={`${def.id}-row-label`}
              options={options}
              searchable={def.searchable === true}
              loadError={loaded && 'error' in loaded ? loaded.error : null}
              selected={values.multi[def.id] ?? []}
              onChange={(next) => setMulti(def.id, next)}
              invalid={Boolean(errors[def.id])}
              describedBy={errors[def.id] ? `${def.id}-error` : hintId}
            />
            {errorText(def.id)}
            <p className="criteria__hint" id={hintId}>
              {def.hint}
            </p>
          </div>
        </div>
      );
    }

    // base-date-range | date-range
    const ids = rangeIds(def);
    const range = values.ranges[def.id] ?? EMPTY_RANGE;
    const labelId = `${def.id}-label`;
    const required = def.kind === 'base-date-range';
    // Coverage is the archive's POSTING-date span, so it is marked only on
    // the posting-date range; other dates open on the same months.
    const coverage =
      required
        ? { coverageFrom: screen.date.coverage_from, coverageTo: screen.date.coverage_to }
        : {};
    return (
      <div className={`criteria__row criteria__row--${def.kind}`} key={def.id}>
        <span className="criteria__label" id={labelId}>
          {def.label} {required && requiredMark}
        </span>
        <div className="criteria__control">
          <div className="criteria__range" role="group" aria-labelledby={labelId}>
            {dateInput(
              ids.from,
              `${def.label} from`,
              range.from,
              (next) => setRange(def.id, 'from', next),
              required,
              { ...coverage, defaultMonth: screen.date.coverage_from },
            )}
            <span className="criteria__to">to</span>
            {dateInput(
              ids.to,
              `${def.label} to`,
              range.to,
              (next) => setRange(def.id, 'to', next),
              required,
              { ...coverage, defaultMonth: screen.date.coverage_to },
            )}
          </div>
          <p className="criteria__hint selection__coverage">
            {required &&
            screen.date.coverage_from &&
            screen.date.coverage_to
              ? `Archive coverage: ${isoToDisplay(screen.date.coverage_from)} to ${isoToDisplay(
                  screen.date.coverage_to,
                )} · format DD-MM-YYYY`
              : (def.hint ?? 'Format DD-MM-YYYY.')}
          </p>
        </div>
      </div>
    );
  };

  return (
    <section className="selection">
      <form
        className="selection-form"
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          execute();
        }}
      >
        <PageBanner
          crumbs={[{ label: 'Home', onClick: onBack }, { label: `${screen.t_code} — Selection` }]}
          code={screen.t_code}
          title={entry ? entry.title : `${screen.t_code} — Selection`}
          subtitle={
            entry
              ? `Selection criteria · company ${entry.company_code} · ${entry.module}`
              : 'Archived transaction'
          }
          actionsLabel="Selection actions"
          actions={
            <>
              <button
                type="button"
                className="toolbar__btn"
                onClick={() => {
                  setValues(EMPTY_VALUES);
                  setCompanyText('');
                  setErrors({});
                }}
              >
                <Icon name="reset" /> Reset
              </button>
              <button type="button" className="toolbar__btn" onClick={onBack}>
                <Icon name="back" /> Back <kbd>F3</kbd>
              </button>
              <button type="submit" className="btn btn--execute">
                <Icon name="play" /> Execute <kbd>F8</kbd>
              </button>
            </>
          }
        />

        <div className="criteria">
          <div className="criteria__head">
            <Icon name="filter" />
            <h3>Selection criteria</h3>
            <span className="criteria__note">Use * alone in a multiple-selection field to include all its values.</span>
          </div>
          <div className="criteria__body">{defs.map(renderCriterion)}</div>
        </div>

      </form>
      {validationOpen && invalidFields.length > 0 && (
        <ErrorDialog
          title="Check selection criteria"
          primary={{ label: 'Review fields', onClick: reviewFields }}
          onClose={reviewFields}
        >
          <ul>
            {invalidFields.map(({ id, label }) => <li key={id}><strong>{label}</strong> · {errors[id]}</li>)}
          </ul>
        </ErrorDialog>
      )}
    </section>
  );
}

/** ISO `YYYY-MM-DD` to the display standard `DD-MM-YYYY`. */
function isoToDisplay(iso: string | null): string {
  if (!iso) return '';
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  if (!match) return '';
  return `${match[3]}-${match[2]}-${match[1]}`;
}
