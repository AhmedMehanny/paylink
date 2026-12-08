
"""ElectroCo V2 mock: REST/JSON with HMAC-SHA256 request signing.

Run: uvicorn mock_billers.electroco:app --port 9001
"""

import hashlib
import hmac
import json
import os

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ValidationError

from .common import Behavior, add_control

app = FastAPI(title="ElectroCo V2 mock")
beh = Behavior()
add_control(app, beh)

API_SECRET = os.getenv(
    "ELECTROCO_API_SECRET",
    "development-electroco-secret",
)

BILLS = {
    "1001": ("Sara Ahmed", "350.00"),
    "1002": ("Omar Ali", "120.50"),
}

PAID: dict[str, dict] = {}


class Pay(BaseModel):
    transaction_reference: str
    meter_id: str
    amount_piasters: int


def verify_signature(request: Request, body: bytes) -> None:
    version = request.headers.get("X-API-Version")
    supplied_signature = request.headers.get("X-ElectroCo-Signature")

    if version != "2":
        raise HTTPException(
            status_code=400,
            detail={"code": "E_VERSION", "message": "API version 2 required"},
        )

    if not supplied_signature:
        raise HTTPException(
            status_code=401,
            detail={"code": "E_SIGNATURE", "message": "Signature required"},
        )

    canonical = (
        f"{request.method.upper()}\n{request.url.path}\n".encode()
        + body
    )

    expected_signature = hmac.new(
        API_SECRET.encode("utf-8"),
        canonical,
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(supplied_signature, expected_signature):
        raise HTTPException(
            status_code=401,
            detail={"code": "E_SIGNATURE", "message": "Invalid signature"},
        )


@app.get("/bills/{meter}")
async def bill(meter: str, request: Request):
    body = await request.body()
    verify_signature(request, body)
    await beh.wait()

    if meter not in BILLS:
        raise HTTPException(404, "meter not found")

    name, amount = BILLS[meter]
    return {
        "meter_id": meter,
        "customer_name": name,
        "amount_due_piasters": int(
            __import__("decimal").Decimal(amount) * 100
        ),
    }


@app.post("/payments")
async def pay(request: Request):
    body = await request.body()
    verify_signature(request, body)
    await beh.wait()

    try:
        data = json.loads(body)
        payment = Pay(**data)
    except (json.JSONDecodeError, ValidationError, TypeError):
        raise HTTPException(
            status_code=422,
            detail={"code": "E_PAYLOAD", "message": "Invalid V2 payment payload"},
        )

    if set(data) != {
        "transaction_reference",
        "meter_id",
        "amount_piasters",
    }:
        raise HTTPException(
            status_code=422,
            detail={"code": "E_FIELDS", "message": "Invalid V2 field names"},
        )

    if payment.amount_piasters <= 0:
        raise HTTPException(
            status_code=422,
            detail={"code": "E_AMOUNT", "message": "Amount must be positive"},
        )

    reference = payment.transaction_reference

    if reference in PAID:
        return PAID[reference]

    if beh.mode == "refuse":
        raise HTTPException(
            status_code=422,
            detail={"code": "E100", "message": "Payment refused"},
        )

    PAID[reference] = {
        "status": "PAID",
        "transaction_reference": reference,
        "amount_piasters": payment.amount_piasters,
    }

    return PAID[reference]


@app.get("/payments/{reference}")
async def status(reference: str, request: Request):
    body = await request.body()
    verify_signature(request, body)
    await beh.wait()

    if reference not in PAID:
        raise HTTPException(
            status_code=404,
            detail={"code": "E_NOT_FOUND", "message": "Payment not found"},
        )

    return PAID[reference]


@app.get("/settlement")
async def settlement(request: Request):
    body = await request.body()
    verify_signature(request, body)
    await beh.wait()
    return {"payments": list(PAID.values())}
