"""AquaCo mock: SOAP-style XML, slow, rejects overpayment.

Run: uvicorn mock_billers.aquaco:app --port 9002
"""
from decimal import Decimal
from xml.etree import ElementTree

from fastapi import FastAPI, Request, Response

from .common import Behavior, add_control

app = FastAPI(title="AquaCo mock")
beh = Behavior()  # set delay 2-4 via /control for realistic behaviour
add_control(app, beh)

BILLS = {
    "W-77": ("Mona Hassan", Decimal("200.00")),
    "10002": ("Mona Hassan", Decimal("200.00")),
}
PAID: dict[str, str] = {}


def envelope(body: str) -> Response:
    xml = f"<Envelope><Body>{body}</Body></Envelope>"
    return Response(xml, media_type="text/xml")


def fault(code: str, message: str) -> Response:
    return envelope(
        f"<Fault><FaultCode>{code}</FaultCode>"
        f"<FaultString>{message}</FaultString></Fault>"
    )


@app.post("/soap")
async def soap(req: Request):
    await beh.wait()
    root = ElementTree.fromstring(await req.body())
    action = root.findtext(".//Action")
    if action == "Status":
        result = "PAID" if root.findtext(".//Ref") in PAID else "NOT_FOUND"
        return envelope(f"<StatusResponse><Result>{result}</Result></StatusResponse>")
    account = root.findtext(".//AccountNo")
    if account not in BILLS:
        return fault("A404", "account not found")
    name, due = BILLS[account]
    if action == "Inquiry":
        return envelope(
            f"<InquiryResponse><Name>{name}</Name><Due>{due}</Due></InquiryResponse>"
        )
    if action == "Pay":
        ref = root.findtext(".//Ref")
        amount = Decimal(root.findtext(".//Amount"))
        if beh.mode == "refuse":
            return fault("A500", "payment refused")
        if amount > due:
            return fault("A201", "amount exceeds bill")
        PAID[ref] = str(amount)
        return envelope(
            f"<PayResponse><Result>OK</Result><Ref>{ref}</Ref></PayResponse>"
        )
    return fault("A400", "unknown action")