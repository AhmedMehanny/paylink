"""Gateway re-export for the payments router."""

from src.billers.registry import get_gateway

__all__ = ["get_gateway"]
