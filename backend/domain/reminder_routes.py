"""Create shared reminder batches, pick up orders, and report arrival."""
from fastapi import APIRouter, Depends, Query

from core.access import allow
from core.db import transaction
from domain import reminders

router = APIRouter(prefix="/reminder-batches", tags=["Arrival reminders"])


@router.post("", status_code=201)
def create(body: reminders.Batch, _actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return reminders.create(conn, body)


@router.get("")
def index(_actor=Depends(allow())):
    with transaction() as conn:
        return reminders.list_batches(conn)


@router.get("/orders/{order_id}")
def order(order_id: int, _actor=Depends(allow())):
    with transaction() as conn:
        return reminders.order(conn, order_id)


@router.post("/orders/{order_id}/claim", status_code=201)
def claim_order(
    order_id: int, body: reminders.OrderClaim, actor=Depends(allow("operator", "admin"))
):
    with transaction() as conn:
        return reminders.claim_order(conn, order_id, body, actor["username"])


@router.get("/{code}")
def detail(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return reminders.detail(conn, code)


@router.get("/{code}/orders")
def orders(
    code: str,
    status: str | None = Query(default=None),
    _actor=Depends(allow()),
):
    with transaction() as conn:
        return reminders.orders(conn, code, status)


@router.post("/{code}/dispatch", status_code=201)
def dispatch(code: str, _actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return reminders.dispatch(conn, code)


@router.post("/{code}/claims", status_code=201)
def claim(code: str, body: reminders.Claim, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return reminders.claim(conn, code, body, actor["username"])


@router.post("/{code}/arrivals", status_code=201)
def arrive(code: str, body: reminders.Arrival, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return reminders.record_arrival(conn, code, body, actor["username"])
