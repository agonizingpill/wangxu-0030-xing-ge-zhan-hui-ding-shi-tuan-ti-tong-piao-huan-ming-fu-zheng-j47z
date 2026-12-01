"""Risk-ranked arrival reminders sharing one slot pool across timed groups.

A batch owns a fixed number of reminder slots for several timed groups.  A
slot is held from the moment an order is dispatched (``pending``) until that
order is picked up (``claimed``; claimed orders keep holding their slot) or
withdrawn because the companion turned up before it was picked up.  When a
pending order is withdrawn its slot is immediately offered to the next
companion in the risk ranking.  A companion holds at most one open order
across every batch, so retrying a claim returns the original order instead of
committing a second slot.

Risk is the estimated probability that a ticket-holding companion has not
arrived when the session opens.  It is learned from the ticket and check-in
records of finished sessions: a session with no scan at or before its opening
is an absence, and a late scan is still an absence at opening, placed on the
timeline by its scan time.  Records are grouped by normalized name and origin
so a returning visitor accumulates evidence across sessions.  Per-person rates
are smoothed towards the gate rate, which is itself smoothed towards the
pooled base rate with Laplace-style pseudocounts.
"""
from collections import Counter

from pydantic import AwareDatetime, BaseModel, Field

from core.errors import DomainError
from domain import comparison_fields, rosters, timetable

ORDER_FIELDS = (
    "id,batch,companion,show_group,pass,risk,risk_rank,status,"
    "claim_gate,claimed_by,claimed_at,withdrawn_at,withdraw_reason,created_at"
)
PRIOR_STRENGTH = 3.0
ROUTE_BATCH = "reminder-batch"


class Batch(BaseModel):
    code: str = Field(pattern=r"^[A-Z0-9-]{3,30}$")
    slots: int = Field(ge=1, le=500)
    groups: list[str] = Field(min_length=1, max_length=50)


class Claim(BaseModel):
    companion: str = Field(pattern=r"^[A-Z0-9-]{3,30}$")
    gate: str = Field(pattern=r"^[A-Z0-9-]{3,24}$")


class OrderClaim(BaseModel):
    gate: str = Field(pattern=r"^[A-Z0-9-]{3,24}$")


class Arrival(BaseModel):
    companion: str = Field(pattern=r"^[A-Z0-9-]{3,30}$")
    scanned_at: AwareDatetime


def _batch(conn, code, *, lock=False):
    sql = "SELECT * FROM reminder_batches WHERE code=%s"
    row = conn.execute(sql + (" FOR UPDATE" if lock else ""), (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Reminder batch not found")
    return row


def _groups(conn, code):
    return [
        row["show_group"]
        for row in conn.execute(
            "SELECT show_group FROM reminder_batch_groups WHERE batch=%s ORDER BY show_group",
            (code,),
        )
    ]


def _lock_claim(conn, companion):
    """Serialise competing pick-ups for one companion across every batch.

    Taken before any batch row lock so the two request paths cannot deadlock.
    """
    conn.execute(
        "SELECT pg_advisory_xact_lock(hashtext(%s), hashtext(%s))",
        (ROUTE_BATCH, companion),
    )


def arrived(conn, companion):
    """A companion has arrived once a gate or explicit record says so."""
    return conn.execute(
        "SELECT 1 FROM reminder_arrivals WHERE companion=%s "
        "UNION ALL "
        "SELECT 1 FROM gate_entries WHERE attendee=%s",
        (companion, companion),
    ).fetchone() is not None


CANDIDATE_SQL = """
    SELECT p.code AS pass, p.holder AS companion, p.show_group,
           g.gate, g.starts_at, a.name, a.origin, a.contact_suffix
    FROM admission_passes p
    JOIN show_groups g ON g.code=p.show_group
    JOIN attendees a ON a.code=p.holder
    WHERE p.show_group = ANY(%s)
      AND p.stage = 'issued'
      AND a.eligible
      AND EXISTS (SELECT 1 FROM attendees e WHERE e.escort=p.holder AND e.eligible)
      AND NOT EXISTS (
          SELECT 1 FROM relinquishments r
          WHERE r.pass=p.code AND r.holder=p.holder
      )
      AND NOT EXISTS (SELECT 1 FROM gate_entries ge WHERE ge.pass=p.code)
      AND NOT EXISTS (SELECT 1 FROM reminder_arrivals ra WHERE ra.companion=p.holder)
"""


def _candidates(conn, groups):
    return conn.execute(CANDIDATE_SQL, (groups,)).fetchall()


def _candidate(conn, groups, companion):
    return conn.execute(
        CANDIDATE_SQL + " AND p.holder=%s", (groups, companion)
    ).fetchone()


def _risk_index(conn):
    """Smoothed probability that a ticket-holding companion misses opening.

    History is the ticket and check-in record of sessions that have already
    finished.  A companion's session counts as a miss when no entry was
    scanned by the opening instant; a late scan is still a miss at opening
    and its timestamp only orders the person on the timeline.  Because a pass
    belongs to one holder code, records are grouped by normalized name + origin
    so repeat visitors accumulate evidence across sessions.
    """
    rows = conn.execute(
        """
        SELECT a.name, a.origin, a.contact_suffix, g.gate,
               (
                   SELECT min(e.scanned_at) FROM gate_entries e
                   WHERE e.pass=p.code
               ) AS scanned_at,
               g.starts_at
        FROM admission_passes p
        JOIN show_groups g ON g.code=p.show_group
        JOIN attendees a ON a.code=p.holder
        WHERE g.starts_at <= now() - %s
          AND a.eligible
          AND EXISTS (SELECT 1 FROM attendees e WHERE e.escort=p.holder)
          AND NOT EXISTS (
              SELECT 1 FROM relinquishments r
              WHERE r.pass=p.code AND r.holder=p.holder
          )
        """,
        (timetable.CLOSES_AFTER,),
    ).fetchall()
    trials = Counter()
    missing = Counter()
    gate_trials = Counter()
    gate_missing = Counter()
    for row in rows:
        person = _person(row)
        absent = row["scanned_at"] is None or row["scanned_at"] > row["starts_at"]
        trials[person] += 1
        gate_trials[row["gate"]] += 1
        if absent:
            missing[person] += 1
            gate_missing[row["gate"]] += 1
    base = (sum(missing.values()) + 1.0) / (len(rows) + 2.0)

    def probability(row, gate):
        person = _person(row)
        gate_rate = (gate_missing[gate] + PRIOR_STRENGTH * base) / (
            gate_trials[gate] + PRIOR_STRENGTH
        )
        return (missing[person] + PRIOR_STRENGTH * gate_rate) / (
            trials[person] + PRIOR_STRENGTH
        )

    return probability


def _person(row):
    """Identity key for accumulating a returning visitor's history."""
    return (
        comparison_fields.normalize(row["name"]),
        comparison_fields.normalize(row["origin"]),
        row["contact_suffix"],
    )


def _ranking(conn, groups):
    probability = _risk_index(conn)
    ranked = [
        {**row, "risk": probability(row, row["gate"])}
        for row in _candidates(conn, groups)
    ]
    ranked.sort(key=lambda item: (-item["risk"], item["starts_at"], item["companion"]))
    for position, item in enumerate(ranked, start=1):
        item["risk_rank"] = position
    return ranked


def _open_count(conn, batch):
    return conn.execute(
        "SELECT count(*) AS n FROM reminder_orders "
        "WHERE batch=%s AND status IN ('pending','claimed')",
        (batch,),
    ).fetchone()["n"]


def _order_for(conn, batch, companion, *, lock=False):
    return conn.execute(
        "SELECT " + ORDER_FIELDS + " FROM reminder_orders "
        "WHERE batch=%s AND companion=%s" + (" FOR UPDATE" if lock else ""),
        (batch, companion),
    ).fetchone()


def _withdraw(conn, order_id, reason):
    return conn.execute(
        "UPDATE reminder_orders SET status='withdrawn', withdrawn_at=now(), "
        "withdraw_reason=%s WHERE id=%s AND status='pending' RETURNING " + ORDER_FIELDS,
        (reason, order_id),
    ).fetchone()


def _withdraw_stale(conn, batch, groups):
    """Release pending orders whose companion arrived or left the batch."""
    pending = conn.execute(
        "SELECT " + ORDER_FIELDS + " FROM reminder_orders "
        "WHERE batch=%s AND status='pending' FOR UPDATE",
        (batch,),
    ).fetchall()
    released = []
    for row in pending:
        current = conn.execute(
            "SELECT holder, show_group, stage FROM admission_passes WHERE code=%s",
            (row["pass"],),
        ).fetchone()
        if (
            current is not None
            and current["holder"] == row["companion"]
            and current["show_group"] in groups
            and current["stage"] == "issued"
            and not arrived(conn, row["companion"])
        ):
            continue
        reason = "arrival" if arrived(conn, row["companion"]) else "ineligible"
        updated = _withdraw(conn, row["id"], reason)
        if updated is not None:
            released.append(updated)
    return released


def dispatch(conn, code):
    """Fill free slots from the highest-risk companions without an order."""
    batch = _batch(conn, code, lock=True)
    groups = _groups(conn, code)
    _withdraw_stale(conn, batch["code"], groups)
    existing = {
        row["companion"]
        for row in conn.execute(
            "SELECT companion FROM reminder_orders WHERE batch=%s", (batch["code"],)
        )
    }
    opened = _open_count(conn, batch["code"])
    created = []
    for item in _ranking(conn, groups):
        if opened >= batch["slots"]:
            break
        if item["companion"] in existing:
            continue
        order = conn.execute(
            "INSERT INTO reminder_orders"
            "(batch,companion,show_group,pass,risk,risk_rank,status) "
            "VALUES (%s,%s,%s,%s,%s,%s,'pending') "
            "ON CONFLICT DO NOTHING RETURNING " + ORDER_FIELDS,
            (
                batch["code"], item["companion"], item["show_group"], item["pass"],
                round(item["risk"], 6), item["risk_rank"],
            ),
        ).fetchone()
        if order is None:
            continue
        existing.add(item["companion"])
        opened += 1
        created.append(order)
    return created


def create(conn, body):
    for group in body.groups:
        rosters.group(conn, group)
    conn.execute(
        "INSERT INTO reminder_batches(code,slots) VALUES (%s,%s)",
        (body.code, body.slots),
    )
    for group in dict.fromkeys(body.groups):
        conn.execute(
            "INSERT INTO reminder_batch_groups(batch,show_group) VALUES (%s,%s)",
            (body.code, group),
        )
    dispatch(conn, body.code)
    return detail(conn, body.code)


def counts(conn, batch):
    rows = conn.execute(
        "SELECT status, count(*) AS n FROM reminder_orders "
        "WHERE batch=%s GROUP BY status",
        (batch["code"],),
    ).fetchall()
    tally = {row["status"]: row["n"] for row in rows}
    pending = tally.get("pending", 0)
    claimed = tally.get("claimed", 0)
    return {
        "slots": batch["slots"],
        "pending": pending,
        "claimed": claimed,
        "withdrawn": tally.get("withdrawn", 0),
        "available": max(0, batch["slots"] - pending - claimed),
    }


def orders(conn, code, status=None):
    _batch(conn, code)
    sql = "SELECT " + ORDER_FIELDS + " FROM reminder_orders WHERE batch=%s"
    params = [code]
    if status is not None:
        if status not in {"pending", "claimed", "withdrawn"}:
            raise DomainError(422, "Unknown reminder order status")
        sql += " AND status=%s"
        params.append(status)
    sql += " ORDER BY risk DESC, id"
    return conn.execute(sql, params).fetchall()


def detail(conn, code):
    batch = _batch(conn, code)
    return {
        "code": batch["code"],
        "slots": batch["slots"],
        "groups": _groups(conn, code),
        "counts": counts(conn, batch),
        "orders": orders(conn, code),
    }


def list_batches(conn):
    return [
        {
            "code": row["code"],
            "slots": row["slots"],
            "groups": _groups(conn, row["code"]),
            "counts": counts(conn, row),
            "created_at": row["created_at"],
        }
        for row in conn.execute(
            "SELECT * FROM reminder_batches ORDER BY code"
        ).fetchall()
    ]


def order(conn, order_id):
    row = conn.execute(
        "SELECT " + ORDER_FIELDS + " FROM reminder_orders WHERE id=%s", (order_id,)
    ).fetchone()
    if row is None:
        raise DomainError(404, "Reminder order not found")
    return row


def _pick_up(conn, row, gate, actor):
    if row["status"] == "claimed":
        return row
    if row["status"] == "withdrawn":
        raise DomainError(
            409,
            "Reminder order was withdrawn because the companion arrived or left the batch",
        )
    return conn.execute(
        "UPDATE reminder_orders SET status='claimed', claim_gate=%s, claimed_by=%s, "
        "claimed_at=now() WHERE id=%s AND status='pending' RETURNING " + ORDER_FIELDS,
        (gate, actor, row["id"]),
    ).fetchone()


def claim(conn, code, body, actor):
    """Pick up this companion's order; a retry returns the very same order."""
    _batch(conn, code)
    _lock_claim(conn, body.companion)
    _batch(conn, code, lock=True)

    # A companion holds one open order across every batch.  If a batch already
    # dispatched one, a claim here still returns that original order instead
    # of consuming a second slot.
    shared = conn.execute(
        "SELECT " + ORDER_FIELDS + " FROM reminder_orders "
        "WHERE companion=%s AND status IN ('pending','claimed') "
        "ORDER BY id LIMIT 1 FOR UPDATE",
        (body.companion,),
    ).fetchone()
    if shared is not None:
        return _pick_up(conn, shared, body.gate, actor)

    groups = _groups(conn, code)
    if _candidate(conn, groups, body.companion) is None:
        if arrived(conn, body.companion):
            raise DomainError(409, "Companion has already arrived")
        raise DomainError(409, "Companion does not hold an eligible pass in this batch")

    dispatch(conn, code)
    row = _order_for(conn, code, body.companion, lock=True)
    if row is None:
        raise DomainError(409, "No reminder slot is available for this companion")
    return _pick_up(conn, row, body.gate, actor)


def claim_order(conn, order_id, body, actor):
    row = conn.execute(
        "SELECT batch,companion FROM reminder_orders WHERE id=%s", (order_id,)
    ).fetchone()
    if row is None:
        raise DomainError(404, "Reminder order not found")
    return claim(
        conn, row["batch"], Claim(companion=row["companion"], gate=body.gate), actor
    )


def arrive(conn, companion, scanned_at, actor, *, code=None):
    """Record a verified arrival and release unclaimed orders for the next one.

    With no batch code every batch still tracking this companion is
    reconciled, so a gate scan frees the slot everywhere.
    """
    if conn.execute("SELECT 1 FROM attendees WHERE code=%s", (companion,)).fetchone() is None:
        raise DomainError(404, "Attendee not found")
    if code is not None:
        _batch(conn, code)
    _lock_claim(conn, companion)
    if code is not None:
        _batch(conn, code, lock=True)
        if conn.execute(
            "SELECT 1 FROM admission_passes p WHERE p.holder=%s AND p.show_group = ANY(%s)",
            (companion, _groups(conn, code)),
        ).fetchone() is None:
            raise DomainError(409, "Companion does not hold a pass in this batch")
        batches = [code]
    else:
        batches = sorted(
            row["batch"]
            for row in conn.execute(
                "SELECT DISTINCT batch FROM reminder_orders "
                "WHERE companion=%s AND status IN ('pending','claimed')",
                (companion,),
            )
        )
        for batch_code in batches:
            _batch(conn, batch_code, lock=True)
    conn.execute(
        "INSERT INTO reminder_arrivals(companion,scanned_at,recorded_by) VALUES (%s,%s,%s) "
        "ON CONFLICT (companion) DO UPDATE "
        "SET scanned_at=LEAST(reminder_arrivals.scanned_at, EXCLUDED.scanned_at)",
        (companion, scanned_at, actor),
    )
    withdrawn = []
    for batch_code in batches:
        pending = _order_for(conn, batch_code, companion, lock=True)
        if pending is not None and pending["status"] == "pending":
            released = _withdraw(conn, pending["id"], "arrival")
            if released is not None:
                withdrawn.append(released)
                dispatch(conn, batch_code)
    return {
        "companion": companion,
        "scanned_at": scanned_at,
        "batches": batches,
        "withdrawn": withdrawn,
    }


def record_arrival(conn, code, body, actor):
    return arrive(conn, body.companion, body.scanned_at, actor, code=code)


def note_gate_entry(conn, companion, scanned_at, actor):
    """React to a verified gate scan by a companion who may hold an order."""
    relevant = conn.execute(
        "SELECT 1 FROM attendees WHERE escort=%s "
        "UNION ALL "
        "SELECT 1 FROM reminder_orders WHERE companion=%s AND status IN ('pending','claimed')",
        (companion, companion),
    ).fetchone()
    if relevant is None:
        return None
    return arrive(conn, companion, scanned_at, actor)
