"""add release ledger entry type

Revision ID: b5559afe8310
Revises: a0b13ea40898
"""

from alembic import op

# revision identifiers, used by Alembic.
revision = "b5559afe8310"
down_revision = "a0b13ea40898"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TYPE ledgerentrytype ADD VALUE IF NOT EXISTS 'RELEASE'"
    )


def downgrade() -> None:
    # PostgreSQL does not directly support removing an enum value.
    pass