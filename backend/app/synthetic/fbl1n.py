"""Generate synthetic FBL1N line items for the development vertical slice.

Owner instruction section 9: "Prioritize FBL1N_6400 using synthetic
fixtures" and "Clearly distinguish synthetic development records from real
historical data."

These rows are INVENTED. They are shaped to exercise the application -
fiscal-variant boundaries, multiple currencies, cleared and open items -
and they deliberately do NOT reproduce any measured financial total from
the archive. In particular nothing here sums to -1,091,062,891.25: that
figure is the protected `sap_bench` reconciliation reference, and a
synthetic fixture that reproduced it could be mistaken for the real thing
in a screenshot or a test failure.

Determinism
-----------
Generation is seeded, so the same seed yields byte-identical rows. A test
that depends on "some row with a cleared status" would otherwise pass or
fail with the clock.

Fiscal correctness
------------------
Company 6400's verified fiscal calendar is applied rather than invented:
calendar year through FY2016, FY2017 = Jan-Sep 2017 (a 9-month stub), then
Oct-Sep from FY2018. `app.selection.fiscal` owns that rule; this module
calls it instead of re-deriving it, so a fixture cannot drift from the
calendar the query builder filters with.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Final

from app.selection.fiscal import VARIANT_CALENDAR, VARIANT_OCT_SEP

#: The measured variant changeover for company 6400: the Oct-Sep variant
#: takes effect on 2017-10-01, which is what makes FY2017 a nine-month
#: stub (Jan-Sep 2017). Verified against 1,392,252 FI rows.
_VARIANT_CHANGEOVER: Final = date(2017, 10, 1)

#: Marks every generated row. Present in the data itself, not only in the
#: table name, so a row copied into a spreadsheet is still identifiable.
SYNTHETIC_SOURCE_SYSTEM: Final = "SYNTH-DEV"

#: The pilot company. Matches the T-Code the owner prioritised.
PILOT_COMPANY_CODE: Final = "6400"

#: Document types that appear in FI vendor line items. Codes only - no
#: invented business meaning is attached to them anywhere in the app.
_DOC_TYPES: Final = ("KR", "KZ", "KG", "RE", "ZP")

#: Transaction currencies. Includes CNY deliberately: Q19 standardised the
#: RMB/CNY grouping on CNY, and the slice should exercise a non-INR
#: currency so per-currency totals are visibly separate.
_CURRENCIES: Final = ("INR", "USD", "EUR", "CNY")

#: The company currency for 6400. Single-valued, which is what makes a
#: single `amount_company_currency` aggregate meaningful at all.
COMPANY_CURRENCY: Final = "INR"

_GL_ACCOUNTS: Final = (
    "0021100000", "0021200000", "0040100000",
    "0040200000", "0051000000", "0061000000",
)

_TEXTS: Final = (
    "Turbine component delivery", "Annual maintenance contract",
    "Freight and handling", "Site civil works", "Blade inspection service",
    "Gearbox overhaul", "Transformer spares", "Crane hire",
)


@dataclass(frozen=True)
class SyntheticLineItem:
    """One synthetic FBL1N line item, in English business columns.

    Field names match the registry's canonical names exactly, so a row can
    be inserted by zipping `COLUMNS` against `as_tuple()` without a
    translation step - and a renamed concept breaks loudly here rather
    than producing a silently misaligned insert.
    """

    company_code: str
    source_system: str
    accounting_document_number: str
    line_item_number: int
    fiscal_year: int
    fiscal_period: int
    posting_date: date
    document_date: date
    document_type: str
    gl_account_code: str
    assignment_reference: str
    line_item_text: str
    amount_company_currency: Decimal
    company_currency_code: str
    amount_transaction_currency: Decimal
    transaction_currency_code: str
    clearing_status: str
    clearing_document_number: str | None
    clearing_date: date | None

    def as_tuple(self) -> tuple[object, ...]:
        return (
            self.company_code, self.source_system,
            self.accounting_document_number, self.line_item_number,
            self.fiscal_year, self.fiscal_period,
            self.posting_date, self.document_date,
            self.document_type, self.gl_account_code,
            self.assignment_reference, self.line_item_text,
            self.amount_company_currency, self.company_currency_code,
            self.amount_transaction_currency, self.transaction_currency_code,
            self.clearing_status, self.clearing_document_number,
            self.clearing_date,
        )


#: Physical column order for inserts. Matches `as_tuple()`.
COLUMNS: Final[tuple[str, ...]] = (
    "company_code", "source_system", "accounting_document_number",
    "line_item_number", "fiscal_year", "fiscal_period",
    "posting_date", "document_date", "document_type", "gl_account_code",
    "assignment_reference", "line_item_text",
    "amount_company_currency", "company_currency_code",
    "amount_transaction_currency", "transaction_currency_code",
    "clearing_status", "clearing_document_number", "clearing_date",
)


def fiscal_year_period_for(posting: date, company_code: str) -> tuple[int, int]:
    """Company 6400's VERIFIED fiscal calendar. Not a guess.

    Verified against 1,392,252 FI rows with zero violations and confirmed
    independently by KE5Z's posting-month windows (ADR-024):

    * calendar year through FY2016
    * FY2017 = Jan-Sep 2017, a nine-month stub
    * Oct-Sep from FY2018 onward

    Any other company code falls back to the calendar year, and the caller
    is responsible for not treating that as verified - which is why this
    function refuses rather than guessing for an unknown company.
    """
    if company_code != PILOT_COMPANY_CODE:
        raise ValueError(
            f"fiscal calendar for company {company_code!r} is not verified; "
            f"only {PILOT_COMPANY_CODE} has a confirmed variant"
        )
    # Delegate to the project's measured variants rather than re-deriving
    # the rule. A second implementation of the fiscal calendar is exactly
    # the kind of drift that would let a fixture disagree with the query
    # builder while both look correct in isolation.
    variant = (
        VARIANT_CALENDAR if posting < _VARIANT_CHANGEOVER else VARIANT_OCT_SEP
    )
    return variant.fiscal_year_of(posting), variant.period_of(posting)


@dataclass
class _Generator:
    seed: int
    company_code: str = PILOT_COMPANY_CODE
    rng: random.Random = field(init=False)

    def __post_init__(self) -> None:
        # Deterministic by construction. `random.Random(seed)` rather than
        # the module-level RNG so generating fixtures cannot perturb any
        # other random stream in the process.
        self.rng = random.Random(self.seed)  # noqa: S311 - fixtures, not crypto


def generate(
    *,
    count: int = 500,
    seed: int = 20261205,
    company_code: str = PILOT_COMPANY_CODE,
    start: date = date(2015, 4, 1),
    end: date = date(2023, 3, 31),
) -> list[SyntheticLineItem]:
    """Generate `count` deterministic synthetic line items.

    The date window deliberately straddles the FY2017 stub, so a fixture
    set always contains rows on both sides of the fiscal-variant change.
    A slice that only covered one variant would let a calendar bug pass.
    """
    if count < 1:
        raise ValueError("count must be at least 1")
    if start >= end:
        raise ValueError("start must be before end")

    gen = _Generator(seed=seed, company_code=company_code)
    rng = gen.rng
    span_days = (end - start).days
    rows: list[SyntheticLineItem] = []

    for i in range(count):
        posting = start + timedelta(days=rng.randint(0, span_days))
        # The document date is on or before the posting date - entering a
        # document before it exists is not a thing, and a fixture that
        # allowed it would make a date-ordering bug invisible.
        document = posting - timedelta(days=rng.randint(0, 20))
        fy, period = fiscal_year_period_for(posting, company_code)

        doc_no = f"19{i:08d}"
        currency = rng.choice(_CURRENCIES)
        # Two decimal places exactly: numeric(23,2) is the amount standard.
        magnitude = Decimal(rng.randint(-50_000_00, 50_000_00)) / Decimal(100)
        if currency == COMPANY_CURRENCY:
            company_amount = magnitude
        else:
            # A fixed, obviously-synthetic factor. NOT an exchange rate:
            # Q19 forbids monetary conversion, and inventing a plausible
            # rate here would create a number someone could mistake for a
            # real converted value.
            company_amount = (magnitude * Decimal(2)).quantize(Decimal("0.01"))

        cleared = rng.random() < 0.6
        if cleared:
            clearing_date = posting + timedelta(days=rng.randint(1, 120))
            clearing_doc = f"14{i:08d}"
            status = "E"
        else:
            clearing_date = None
            clearing_doc = None
            status = "U"

        rows.append(SyntheticLineItem(
            company_code=company_code,
            source_system=SYNTHETIC_SOURCE_SYSTEM,
            accounting_document_number=doc_no,
            line_item_number=rng.randint(1, 6),
            fiscal_year=fy,
            fiscal_period=period,
            posting_date=posting,
            document_date=document,
            document_type=rng.choice(_DOC_TYPES),
            gl_account_code=rng.choice(_GL_ACCOUNTS),
            assignment_reference=f"ASG{rng.randint(100000, 999999)}",
            line_item_text=rng.choice(_TEXTS),
            amount_company_currency=company_amount,
            company_currency_code=COMPANY_CURRENCY,
            amount_transaction_currency=magnitude,
            transaction_currency_code=currency,
            clearing_status=status,
            clearing_document_number=clearing_doc,
            clearing_date=clearing_date,
        ))

    # The primary key is (company, document, fiscal year, line item), so
    # collisions are possible by construction. Dedupe rather than letting
    # the insert fail: a fixture generator that cannot be re-run is a
    # fixture generator people stop using.
    seen: set[tuple[object, ...]] = set()
    unique: list[SyntheticLineItem] = []
    for r in rows:
        key = (r.company_code, r.accounting_document_number,
               r.fiscal_year, r.line_item_number)
        if key in seen:
            continue
        seen.add(key)
        unique.append(r)
    return unique
