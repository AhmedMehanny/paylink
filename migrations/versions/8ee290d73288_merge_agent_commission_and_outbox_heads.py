"""merge agent commission and outbox heads

Revision ID: 8ee290d73288
Revises: c7e4b1d2a903, d1a7c9e4f602
Create Date: 2026-12-18 02:53:41.230356

"""
from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = '8ee290d73288'
down_revision: str | Sequence[str] | None = ('c7e4b1d2a903', 'd1a7c9e4f602')
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Merge migration heads without changing the schema."""


def downgrade() -> None:
    """Unmerge migration heads without changing the schema."""
