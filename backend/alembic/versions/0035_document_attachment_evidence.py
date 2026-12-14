"""Store the archive's attachment EVIDENCE, per document and per attachment.

Revision ID: 0035
Revises: 0034

Reversibility: REVERSIBLE while empty. The downgrade REFUSES if either
table holds rows: the evidence was derived from delivered files of a
decommissioned SAP system, and a careless downgrade would discard the
only queryable record of which documents carry attachments. Empty, both
tables and their policies, triggers and grants drop cleanly.

Large-table impact: NONE on existing tables. Two NEW tables are created
empty; `sap_fi.line_item` (1.5M rows) is not altered, re-indexed or
rewritten. The expected size is measured, not guessed: 41,451 state rows
(FBL3N 40,698 + FBL5N 753 documents) and 2,238 attachment rows.

WHY (owner approval 2026-12-06)
-------------------------------
A "with / without attachments" results filter was requested. Measured
2026-12-06: `historical_data` held ZERO attachment tables or columns, so
such a filter would have labelled every record "without attachments" -
a false statement about the archive. The evidence and the decisions are
in `docs/reports/attachment-evidence-and-import-plan-2026-12-06.md`; the
owner approved the import, `RUN_LOG` as a basis for `NONE_FOUND`, and
keeping "recorded, not delivered" separate from "with attachment".

FOUR STATES, NEVER MERGED
-------------------------
`attachment_state` distinguishes what a boolean would collapse:

* `FILE_AVAILABLE` - a delivered file, verified on disk (SHA-256 + size);
* `NOT_DELIVERED`  - SAP lists the attachment but its content repository
  refused to deliver it (measured: 2,023 FBL3N documents). It is NEITHER
  "with" NOR "without": SAP holds the link, the archive holds no bytes.
* `NONE_FOUND`     - the document was read and no attachment recorded;
* `UNKNOWN`        - the last read of the document failed.

A document with NO row has NO evidence at all (FBL1N@6400: none was
delivered). That absence is deliberate and is never written as
`NONE_FOUND`: "nobody looked" and "looked and found nothing" are
different facts about the archive.

HOW EACH STATE WAS ESTABLISHED IS STORED, NOT IMPLIED
-----------------------------------------------------
`evidence_basis` and `evidence_scope` record it, because the bases have
different strength and different coverage:

* `ATTACHMENT_MAPPING` - a per-document row in `Attachment_Mapping.csv`;
* `RUN_LOG` - the extraction tool's run log plus its code: the
  per-document final status was never delivered (the owner accepted this
  basis for `NONE_FOUND` on 2026-12-06, on condition it is shown);
* `LINK_AUDIT` - a read of SAP's link tables, not of the document.

`FB03_ATTACHMENT_LIST` covers GOS and ArchiveLink but NOT DMS (`DRAD`);
`GOS_ARCHIVELINK_DMS` covers all three. A filter result can therefore say
exactly what "none found" means for the dataset it came from.

KEYED TO THE PUBLISHED LINE-ITEM VERSION
----------------------------------------
`line_item_version_id` names the published `sap_fi.line_item` version the
evidence describes. A filter joins on it, so a re-published dataset does
not silently inherit evidence measured against a different version - it
has none until evidence is imported for it, and the API refuses the
filter rather than answering from the wrong population. GOS attachments
belong to the document HEADER, never a line item, so the key is the
document (company, number, fiscal year), not a line.

The unique key on (version, company, document, fiscal year) is NOT the
business-key uniqueness migration 0021 removed: that constraint was on
archived source rows, where legitimate duplicates exist. This table holds
one DERIVED verdict per document, and two verdicts for one document would
make the filter's counts double-count.

SECURITY, IDENTICAL TO `sap_fi.line_item`
-----------------------------------------
ENABLE + FORCE row-level security with the same company/source predicate
for SELECT and INSERT; SELECT for `sap_app`/`sap_reporting`; SELECT and
INSERT for `sap_worker`; NO role gets UPDATE or DELETE - evidence about
an immutable archive is itself immutable. Both tables carry `0030`'s
fencing trigger, so a write must declare its run's fencing token.
"""
from __future__ import annotations

from alembic import op

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | None = None
depends_on: str | None = None

#: The RLS predicate, verbatim from `sap_fi.line_item` (0027). Repeated
#: rather than shared through a function so `pg_policy` shows the
#: predicate itself, which is what an audit reads.
_SCOPE = """
    company_code = ANY (
        string_to_array(current_setting('app.company_codes', true), ',')
    )
    AND source_system = ANY (
        string_to_array(current_setting('app.source_systems', true), ',')
    )
"""


def _secure(table: str, short: str, sequence: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {short}_company_scope ON {table} "
        f"FOR SELECT USING ({_SCOPE})"
    )
    op.execute(
        f"CREATE POLICY {short}_insert_scope ON {table} "
        f"FOR INSERT WITH CHECK ({_SCOPE})"
    )
    op.execute(f"GRANT SELECT ON {table} TO sap_app, sap_reporting")
    op.execute(f"GRANT SELECT, INSERT ON {table} TO sap_worker")
    op.execute(f"GRANT USAGE, SELECT ON SEQUENCE {sequence} TO sap_worker")
    op.execute(
        f"CREATE TRIGGER trg_fence_{short} BEFORE INSERT OR UPDATE "
        f"ON {table} FOR EACH ROW EXECUTE FUNCTION "
        f"sap_config.assert_import_fence('import_run_id', 'column')"
    )


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE sap_fi.document_attachment_state (
            state_id                    bigserial PRIMARY KEY,
            t_code                      varchar(16)  NOT NULL,
            source_system               varchar(16)  NOT NULL,
            company_code                varchar(10)  NOT NULL,
            accounting_document_number  varchar(20)  NOT NULL,
            fiscal_year                 integer      NOT NULL,
            line_item_version_id        varchar(64)  NOT NULL
                REFERENCES sap_config.dataset_version (dataset_version_id),
            attachment_state            varchar(16)  NOT NULL,
            evidence_basis              varchar(24)  NOT NULL,
            evidence_scope              varchar(24)  NOT NULL,
            attachment_count            integer,
            import_run_id               varchar(64)  NOT NULL
                REFERENCES sap_config.import_run_claim (import_run_id),
            source_file_id              varchar(64)  NOT NULL,
            evidence_version            varchar(64)  NOT NULL,
            created_at  timestamptz NOT NULL DEFAULT now(),
            updated_at  timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT document_attachment_state_one_per_document
                UNIQUE (line_item_version_id, company_code,
                        accounting_document_number, fiscal_year),
            CONSTRAINT document_attachment_state_known_state
                CHECK (attachment_state IN ('FILE_AVAILABLE',
                       'NOT_DELIVERED', 'NONE_FOUND', 'UNKNOWN')),
            CONSTRAINT document_attachment_state_known_basis
                CHECK (evidence_basis IN ('ATTACHMENT_MAPPING',
                       'RUN_LOG', 'LINK_AUDIT')),
            CONSTRAINT document_attachment_state_known_scope
                CHECK (evidence_scope IN ('FB03_ATTACHMENT_LIST',
                       'GOS_ARCHIVELINK_DMS')),
            -- "None found" with a count would contradict itself; an
            -- unknown document has no count, because nobody read one.
            CONSTRAINT document_attachment_state_none_means_zero
                CHECK (attachment_state <> 'NONE_FOUND'
                       OR attachment_count = 0),
            CONSTRAINT document_attachment_state_unknown_has_no_count
                CHECK (attachment_state <> 'UNKNOWN'
                       OR attachment_count IS NULL),
            CONSTRAINT document_attachment_state_found_has_count
                CHECK (attachment_state NOT IN ('FILE_AVAILABLE',
                       'NOT_DELIVERED') OR attachment_count >= 1)
        )
        """
    )
    # The filter's EXISTS probes (version, company, document, year) -
    # the unique constraint's index serves it. This one serves the
    # per-state document counts the toolbar shows.
    op.execute(
        "CREATE INDEX document_attachment_state_version_state "
        "ON sap_fi.document_attachment_state "
        "(line_item_version_id, attachment_state)"
    )
    _secure(
        "sap_fi.document_attachment_state",
        "document_attachment_state",
        "sap_fi.document_attachment_state_state_id_seq",
    )

    op.execute(
        """
        CREATE TABLE sap_fi.document_attachment (
            attachment_id               bigserial PRIMARY KEY,
            t_code                      varchar(16)  NOT NULL,
            source_system               varchar(16)  NOT NULL,
            company_code                varchar(10)  NOT NULL,
            accounting_document_number  varchar(20)  NOT NULL,
            fiscal_year                 integer      NOT NULL,
            line_item_version_id        varchar(64)  NOT NULL
                REFERENCES sap_config.dataset_version (dataset_version_id),
            line_item_numbers           text,
            attachment_title            text         NOT NULL,
            attachment_type             varchar(64)  NOT NULL,
            attachment_created_date     date,
            created_by_user_id          varchar(64),
            availability                varchar(16)  NOT NULL,
            size_bytes                  bigint,
            content_sha256              char(64),
            archive_relative_path       text,
            sap_message                 text,
            import_run_id               varchar(64)  NOT NULL
                REFERENCES sap_config.import_run_claim (import_run_id),
            source_file_id              varchar(64)  NOT NULL,
            evidence_version            varchar(64)  NOT NULL,
            source_record_number        bigint       NOT NULL,
            created_at  timestamptz NOT NULL DEFAULT now(),
            updated_at  timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT document_attachment_known_availability
                CHECK (availability IN ('AVAILABLE', 'NOT_DELIVERED')),
            -- AVAILABLE is a claim about bytes, so it requires the three
            -- facts that prove them (owner section 7: verified file,
            -- integrity, source identity). A flag alone is not proof.
            CONSTRAINT document_attachment_available_is_proven
                CHECK (availability <> 'AVAILABLE'
                       OR (content_sha256 ~ '^[0-9a-f]{64}$'
                           AND size_bytes >= 0
                           AND archive_relative_path IS NOT NULL)),
            CONSTRAINT document_attachment_not_delivered_has_no_file
                CHECK (availability <> 'NOT_DELIVERED'
                       OR archive_relative_path IS NULL)
        )
        """
    )
    op.execute(
        "CREATE INDEX document_attachment_document "
        "ON sap_fi.document_attachment "
        "(line_item_version_id, company_code, accounting_document_number, "
        "fiscal_year)"
    )
    _secure(
        "sap_fi.document_attachment",
        "document_attachment",
        "sap_fi.document_attachment_attachment_id_seq",
    )

    op.execute(
        """
        COMMENT ON TABLE sap_fi.document_attachment_state IS
        'One DERIVED attachment verdict per archived document, per '
        'published line-item version. No row means no evidence was '
        'delivered - never "no attachment". Four states, never merged; '
        'evidence_basis and evidence_scope say how each was established.';
        """
    )
    op.execute(
        """
        COMMENT ON COLUMN sap_fi.document_attachment_state.attachment_state IS
        'FILE_AVAILABLE | NOT_DELIVERED (SAP lists it, the archive has no '
        'bytes) | NONE_FOUND (read, nothing recorded) | UNKNOWN (the last '
        'read failed). NOT_DELIVERED is neither with nor without.';
        """
    )
    op.execute(
        """
        COMMENT ON TABLE sap_fi.document_attachment IS
        'One row per attachment the archive records. AVAILABLE rows point '
        'at a file under Data/ (read-only, never copied) whose SHA-256 and '
        'size were verified at import. NOT_DELIVERED rows carry no file.';
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DO $$
        DECLARE n bigint;
        BEGIN
            SELECT (SELECT count(*) FROM sap_fi.document_attachment_state)
                 + (SELECT count(*) FROM sap_fi.document_attachment)
              INTO n;
            IF n > 0 THEN
                RAISE EXCEPTION
                    'refusing to drop the attachment evidence tables: they '
                    'hold % rows derived from a decommissioned SAP '
                    'system''s deliverables. Remove them deliberately first.',
                    n USING ERRCODE = 'restrict_violation';
            END IF;
        END $$;
        """
    )
    op.execute("DROP TABLE IF EXISTS sap_fi.document_attachment")
    op.execute("DROP TABLE IF EXISTS sap_fi.document_attachment_state")
