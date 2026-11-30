"""Issue a group pass and consume it at its assigned gate."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import gate, tickets

router = APIRouter(prefix="/passes", tags=["Gate admission"])


@router.post("", status_code=201)
def issue(body: tickets.PassIssue, _actor=Depends(allow("admin"))):
    with transaction() as conn:
        return tickets.issue(conn, body)


@router.get("/{code}")
def detail(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return tickets.get(conn, code)


@router.post("/{code}/entry", status_code=201)
def admit(code: str, body: gate.Entry, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return gate.admit(conn, code, body, actor["username"])


@router.get("/{code}/entry")
def entry(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return gate.lookup(conn, code)
