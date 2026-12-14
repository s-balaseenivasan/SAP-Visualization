"""Create materials_management.me2m_attachment from the ME2M package's attachment manifest.

Revision ID: 0079
Revises: 0078

Owner 2026-12-09: "yes" to "import ME2M's attachment records into historical_data and
withhold the `firefox_2.exe` file from download". One row per row of
`Data/ME2M/metadata/me2m_attachment_metadata.csv` (GOS links of purchase orders,
vendors and materials): delivered files, saved note texts, URL entries and the links
SAP did not deliver - "not delivered" is never merged into "with attachment".

Rows belong to the PUBLISHED ME2M line-item version of their company
(`line_item_version_id`), so the SELECT policy shows them only while that version is
published, as for `financial_accounting.document_attachment`. A file row names its
path in the serving store `Attachments/` and its sha256; a row whose file must never
be served carries `download_withheld` with the reason.

RLS ENABLED and FORCED, the published-only SELECT policy, the INSERT policy, the fence
trigger and the grants, as `me2m`.

Reversibility: REVERSIBLE while empty. The downgrade drops the table and REFUSES if it
holds a row.

Large-table impact: NONE. The table is new (3,253 rows expected).
"""
from __future__ import annotations

from typing import Final

from alembic import op

revision = "0079"
down_revision = "0078"
branch_labels = None
depends_on = None

Q: Final = "materials_management.me2m_attachment"

COLUMN_COMMENT: Final[dict[str, str]] = {
    "line_item_version_id": "The PUBLISHED ME2M line-item version these links were checked against.",
    "object_category": "What the attachment is linked to in SAP: purchase order, vendor or material.",
    "object_key": "The linked object's key as delivered (purchase order number, vendor or material).",
    "sap_object_type": "SAP business object type of the linked object, a data value (BUS2012, LFA1, ...).",
    "entry_number": "The entry's number in SAP's attachment list of the object, as delivered.",
    "attachment_status": (
        "downloaded = file delivered; note_text_saved = the note's text saved as a file; "
        "listed = a URL, not a file; not_downloaded = SAP lists it, no bytes delivered "
        "(see status_reason). Never merged into 'with attachment'."
    ),
    "archive_relative_path": "Path of the file under the serving store Attachments/; NULL when no file.",
    "content_sha256": "sha256 of the file, re-measured from the store at import.",
    "linked_items_preview": (
        "Purchasing document items reached through the object, as 'PO/item; ...', the "
        "package's first 50 only: linked_item_count is the full count."
    ),
    "download_withheld": "TRUE = the file is kept as evidence but must never be served for download.",
}


def _literal(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _refuse_if_any_rows() -> None:
    op.execute(
        f"""
        DO $$
        DECLARE n bigint;
        BEGIN
            IF to_regclass('{Q}') IS NULL THEN RETURN; END IF;
            EXECUTE 'SELECT count(*) FROM {Q}' INTO n;
            IF n > 0 THEN
                RAISE EXCEPTION 'refusing to drop {Q}: it holds % rows of '
                    'archived attachment evidence', n USING ERRCODE = 'restrict_violation';
            END IF;
        END $$;
        """  # noqa: S608 - fixed constants only
    )


def upgrade() -> None:
    _refuse_if_any_rows()
    op.execute(f"""
CREATE TABLE {Q} (
    attachment_id          bigserial PRIMARY KEY,
    t_code                 varchar(20)  NOT NULL CHECK (t_code = 'ME2M'),
    source_system          varchar(20)  NOT NULL,
    company_code           varchar(4)   NOT NULL,
    line_item_version_id   varchar(64)  NOT NULL
        REFERENCES sap_config.dataset_version (dataset_version_id),
    import_run_id          varchar(64)  NOT NULL
        REFERENCES sap_config.import_run_claim (import_run_id),
    source_file_id         varchar(128) NOT NULL,
    evidence_version       varchar(64)  NOT NULL,
    source_record_number   bigint       NOT NULL CHECK (source_record_number > 0),
    object_category        varchar(20)  NOT NULL
        CHECK (object_category IN ('purchase order', 'vendor', 'material')),
    object_key             varchar(40)  NOT NULL,
    sap_object_type        varchar(20)  NOT NULL,
    entry_number           integer,
    attachment_status      varchar(20)  NOT NULL CHECK (attachment_status IN
        ('downloaded', 'note_text_saved', 'listed', 'not_downloaded')),
    attachment_kind        text         NOT NULL,
    attachment_title       text,
    created_by_user        varchar(64),
    created_on_date        date,
    archive_relative_path  text,
    size_bytes             bigint,
    content_sha256         char(64),
    status_reason          text,
    linked_item_count      integer      NOT NULL CHECK (linked_item_count >= 0),
    linked_document_count  integer      NOT NULL CHECK (linked_document_count >= 0),
    linked_items_preview   text,
    download_withheld      boolean      NOT NULL DEFAULT false,
    download_withheld_reason text,
    created_at             timestamptz  NOT NULL DEFAULT now(),
    CONSTRAINT me2m_attachment_file_is_proven CHECK (
        (attachment_status IN ('downloaded', 'note_text_saved'))
        = (archive_relative_path IS NOT NULL)
        AND (archive_relative_path IS NULL
             OR (content_sha256 ~ '^[0-9a-f]{{64}}$' AND size_bytes >= 0))),
    CONSTRAINT me2m_attachment_withheld_has_reason CHECK (
        NOT download_withheld OR download_withheld_reason IS NOT NULL),
    CONSTRAINT me2m_attachment_not_delivered_has_reason CHECK (
        attachment_status <> 'not_downloaded' OR status_reason IS NOT NULL)
)""")
    op.execute(f"ALTER TABLE {Q} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {Q} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY me2m_attachment_insert ON {Q} FOR INSERT WITH CHECK (true)")
    op.execute(
        f"CREATE POLICY me2m_attachment_published ON {Q} FOR SELECT USING ("  # noqa: S608 - fixed constant names only
        "line_item_version_id IN (SELECT dataset_version.dataset_version_id "
        "FROM sap_config.dataset_version WHERE dataset_version.state = 'PUBLISHED'))"
    )
    op.execute(f"GRANT SELECT ON {Q} TO sap_app, sap_reporting")
    op.execute(f"GRANT SELECT, INSERT ON {Q} TO sap_worker")
    op.execute(f"GRANT SELECT, USAGE ON SEQUENCE {Q}_attachment_id_seq TO sap_worker")
    op.execute(
        f"CREATE TRIGGER trg_fence_me2m_attachment BEFORE INSERT OR UPDATE ON {Q} "
        "FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence('import_run_id', 'column')"
    )
    op.execute(f"CREATE INDEX me2m_attachment_object ON {Q} "
               "(line_item_version_id, company_code, object_category, object_key)")
    op.execute(f"CREATE INDEX me2m_attachment_run ON {Q} (import_run_id)")
    op.execute(f"COMMENT ON TABLE {Q} IS " + _literal(
        "SAP T-Code ME2M - attachment evidence (GOS links of purchase orders, vendors and "
        "materials), companies 6400 and 1885, from the ME2M package's attachment manifest. "
        "Revision 0079. Read-only historical evidence."
    ))
    for name, text in COLUMN_COMMENT.items():
        op.execute(f"COMMENT ON COLUMN {Q}.{name} IS {_literal(text)}")


def downgrade() -> None:
    _refuse_if_any_rows()
    op.execute(f"DROP TABLE {Q}")
