"""Group-limited replacement approvals with separate operator and supervisor."""
from pydantic import BaseModel, Field

from core.errors import DomainError
from domain import comparisons, relinquishments, rosters, tickets


class Proposal(BaseModel):
    incoming: str = Field(pattern=r"^[A-Z0-9-]{3,30}$")
    comparison: int = Field(gt=0)


class Attestation(BaseModel):
    checked_reference: str = Field(pattern=r"^[A-Z0-9-]{4,36}$")
    identity_confirmed: bool


def validate(conn, ticket, incoming, comparison):
    if ticket["stage"] != "issued" or relinquishments.current(conn, ticket) is None:
        raise DomainError(409, "Transfer requires an unused pass and signed original surrender")
    replacement = rosters.attendee(conn, incoming)
    if replacement["show_group"] != ticket["show_group"] or not replacement["eligible"]:
        raise DomainError(409, "Replacement is not eligible within the original timed group")
    if replacement["code"] == ticket["holder"]:
        raise DomainError(409, "Replacement must differ from the original holder")
    comparisons.require_candidate(conn, comparison, ticket["show_group"], incoming)
    if conn.execute("SELECT 1 FROM admission_passes WHERE holder=%s", (incoming,)).fetchone():
        raise DomainError(409, "Replacement already holds a group pass")
    if replacement["escort"]:
        escort = conn.execute(
            "SELECT 1 FROM admission_passes p WHERE p.holder=%s "
            "AND NOT EXISTS (SELECT 1 FROM relinquishments r WHERE r.pass=p.code AND r.holder=p.holder)",
            (replacement["escort"],),
        ).fetchone()
        if escort is None:
            raise DomainError(409, "Replacement requires an eligible companion with an active pass")


def propose(conn, pass_code, body, actor):
    ticket = tickets.get(conn, pass_code, lock=True)
    validate(conn, ticket, body.incoming, body.comparison)
    return conn.execute(
        "INSERT INTO seat_transfers(pass,outgoing,incoming,comparison,proposer) VALUES (%s,%s,%s,%s,%s) RETURNING *",
        (pass_code, ticket["holder"], body.incoming, body.comparison, actor),
    ).fetchone()


def get(conn, ident, *, lock=False):
    sql = "SELECT * FROM seat_transfers WHERE id=%s"
    item = conn.execute(sql + (" FOR UPDATE" if lock else ""), (ident,)).fetchone()
    if item is None:
        raise DomainError(404, "Seat transfer not found")
    return item


def confirm(conn, ident, body, actor):
    transfer = get(conn, ident, lock=True)
    ticket = tickets.get(conn, transfer["pass"], lock=True)
    rosters.group(conn, ticket["show_group"], lock=True)
    if transfer["stage"] != "proposed" or ticket["holder"] != transfer["outgoing"]:
        raise DomainError(409, "Transfer is stale or already decided")
    if transfer["proposer"] == actor or not body.identity_confirmed:
        raise DomainError(409, "A distinct supervisor must confirm actual identity evidence")
    validate(conn, ticket, transfer["incoming"], transfer["comparison"])
    conn.execute("UPDATE admission_passes SET holder=%s WHERE code=%s", (transfer["incoming"], ticket["code"]))
    return conn.execute(
        "UPDATE seat_transfers SET stage='confirmed',reviewer=%s,checked_reference=%s WHERE id=%s RETURNING *",
        (actor, body.checked_reference, ident),
    ).fetchone()
