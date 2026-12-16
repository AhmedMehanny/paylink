from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.payments.models import Payment
from src.reconciliation.models import (
    ReconciliationItem,
    SettlementFile,
    SettlementRecord,
)


def get_settlement_file(
    db: Session, biller: str, settlement_date: date
) -> SettlementFile | None:
    return db.scalar(
        select(SettlementFile).where(
            SettlementFile.biller == biller,
            SettlementFile.settlement_date == settlement_date,
        )
    )


def create_settlement_file(db: Session, **fields) -> SettlementFile:
    settlement_file = SettlementFile(**fields)
    db.add(settlement_file)
    db.flush()
    return settlement_file


def create_settlement_record(db: Session, **fields) -> SettlementRecord:
    record = SettlementRecord(**fields)
    db.add(record)
    return record


def create_reconciliation_item(db: Session, **fields) -> ReconciliationItem:
    item = ReconciliationItem(**fields)
    db.add(item)
    return item


def get_payments(db: Session) -> list[Payment]:
    return db.scalars(select(Payment)).all()
