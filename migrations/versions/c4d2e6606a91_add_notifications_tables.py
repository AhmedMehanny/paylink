"""add notifications and delivery attempts

Revision ID: c4d2e6606a91
Revises: a01a2c196ac6
Create Date: 2026-12-15 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "c4d2e6606a91"
down_revision: str | Sequence[str] | None = "a01a2c196ac6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


notification_channel = postgresql.ENUM(
    "SMS",
    "EMAIL",
    "PUSH",
    name="notification_channel",
    create_type=False,
)
notification_status = postgresql.ENUM(
    "PENDING",
    "SENT",
    "UNDELIVERED",
    name="notification_status",
    create_type=False,
)
notification_attempt_status = postgresql.ENUM(
    "SENT",
    "FAILED",
    name="notification_attempt_status",
    create_type=False,
)


def upgrade() -> None:
    bind = op.get_bind()
    notification_channel.create(bind, checkfirst=True)
    notification_status.create(bind, checkfirst=True)
    notification_attempt_status.create(bind, checkfirst=True)

    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("payment_id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("outcome", sa.String(length=20), nullable=False),
        sa.Column("channel", notification_channel, nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("status", notification_status, nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"]),
        sa.ForeignKeyConstraint(["payment_id"], ["payments.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "payment_id",
            "outcome",
            "channel",
            name="uq_notification_payment_outcome_channel",
        ),
    )
    op.create_index(op.f("ix_notifications_customer_id"), "notifications", ["customer_id"])
    op.create_index(op.f("ix_notifications_id"), "notifications", ["id"])
    op.create_index(op.f("ix_notifications_payment_id"), "notifications", ["payment_id"])

    op.create_table(
        "notification_attempts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("notification_id", sa.Integer(), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("status", notification_attempt_status, nullable=False),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("error_message", sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(
            ["notification_id"],
            ["notifications.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "notification_id",
            "attempt_number",
            name="uq_notification_attempt_number",
        ),
    )
    op.create_index(
        op.f("ix_notification_attempts_id"),
        "notification_attempts",
        ["id"],
    )
    op.create_index(
        op.f("ix_notification_attempts_notification_id"),
        "notification_attempts",
        ["notification_id"],
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_notification_attempts_notification_id"),
        table_name="notification_attempts",
    )
    op.drop_index(
        op.f("ix_notification_attempts_id"),
        table_name="notification_attempts",
    )
    op.drop_table("notification_attempts")
    op.drop_index(op.f("ix_notifications_payment_id"), table_name="notifications")
    op.drop_index(op.f("ix_notifications_id"), table_name="notifications")
    op.drop_index(op.f("ix_notifications_customer_id"), table_name="notifications")
    op.drop_table("notifications")

    bind = op.get_bind()
    notification_attempt_status.drop(bind, checkfirst=True)
    notification_status.drop(bind, checkfirst=True)
    notification_channel.drop(bind, checkfirst=True)
