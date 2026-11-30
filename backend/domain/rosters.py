"""Program groups and their roster entries."""
from pydantic import AwareDatetime, BaseModel, Field

from core.errors import DomainError


class Group(BaseModel):
    code: str = Field(pattern=r"^[A-Z0-9-]{3,30}$")
    programme: str = Field(min_length=3, max_length=100)
    gate: str = Field(pattern=r"^[A-Z0-9-]{3,24}$")
    starts_at: AwareDatetime
    capacity: int = Field(ge=1, le=100)


class Attendee(BaseModel):
    code: str = Field(pattern=r"^[A-Z0-9-]{3,30}$")
    name: str = Field(min_length=2, max_length=80)
    origin: str = Field(min_length=2, max_length=60)
    contact_suffix: str = Field(pattern=r"^[0-9]{4}$")
    escort: str | None = Field(default=None, max_length=30)


def group(conn, code, *, lock=False):
    sql = "SELECT * FROM show_groups WHERE code=%s"
    row = conn.execute(sql + (" FOR UPDATE" if lock else ""), (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Timed group not found")
    return row


def attendee(conn, code, *, lock=False):
    sql = "SELECT * FROM attendees WHERE code=%s"
    row = conn.execute(sql + (" FOR UPDATE" if lock else ""), (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Attendee not found")
    return row


def register_group(conn, body):
    return conn.execute(
        "INSERT INTO show_groups(code,programme,gate,starts_at,capacity) VALUES(%s,%s,%s,%s,%s) RETURNING *",
        (body.code, body.programme, body.gate, body.starts_at, body.capacity),
    ).fetchone()


def register_person(conn, group_code, body):
    group(conn, group_code, lock=True)
    if body.escort:
        escort = attendee(conn, body.escort)
        if escort["show_group"] != group_code or escort["escort"] is not None:
            raise DomainError(409, "Companion must be a direct eligible attendee in the same group")
    return conn.execute(
        "INSERT INTO attendees(code,show_group,name,origin,contact_suffix,escort) VALUES (%s,%s,%s,%s,%s,%s) RETURNING *",
        (body.code, group_code, body.name, body.origin, body.contact_suffix, body.escort),
    ).fetchone()


def public_people(conn, group_code):
    group(conn, group_code)
    return conn.execute(
        "SELECT code,show_group,eligible,escort FROM attendees WHERE show_group=%s ORDER BY code", (group_code,),
    ).fetchall()
