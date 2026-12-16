from datetime import UTC, date, datetime
from decimal import Decimal
from enum import Enum

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import Enum as SQLAlchemyEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.shared.database import Base


class ReconciliationResult(str, Enum):
    MATCHED = "MATCHED"
    STATUS_MISMATCH = "STATUS_MISMATCH"
    MISSING = "MISSING"
    AMOUNT_MISMATCH = "AMOUNT_MISMATCH"
    UNMATCHED = "UNMATCHED"
    AUTO_COMPLETED = "AUTO_COMPLETED"
    AUTO_FAILED = "AUTO_FAILED"


class ReviewStatus(str, Enum):
    OPEN = "OPEN"
    REVIEWED = "REVIEWED"


def utcnow() -> datetime:
    return datetime.now(UTC)


class SettlementFile(Base):
    __tablename__ = "settlement_files"
    __table_args__ = (
        UniqueConstraint(
            "biller", "settlement_date", name="uq_settlement_biller_date"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    biller: Mapped[str] = mapped_column(String(100), nullable=False)
    settlement_date: Mapped[date] = mapped_column(Date, nullable=False)
    cutoff: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_complete: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    records: Mapped[list["SettlementRecord"]] = relationship(
        back_populates="settlement_file", cascade="all, delete-orphan"
    )
    items: Mapped[list["ReconciliationItem"]] = relationship(
        back_populates="settlement_file", cascade="all, delete-orphan"
    )


class SettlementRecord(Base):
    __tablename__ = "settlement_records"
    __table_args__ = (
        UniqueConstraint(
            "settlement_file_id",
            "external_reference",
            name="uq_settlement_record_reference",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    settlement_file_id: Mapped[int] = mapped_column(
        ForeignKey("settlement_files.id", ondelete="CASCADE"), nullable=False
    )
    external_reference: Mapped[str] = mapped_column(String(64), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    transaction_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    settlement_file: Mapped[SettlementFile] = relationship(back_populates="records")


class ReconciliationItem(Base):
    __tablename__ = "reconciliation_items"
    __table_args__ = (
        UniqueConstraint(
            "settlement_file_id",
            "external_reference",
            name="uq_reconciliation_file_reference",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    settlement_file_id: Mapped[int] = mapped_column(
        ForeignKey("settlement_files.id", ondelete="CASCADE"), nullable=False
    )
    payment_id: Mapped[int | None] = mapped_column(
        ForeignKey("payments.id"), nullable=True
    )
    external_reference: Mapped[str] = mapped_column(String(64), nullable=False)
    result: Mapped[ReconciliationResult] = mapped_column(
        SQLAlchemyEnum(ReconciliationResult, name="reconciliation_result"),
        nullable=False,
    )
    discrepancy_reason: Mapped[str | None] = mapped_column(Text)
    review_status: Mapped[ReviewStatus] = mapped_column(
        SQLAlchemyEnum(ReviewStatus, name="review_status"),
        nullable=False,
        default=ReviewStatus.OPEN,
    )
    reviewed_by: Mapped[str | None] = mapped_column(String(100))
    reviewed_reason: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    settlement_file: Mapped[SettlementFile] = relationship(back_populates="items")
