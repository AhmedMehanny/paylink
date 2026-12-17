"""add reconciliation tables

Revision ID: b06f8e3b4a3f
Revises: c4d2e6606a91
Create Date: 2026-12-16 14:45:07.146602

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "b06f8e3b4a3f"
down_revision: str | Sequence[str] | None = "c4d2e6606a91"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

reconciliation_result = postgresql.ENUM(
    "MATCHED",
    "STATUS_MISMATCH",
    "MISSING",
    "AMOUNT_MISMATCH",
    "UNMATCHED",
    "AUTO_COMPLETED",
    "AUTO_FAILED",
    name="reconciliation_result",
    create_type=False,
)
review_status = postgresql.ENUM(
    "OPEN",
    "REVIEWED",
    name="review_status",
    create_type=False,
)


def upgrade() -> None:
    bind = op.get_bind()
    reconciliation_result.create(bind, checkfirst=True)
    review_status.create(bind, checkfirst=True)

    op.create_table(
        "settlement_files",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("biller", sa.String(length=100), nullable=False),
        sa.Column("settlement_date", sa.Date(), nullable=False),
        sa.Column("cutoff", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_complete", sa.Boolean(), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "biller", "settlement_date", name="uq_settlement_biller_date"
        ),
    )
    op.create_index(
        op.f("ix_settlement_files_id"), "settlement_files", ["id"]
    )

    op.create_table(
        "settlement_records",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("settlement_file_id", sa.Integer(), nullable=False),
        sa.Column("external_reference", sa.String(length=64), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column(
            "transaction_date", sa.DateTime(timezone=True), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["settlement_file_id"],
            ["settlement_files.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "settlement_file_id",
            "external_reference",
            name="uq_settlement_record_reference",
        ),
    )
    op.create_index(
        op.f("ix_settlement_records_id"), "settlement_records", ["id"]
    )

    op.create_table(
        "reconciliation_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("settlement_file_id", sa.Integer(), nullable=False),
        sa.Column("payment_id", sa.Integer(), nullable=True),
        sa.Column("external_reference", sa.String(length=64), nullable=False),
        sa.Column("result", reconciliation_result, nullable=False),
        sa.Column("discrepancy_reason", sa.Text(), nullable=True),
        sa.Column("review_status", review_status, nullable=False),
        sa.Column("reviewed_by", sa.String(length=100), nullable=True),
        sa.Column("reviewed_reason", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["payment_id"], ["payments.id"]
        ),
        sa.ForeignKeyConstraint(
            ["settlement_file_id"],
            ["settlement_files.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "settlement_file_id",
            "external_reference",
            name="uq_reconciliation_file_reference",
        ),
    )
    op.create_index(
        op.f("ix_reconciliation_items_id"),
        "reconciliation_items",
        ["id"],
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_reconciliation_items_id"), table_name="reconciliation_items"
    )
    op.drop_table("reconciliation_items")
    op.drop_index(
        op.f("ix_settlement_records_id"), table_name="settlement_records"
    )
    op.drop_table("settlement_records")
    op.drop_index(
        op.f("ix_settlement_files_id"), table_name="settlement_files"
    )
    op.drop_table("settlement_files")

    bind = op.get_bind()
    review_status.drop(bind, checkfirst=True)
    reconciliation_result.drop(bind, checkfirst=True)
