from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from src.shared.database import Base


class AuditLog(Base):
    __tablename__ = "audit_logs"

    __table_args__ = (
        UniqueConstraint("ledger_entry_id", name="uq_audit_ledger_entry"),
        UniqueConstraint(
            "agent_ledger_entry_id",
            name="uq_audit_agent_ledger_entry",
        ),
        UniqueConstraint("hold_created_id", name="uq_audit_hold_created"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    actor_type: Mapped[str] = mapped_column(String(30), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    action: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    account_id: Mapped[int | None] = mapped_column(
        ForeignKey("customers.id", ondelete="RESTRICT"), index=True
    )
    wallet_id: Mapped[int | None] = mapped_column(
        ForeignKey("wallets.id", ondelete="RESTRICT"), index=True
    )
    payment_id: Mapped[int | None] = mapped_column(
        ForeignKey("payments.id", ondelete="RESTRICT"), index=True
    )
    hold_id: Mapped[int | None] = mapped_column(
        ForeignKey("holds.id", ondelete="RESTRICT"), index=True
    )
    hold_created_id: Mapped[int | None] = mapped_column(
        ForeignKey("holds.id", ondelete="RESTRICT")
    )
    ledger_entry_id: Mapped[int | None] = mapped_column(
        ForeignKey("ledger_entries.id", ondelete="RESTRICT")
    )
    agent_ledger_entry_id: Mapped[int | None] = mapped_column(
        ForeignKey("agent_ledger_entries.id", ondelete="RESTRICT")
    )
    details: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
