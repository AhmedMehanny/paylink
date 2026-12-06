"""Failure control shared by all mocks.

POST /control {"mode": "ok|refuse|silent", "delay": 0}
"""

import asyncio

from fastapi import FastAPI
from pydantic import BaseModel


class Behavior:
    def __init__(self, delay: float = 0.0):
        self.mode = "ok"
        self.delay = delay

    async def wait(self):
        # "silent" simulates a biller that does not answer within the timeout
        seconds = max(self.delay, 12) if self.mode == "silent" else self.delay
        await asyncio.sleep(seconds)
class Control(BaseModel):
    mode: str = "ok"
    delay: float = 0.0


def add_control(app: FastAPI, behavior: Behavior):
    @app.post("/control")
    def control(c: Control):
        behavior.mode = c.mode
        behavior.delay = c.delay
        return {"mode": behavior.mode, "delay": behavior.delay}

    @app.get("/health")
    def health():
        return {"status": "up"}
