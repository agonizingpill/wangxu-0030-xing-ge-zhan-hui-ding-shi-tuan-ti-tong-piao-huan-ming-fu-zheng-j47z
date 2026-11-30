"""Surrender, replacement proposals and separate adjudication."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import relinquishments, transfer

router = APIRouter(tags=["Pass transfer"])


@router.post("/passes/{code}/surrender", status_code=201)
def surrender(code: str, body: relinquishments.Surrender, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return relinquishments.record(conn, code, body, actor["username"])


@router.post("/passes/{code}/transfers", status_code=201)
def propose(code: str, body: transfer.Proposal, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return transfer.propose(conn, code, body, actor["username"])


@router.post("/transfers/{ident}/confirm")
def confirm(ident: int, body: transfer.Attestation, actor=Depends(allow("admin"))):
    with transaction() as conn:
        return transfer.confirm(conn, ident, body, actor["username"])


@router.get("/transfers/{ident}")
def detail(ident: int, _actor=Depends(allow())):
    with transaction() as conn:
        return transfer.get(conn, ident)
