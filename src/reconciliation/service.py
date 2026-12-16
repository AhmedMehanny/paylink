import csv
import re
from collections.abc import Iterable
from datetime import UTC, date, datetime
from decimal import Decimal
from io import StringIO

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.payments import service as payment_service
from src.payments.models import Payment, PaymentStatus
from src.reconciliation import repository
from src.reconciliation.exceptions import (
    InvalidSettlementError,
    SettlementAlreadyExistsError,
)
from src.reconciliation.models import (
    ReconciliationItem,
    ReconciliationResult,
    ReviewStatus,
)
from src.reconciliation.schemas import ReconciliationDecision, SettlementRecordInput

CSV_HEADERS = ("external_reference", "amount", "transaction_date")
_CSV_AMOUNT = re.compile(r"^-?\d+\.\d{2}$")


def parse_settlement_csv(content: bytes | str) -> list[SettlementRecordInput]:
    """Parse and validate settlement CSV content before any database writes."""
    try:
        text = content.decode("utf-8-sig") if isinstance(content, bytes) else content
    except UnicodeDecodeError as exc:
        raise InvalidSettlementError("Settlement file must be UTF-8 CSV") from exc

    try:
        reader = csv.DictReader(StringIO(text))
        if tuple(reader.fieldnames or ()) != CSV_HEADERS:
            raise InvalidSettlementError(
                "Settlement CSV header must be " + ",".join(CSV_HEADERS)
            )
        rows = []
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise InvalidSettlementError("Settlement CSV row has wrong columns")
            amount_text = row["amount"].strip()
            if not _CSV_AMOUNT.fullmatch(amount_text):
                raise InvalidSettlementError(
                    "Settlement amounts must be decimal values with two places"
                )
            amount = Decimal(amount_text)
            if amount < 0:
                raise InvalidSettlementError(
                    "Settlement amounts cannot be negative"
                )
            try:
                transaction_date = datetime.fromisoformat(
                    row["transaction_date"].strip()
                )
            except ValueError as exc:
                raise InvalidSettlementError(
                    "Settlement transaction date must be ISO datetime"
                ) from exc
            if transaction_date.tzinfo is None or transaction_date.utcoffset() is None:
                raise InvalidSettlementError(
                    "Settlement transaction dates must include a timezone offset"
                )
            rows.append(
                SettlementRecordInput(
                    external_reference=row["external_reference"].strip(),
                    amount=amount,
                    transaction_date=transaction_date,
                )
            )
        return _validate_rows(rows)
    except InvalidSettlementError:
        raise
    except (csv.Error, ValueError) as exc:
        raise InvalidSettlementError("Settlement CSV is invalid") from exc


def match_settlement_records(
    payments: Iterable[Payment],
    records: Iterable[SettlementRecordInput],
    *,
    cutoff: datetime,
    is_complete: bool,
) -> list[ReconciliationDecision]:
    """Match settlement rows to payments without reading or changing a database."""
    payments_by_reference = {
        payment.external_reference: payment for payment in payments
    }
    decisions = []
    seen_references = set()
    for record in records:
        seen_references.add(record.external_reference)
        payment = payments_by_reference.get(record.external_reference)
        if payment is None:
            decisions.append(
                ReconciliationDecision(
                    payment_id=None,
                    external_reference=record.external_reference,
                    result=ReconciliationResult.UNMATCHED,
                )
            )
            continue

        if _as_utc(payment.created_at) > _as_utc(cutoff):
            continue

        reason = None
        if payment.status in (PaymentStatus.FAILED, PaymentStatus.REFUNDED):
            reason = (
                f"PayLink status is {payment.status.value}; PayLink amount "
                f"{payment.bill_amount:.2f}; file amount {record.amount:.2f}"
            )
            result = ReconciliationResult.STATUS_MISMATCH
        elif Decimal(payment.bill_amount) != record.amount:
            reason = (
                f"Amount mismatch: payment bill amount "
                f"{payment.bill_amount:.2f}, file amount {record.amount:.2f}"
            )
            result = ReconciliationResult.AMOUNT_MISMATCH
        elif payment.status == PaymentStatus.UNKNOWN:
            result = ReconciliationResult.AUTO_COMPLETED
        elif payment.status == PaymentStatus.COMPLETED:
            result = ReconciliationResult.MATCHED
        else:
            reason = (
                f"PayLink status is {payment.status.value}; PayLink amount "
                f"{payment.bill_amount:.2f}; file amount {record.amount:.2f}"
            )
            result = ReconciliationResult.STATUS_MISMATCH
        decisions.append(
            ReconciliationDecision(
                payment_id=payment.id,
                external_reference=record.external_reference,
                result=result,
                discrepancy_reason=reason,
            )
        )

    if is_complete:
        for payment in payments_by_reference.values():
            if (
                payment.external_reference in seen_references
                or _as_utc(payment.created_at) > _as_utc(cutoff)
            ):
                continue
            if payment.status == PaymentStatus.UNKNOWN:
                decisions.append(
                    ReconciliationDecision(
                        payment_id=payment.id,
                        external_reference=payment.external_reference,
                        result=ReconciliationResult.AUTO_FAILED,
                        discrepancy_reason=(
                            "Unknown payment is absent from a complete "
                            "settlement file"
                        ),
                    )
                )
            elif payment.status == PaymentStatus.COMPLETED:
                decisions.append(
                    ReconciliationDecision(
                        payment_id=payment.id,
                        external_reference=payment.external_reference,
                        result=ReconciliationResult.MISSING,
                        discrepancy_reason=(
                            "Completed payment is absent from the "
                            "settlement file"
                        ),
                    )
                )

    return decisions


def process_settlement(
    db: Session,
    *,
    biller: str,
    settlement_date: date,
    cutoff: datetime,
    is_complete: bool,
    rows: Iterable[SettlementRecordInput | dict],
) -> list[ReconciliationItem]:
    normalized_rows = _validate_rows(rows)
    if repository.get_settlement_file(db, biller, settlement_date):
        raise SettlementAlreadyExistsError(
            "A settlement file already exists for this biller and date"
        )

    try:
        settlement_file = repository.create_settlement_file(
            db,
            biller=biller,
            settlement_date=settlement_date,
            cutoff=cutoff,
            is_complete=is_complete,
        )
        for row in normalized_rows:
            repository.create_settlement_record(
                db,
                settlement_file_id=settlement_file.id,
                external_reference=row.external_reference,
                amount=row.amount,
                transaction_date=row.transaction_date,
            )

        decisions = match_settlement_records(
            repository.get_payments(db),
            normalized_rows,
            cutoff=cutoff,
            is_complete=is_complete,
        )
        items = [
            repository.create_reconciliation_item(
                db,
                settlement_file_id=settlement_file.id,
                payment_id=decision.payment_id,
                external_reference=decision.external_reference,
                result=decision.result,
                discrepancy_reason=decision.discrepancy_reason,
                review_status=ReviewStatus.OPEN,
            )
            for decision in decisions
        ]
        for decision in decisions:
            if decision.result == ReconciliationResult.AUTO_COMPLETED:
                payment_service.resolve_unknown_as_completed(
                    db, decision.payment_id
                )
            elif decision.result == ReconciliationResult.AUTO_FAILED:
                payment_service.resolve_unknown_as_failed(
                    db,
                    decision.payment_id,
                    decision.discrepancy_reason,
                )
        db.commit()
        return items
    except IntegrityError as exc:
        db.rollback()
        raise SettlementAlreadyExistsError(
            "A settlement file already exists for this biller and date"
        ) from exc
    except Exception:
        db.rollback()
        raise


def _validate_rows(
    rows: Iterable[SettlementRecordInput | dict],
) -> list[SettlementRecordInput]:
    try:
        normalized = [
            row
            if isinstance(row, SettlementRecordInput)
            else SettlementRecordInput.model_validate(row)
            for row in rows
        ]
    except Exception as exc:
        raise InvalidSettlementError("Settlement contains an invalid row") from exc

    references = [row.external_reference for row in normalized]
    if len(references) != len(set(references)):
        raise InvalidSettlementError(
            "Settlement contains duplicate external references"
        )
    for row in normalized:
        if row.amount < 0:
            raise InvalidSettlementError("Settlement amounts cannot be negative")
        if (
            row.transaction_date.tzinfo is None
            or row.transaction_date.utcoffset() is None
        ):
            raise InvalidSettlementError(
                "Settlement transaction dates must include a timezone offset"
            )
    return normalized


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
