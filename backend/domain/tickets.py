"""Seat capacity and ownership before physical entry."""
from pydantic import BaseModel, Field

from core.errors import DomainError
from domain import rosters


class PassIssue(BaseModel):
    code: str = Field(pattern=r"^[A-Z0-9-]{3,30}$")
    holder: str = Field(pattern=r"^[A-Z0-9-]{3,30}$")


def get(conn, code, *, lock=False):
    sql = "SELECT * FROM admission_passes WHERE code=%s"
    ticket = conn.execute(sql + (" FOR UPDATE" if lock else ""), (code,)).fetchone()
    if ticket is None:
        raise DomainError(404, "Group pass not found")
    return ticket


def issue(conn, body):
    person = rosters.attendee(conn, body.holder)
    group = rosters.group(conn, person["show_group"], lock=True)
    tally = conn.execute(
        "SELECT count(*) AS n FROM admission_passes WHERE show_group=%s", (group["code"],),
    ).fetchone()["n"]
    if tally >= group["capacity"] or not person["eligible"]:
        raise DomainError(409, "Group capacity exhausted or attendee ineligible")
    return conn.execute(
        "INSERT INTO admission_passes(code,show_group,holder) VALUES (%s,%s,%s) RETURNING *",
        (body.code, group["code"], body.holder),
    ).fetchone()
