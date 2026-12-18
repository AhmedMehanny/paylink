import json
import re
from contextvars import ContextVar, Token
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class AuditActor:
    actor_type: str
    actor_id: str | None
    reason: str | None = None


_current_actor: ContextVar[AuditActor | None] = ContextVar(
    "paylink_audit_actor", default=None
)


def current_actor() -> AuditActor | None:
    return _current_actor.get()


def set_current_actor(actor: AuditActor | None) -> Token:
    return _current_actor.set(actor)


def reset_current_actor(token: Token) -> None:
    _current_actor.reset(token)


def _read_actor(scope: dict[str, Any], body: bytes) -> AuditActor | None:
    method = scope.get("method", "").upper()
    path = scope.get("path", "")
    if method != "POST":
        return None

    try:
        payload = json.loads(body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        payload = {}

    top_up = re.fullmatch(r"/accounts/(\d+)/top-up", path)
    if top_up:
        if payload.get("channel") == "agent_cash" and payload.get("agent_id"):
            return AuditActor(
                "agent",
                str(payload["agent_id"]),
                "Agent cash top-up",
            )
        return AuditActor("customer", top_up.group(1), "Wallet top-up")

    if path == "/payments":
        if payload.get("agent_id"):
            return AuditActor(
                "agent",
                str(payload["agent_id"]),
                "Agent initiated bill payment",
            )
        customer_id = payload.get("customer_id")
        return AuditActor(
            "customer",
            str(customer_id) if customer_id is not None else None,
            "Customer initiated bill payment",
        )

    if path == "/payments/topupnet/callback":
        return AuditActor("biller", "TopUpNet", "Biller callback")

    if path == "/payments/retry-unknown" or path == "/payments/reconcile-sent":
        return AuditActor("system", None, "Automated payment reconciliation")

    if re.fullmatch(r"/reconciliation/items/\d+/review", path):
        reviewer = payload.get("reviewer")
        return AuditActor(
            "support",
            str(reviewer) if reviewer is not None else None,
            payload.get("reason"),
        )

    return None


class AuditActorMiddleware:
    """Propagate request-asserted actor context to synchronous DB listeners."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = scope.get("method", "").upper()
        if method != "POST" or not path.startswith(
            ("/accounts/", "/payments", "/reconciliation/items/")
        ):
            await self.app(scope, receive, send)
            return

        chunks: list[bytes] = []
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunks.append(message.get("body", b""))
            if not message.get("more_body", False):
                break
        body = b"".join(chunks)
        actor = _read_actor(scope, body)
        token = _current_actor.set(actor)
        replayed = False

        async def replay_receive():
            nonlocal replayed
            if not replayed:
                replayed = True
                return {
                    "type": "http.request",
                    "body": body,
                    "more_body": False,
                }
            return {"type": "http.disconnect"}

        try:
            await self.app(scope, replay_receive, send)
        finally:
            _current_actor.reset(token)
