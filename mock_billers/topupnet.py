"""TopUpNet mock: async REST. Replies 'accepted', then POSTs a callback.

Run: uvicorn mock_billers.topupnet:app --port 9003
Extra control via POST /topup-control: callback_delay (seconds) and
duplicate_callback (bool).
"""
import asyncio

import httpx
from fastapi import BackgroundTasks, FastAPI
from pydantic import BaseModel

from .common import Behavior, add_control

app = FastAPI(title="TopUpNet mock")
beh = Behavior()
add_control(app, beh)

cfg = {"callback_delay": 1.0, "duplicate_callback": False}
SENT: list[dict] = []  # callbacks sent, for test assertions


class TopUp(BaseModel):
    reference: str
    phone_number: str
    amount: str
    callback_url: str


class Cfg(BaseModel):
    callback_delay: float = 1.0
    duplicate_callback: bool = False


@app.post("/topup-control")
def set_cfg(c: Cfg):
    cfg.update(c.model_dump())
    return cfg


async def send_callback(t: TopUp):
    await asyncio.sleep(cfg["callback_delay"])
    status = "failed" if beh.mode == "refuse" else "success"
    body = {"reference": t.reference, "status": status}
    times = 2 if cfg["duplicate_callback"] else 1
    async with httpx.AsyncClient() as client:
        for _ in range(times):
            SENT.append(body)
            try:
                await client.post(t.callback_url, json=body, timeout=5)
            except httpx.HTTPError:
                pass


@app.post("/topups", status_code=202)
async def topup(t: TopUp, background: BackgroundTasks):
    await beh.wait()
    background.add_task(send_callback, t)
    return {"status": "accepted", "reference": t.reference}