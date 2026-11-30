"""Publish group roster status without exposing linkage inputs."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import rosters

router = APIRouter(prefix="/groups", tags=["Show roster"])


@router.get("")
def show_groups(_actor=Depends(allow())):
    with transaction() as conn:
        return conn.execute("SELECT * FROM show_groups ORDER BY starts_at,code").fetchall()


@router.post("", status_code=201)
def register(body: rosters.Group, _actor=Depends(allow("admin"))):
    with transaction() as conn:
        return rosters.register_group(conn, body)


@router.post("/{group}/attendees", status_code=201)
def add_attendee(group: str, body: rosters.Attendee, _actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return rosters.register_person(conn, group, body)


@router.get("/{group}/attendees")
def roster(group: str, _actor=Depends(allow())):
    with transaction() as conn:
        return rosters.public_people(conn, group)
