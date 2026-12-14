# Fiscal profile: CJI3, companies 6400 and 1885 (R-48)

**Measured:** 2026-12-08, over the **full** `Data/CJI3` package population: 8,836,073 rows in 178 files.
**Script:** `scripts/cji3_fiscal_profile.py` (read-only).
**Status:** measured from the **source package**, not yet through the RLS request path. CJI3 is **not loaded** (holds items CJI3-5 and Q3). The selection gate is **not** lifted by this report. That is done when the dataset is loaded, wired into the catalogue and re-measured through the request path, as was done for 1885's FI datasets.

## Rule tested

The rule measured for company 6400 (`app/selection/fiscal.py`, `docs/fiscal-calendar.md`):

- **Before 2017-10-01:** calendar year; period = month. FY2017 is the nine-month stub, Jan–Sep 2017.
- **From 2017-10-01:** Oct–Sep, with the year named for its ending calendar year. October 2017 is FY2018, period 1.

Each row's SAP `GJAHR` (`fiscal_year`) and `PERIO` (`fiscal_period`) were compared with the rule's value for its `BUDAT` (`posting_date`). Periods 13–16 would have been counted as **special**, never as matches. Nothing was assumed for 1885 or for the other companies on 6400 projects; each `company_code` is counted on its own.

## Result

| Selection company | Row's company | Rows | Match | Violation | Special (13–16) | Missing |
|---|---|---:|---:|---:|---:|---:|
| 1885 | 1885 | 13,037 | **13,037** | 0 | 0 | 0 |
| 6400 | 6400 | 8,817,818 | **8,817,818** | 0 | 0 | 0 |
| 6400 | T834 | 5,195 | **5,195** | 0 | 0 | 0 |
| 6400 | 1885 | 15 | **15** | 0 | 0 | 0 |
| 6400 | `0` ⚠ | 8 | **8** | 0 | 0 | 0 |
| **All** | | **8,836,073** | **8,836,073** | **0** | **0** | **0** |

- **CJI3@1885 follows the same Oct–Sep variant**, observed in its own 13,037 rows. This agrees independently with `fiscal-profile-company-1885-2026-12-07.md`.
- **CJI3 has no special periods.** Only FBL3N@1885 has any in the archive.
- ⚠ Company `0` is **not a company**. Those 8 rows are shifted by the EBTXT TAB defect (holds CJI3-5). Their date and period columns precede the shift, so they are counted here, but their company is unproven.
- `PERIO` is the **CO** period. It agrees with the company-code rule in every row, including the 5,210 rows of other companies on 6400 projects.

## Measured coverage (posting date)

| Dataset | First posting | Last posting |
|---|---|---|
| CJI3@6400 | 2009-07-13 | 2024-03-31 |
| CJI3@1885 | 2012-03-20 | 2024-03-31 |

Use these figures in the catalogue, not the extraction window. FBL5N@1885 once advertised 32 months of coverage that did not exist.
