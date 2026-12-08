"""merge payments and release ledger heads

Revision ID: b34cabbf96ef
Revises: 9aeec9699638, b5559afe8310
Create Date: 2026-12-08 22:08:58.696469

"""
from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = 'b34cabbf96ef'
down_revision: str | Sequence[str] | None = ('9aeec9699638', 'b5559afe8310')
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""


def downgrade() -> None:
    """Downgrade schema."""
