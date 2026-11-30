"""Queue a synthetic identity check and inspect only comparative evidence."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from core.jobs import enqueue
from domain import comparisons, rosters
from domain.comparison_fields import ClaimIdentity

router = APIRouter(tags=["Identity comparison"])


@router.post("/groups/{group}/comparisons", status_code=202)
def queue(group: str, body: ClaimIdentity, _actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        rosters.group(conn, group)
        return enqueue(conn, "candidate_compare", {"group": group, "identity": body.model_dump(mode="json")})


@router.get("/comparisons/{comparison}")
def detail(comparison: int, _actor=Depends(allow())):
    with transaction() as conn:
        return comparisons.detail(conn, comparison)
