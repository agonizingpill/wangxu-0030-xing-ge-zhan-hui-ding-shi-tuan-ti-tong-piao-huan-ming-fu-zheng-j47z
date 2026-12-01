"""Compose timed-show admission, replacement, linkage, and physical entry."""
from fastapi import APIRouter

from domain import (
    comparison_routes,
    gate_routes,
    reminder_routes,
    roster_routes,
    transfer_routes,
)

router = APIRouter()
for part in (
    roster_routes,
    comparison_routes,
    transfer_routes,
    gate_routes,
    reminder_routes,
):
    router.include_router(part.router)
