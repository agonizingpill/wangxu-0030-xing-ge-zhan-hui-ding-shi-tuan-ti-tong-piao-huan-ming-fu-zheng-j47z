"""Single-use physical entry tied to current holder and companion attendance."""
from datetime import timedelta

from pydantic import AwareDatetime, BaseModel, Field

from core.errors import DomainError
from domain import relinquishments, reminders, rosters, tickets, timetable


class Entry(BaseModel):
    holder: str = Field(pattern=r"^[A-Z0-9-]{3,30}$")
    gate: str = Field(pattern=r"^[A-Z0-9-]{3,24}$")
    scanned_at: AwareDatetime


def admit(conn, pass_code, body, actor):
    ticket = tickets.get(conn, pass_code, lock=True)
    group = rosters.group(conn, ticket["show_group"], lock=True)
    if ticket["stage"] != "issued" or ticket["holder"] != body.holder or relinquishments.current(conn, ticket):
        raise DomainError(409, "Pass is spent, surrendered or does not name this holder")
    opens = group["starts_at"] - timetable.OPENS_BEFORE
    closes = group["starts_at"] + timetable.CLOSES_AFTER
    if body.gate != group["gate"] or not opens <= body.scanned_at <= closes:
        raise DomainError(409, "Wrong entry gate or outside timetable")
    person = rosters.attendee(conn, body.holder)
    if person["escort"]:
        companion = conn.execute(
            "SELECT scanned_at FROM gate_entries WHERE attendee=%s AND gate=%s",
            (person["escort"], body.gate),
        ).fetchone()
        if companion is None or not timedelta(0) <= body.scanned_at - companion["scanned_at"] <= timedelta(minutes=5):
            raise DomainError(409, "Required companion has not checked in within five minutes")
    conn.execute("UPDATE admission_passes SET stage='admitted' WHERE code=%s", (pass_code,))
    entry = conn.execute(
        "INSERT INTO gate_entries(pass,attendee,gate,scanned_at,scanner) VALUES (%s,%s,%s,%s,%s) RETURNING *",
        (pass_code, body.holder, body.gate, body.scanned_at, actor),
    ).fetchone()
    reminders.note_gate_entry(conn, body.holder, body.scanned_at, actor)
    return entry


def lookup(conn, code):
    row = conn.execute("SELECT * FROM gate_entries WHERE pass=%s", (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Pass has no verified gate entry")
    return row
