"""add agent commission wallets and payment fields

Revision ID: d1a7c9e4f602
Revises: b06f8e3b4a3f
Depends on: c7e4b1d2a903
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d1a7c9e4f602"
down_revision: str | Sequence[str] | None = "b06f8e3b4a3f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = "c7e4b1d2a903"


agent_ledger_entry_type = postgresql.ENUM(
    "COMMISSION",
    name="agentledgerentrytype",
    create_type=False,
)


def upgrade() -> None:
    bind = op.get_bind()
    agent_ledger_entry_type.create(bind, checkfirst=True)

    op.add_column(
        "payments",
        sa.Column(
            "biller",
            sa.String(length=20),
            server_default="ElectroCo",
            nullable=False,
        ),
    )
    op.add_column(
        "payments",
        sa.Column("agent_id", sa.Integer(), nullable=True),
    )
    op.add_column(
        "payments",
        sa.Column(
            "commission_amount",
            sa.Numeric(precision=12, scale=2),
            server_default="0.00",
            nullable=False,
        ),
    )

    op.create_index(
        "ix_payments_agent_id",
        "payments",
        ["agent_id"],
        unique=False,
    )

    op.create_foreign_key(
        "fk_payments_agent_id_agents",
        "payments",
        "agents",
        ["agent_id"],
        ["id"],
    )

    op.create_table(
        "agent_wallets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("agent_id", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("agent_id"),
    )

    op.create_index(
        "ix_agent_wallets_id",
        "agent_wallets",
        ["id"],
        unique=False,
    )

    op.create_table(
        "agent_ledger_entries",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("agent_wallet_id", sa.Integer(), nullable=False),
        sa.Column("payment_id", sa.Integer(), nullable=False),
        sa.Column(
            "entry_type",
            agent_ledger_entry_type,
            nullable=False,
        ),
        sa.Column(
            "amount",
            sa.Numeric(precision=12, scale=2),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "amount > 0",
            name="ck_agent_ledger_amount_positive",
        ),
        sa.ForeignKeyConstraint(
            ["agent_wallet_id"],
            ["agent_wallets.id"],
        ),
        sa.ForeignKeyConstraint(
            ["payment_id"],
            ["payments.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "payment_id",
            name="uq_agent_commission_payment",
        ),
    )

    op.create_index(
        "ix_agent_ledger_entries_id",
        "agent_ledger_entries",
        ["id"],
        unique=False,
    )

    op.create_index(
        "ix_agent_ledger_entries_agent_wallet_id",
        "agent_ledger_entries",
        ["agent_wallet_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_agent_ledger_entries_agent_wallet_id",
        table_name="agent_ledger_entries",
    )
    op.drop_index(
        "ix_agent_ledger_entries_id",
        table_name="agent_ledger_entries",
    )
    op.drop_table("agent_ledger_entries")

    op.drop_index(
        "ix_agent_wallets_id",
        table_name="agent_wallets",
    )
    op.drop_table("agent_wallets")

    op.drop_constraint(
        "fk_payments_agent_id_agents",
        "payments",
        type_="foreignkey",
    )
    op.drop_index(
        "ix_payments_agent_id",
        table_name="payments",
    )
    op.drop_column("payments", "commission_amount")
    op.drop_column("payments", "agent_id")
    op.drop_column("payments", "biller")

    agent_ledger_entry_type.drop(
        op.get_bind(),
        checkfirst=True,
    )