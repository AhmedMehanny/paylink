"""Create append-only audit records."""

import sqlalchemy as sa
from alembic import op

revision = "f914ac2d7b60"
down_revision = "8ee290d73288"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("actor_type", sa.String(length=30), nullable=False),
        sa.Column("actor_id", sa.String(length=100)),
        sa.Column("action", sa.String(length=60), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2)),
        sa.Column(
            "account_id",
            sa.Integer(),
            sa.ForeignKey("customers.id", ondelete="RESTRICT"),
        ),
        sa.Column(
            "wallet_id",
            sa.Integer(),
            sa.ForeignKey("wallets.id", ondelete="RESTRICT"),
        ),
        sa.Column(
            "payment_id",
            sa.Integer(),
            sa.ForeignKey("payments.id", ondelete="RESTRICT"),
        ),
        sa.Column(
            "hold_id",
            sa.Integer(),
            sa.ForeignKey("holds.id", ondelete="RESTRICT"),
        ),
        sa.Column(
            "hold_created_id",
            sa.Integer(),
            sa.ForeignKey("holds.id", ondelete="RESTRICT"),
        ),
        sa.Column(
            "ledger_entry_id",
            sa.Integer(),
            sa.ForeignKey("ledger_entries.id", ondelete="RESTRICT"),
        ),
        sa.Column(
            "agent_ledger_entry_id",
            sa.Integer(),
            sa.ForeignKey("agent_ledger_entries.id", ondelete="RESTRICT"),
        ),
        sa.Column("details", sa.Text()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("ledger_entry_id", name="uq_audit_ledger_entry"),
        sa.UniqueConstraint(
            "agent_ledger_entry_id", name="uq_audit_agent_ledger_entry"
        ),
        sa.UniqueConstraint("hold_created_id", name="uq_audit_hold_created"),
    )
    op.create_index("ix_audit_logs_id", "audit_logs", ["id"])
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"])
    op.create_index("ix_audit_logs_account_id", "audit_logs", ["account_id"])
    op.create_index("ix_audit_logs_wallet_id", "audit_logs", ["wallet_id"])
    op.create_index("ix_audit_logs_payment_id", "audit_logs", ["payment_id"])
    op.create_index("ix_audit_logs_hold_id", "audit_logs", ["hold_id"])
    op.execute(
        """
        CREATE FUNCTION prevent_audit_log_mutation() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'audit_logs are append-only';
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER audit_logs_append_only
        BEFORE UPDATE OR DELETE ON audit_logs
        FOR EACH ROW EXECUTE FUNCTION prevent_audit_log_mutation()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS audit_logs_append_only ON audit_logs")
    op.execute("DROP FUNCTION IF EXISTS prevent_audit_log_mutation()")
    op.drop_table("audit_logs")
