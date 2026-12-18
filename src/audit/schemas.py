from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class AuditRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_type: str
    actor_id: str | None
    action: str
    reason: str
    amount: Decimal | None
    account_id: int | None
    wallet_id: int | None
    payment_id: int | None
    hold_id: int | None
    hold_created_id: int | None
    ledger_entry_id: int | None
    agent_ledger_entry_id: int | None
    details: str | None
    created_at: datetime
