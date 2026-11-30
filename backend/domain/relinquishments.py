"""Capture signed surrender evidence independently from identity resolution."""
from pydantic import BaseModel, Field

from core.errors import DomainError
from domain import tickets


class Surrender(BaseModel):
    holder: str = Field(pattern=r"^[A-Z0-9-]{3,30}$")
    handover_code: str = Field(pattern=r"^[A-Z0-9-]{4,36}$")


def record(conn, pass_code, details, actor):
    row = tickets.get(conn, pass_code, lock=True)
    if row["stage"] != "issued" or row["holder"] != details.holder:
        raise DomainError(409, "Pass requires surrender by its original holder before entry")
    return conn.execute(
        "INSERT INTO relinquishments(pass,holder,handover_code,witnessed_by) VALUES (%s,%s,%s,%s) RETURNING *",
        (pass_code, details.holder, details.handover_code, actor),
    ).fetchone()


def current(conn, ticket):
    row = conn.execute(
        "SELECT * FROM relinquishments WHERE pass=%s AND holder=%s", (ticket["code"], ticket["holder"]),
    ).fetchone()
    return row
