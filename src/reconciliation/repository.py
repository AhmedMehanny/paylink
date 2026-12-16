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


def get_settlement_file_by_id(db: Session, settlement_file_id: int):
    return db.get(SettlementFile, settlement_file_id)


def get_settlement_records_for_file(
    db: Session, settlement_file_id: int
) -> list[SettlementRecord]:
    return db.scalars(
        select(SettlementRecord).where(
            SettlementRecord.settlement_file_id == settlement_file_id
        )
    ).all()


def get_reconciliation_items_for_file(
    db: Session, settlement_file_id: int
) -> list[ReconciliationItem]:
    return db.scalars(
        select(ReconciliationItem)
        .where(ReconciliationItem.settlement_file_id == settlement_file_id)
        .order_by(ReconciliationItem.id)
    ).all()


def get_reconciliation_item(db: Session, item_id: int) -> ReconciliationItem | None:
    return db.get(ReconciliationItem, item_id)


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
