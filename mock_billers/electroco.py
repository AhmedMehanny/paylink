"""ElectroCo mock: REST/JSON, fast, synchronous.

Run: uvicorn mock_billers.electroco:app --port 9001
"""
from decimal import Decimal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .common import Behavior, add_control

app = FastAPI(title="ElectroCo mock")
beh = Behavior()
add_control(app, beh)

BILLS = {"1001": ("Sara Ahmed", "350.00"), "1002": ("Omar Ali", "120.50")}
PAID: dict[str, dict] = {}


class Pay(BaseModel):
    reference: str
    meter_number: str
    amount: Decimal


@app.get("/bills/{meter}")
async def bill(meter: str):
    await beh.wait()
    if meter not in BILLS:
        raise HTTPException(404, "meter not found")
    name, amount = BILLS[meter]
    return {"meter_number": meter, "customer_name": name, "amount_due": amount}


@app.post("/payments")
async def pay(p: Pay):
    await beh.wait()
    if p.reference in PAID:  # idempotent on reference
        return PAID[p.reference]
    if beh.mode == "refuse":
        raise HTTPException(422, {"status": "REFUSED", "code": "E100"})
    PAID[p.reference] = {
        "status": "PAID",
        "reference": p.reference,
        "amount": str(p.amount),
    }
    return PAID[p.reference]


@app.get("/payments/{reference}")
async def status(reference: str):
    if reference not in PAID:
        raise HTTPException(404, "not found")
    return PAID[reference]


@app.get("/settlement")
def settlement():
    return {"payments": list(PAID.values())}
