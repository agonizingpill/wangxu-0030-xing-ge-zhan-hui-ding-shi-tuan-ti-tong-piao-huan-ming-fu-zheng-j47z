"""Produce durable group-scoped candidate comparisons from the worker."""
from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain import record_linkage, rosters
from domain.comparison_fields import ClaimIdentity


def evaluate(conn, group_code, identity):
    rosters.group(conn, group_code)
    evidence = ClaimIdentity.model_validate(identity)
    candidates = conn.execute(
        "SELECT code, name, origin, contact_suffix FROM attendees WHERE show_group=%s AND eligible ORDER BY code",
        (group_code,),
    ).fetchall()
    history = conn.execute("SELECT * FROM linkage_history ORDER BY code").fetchall()
    ranking, fingerprint = record_linkage.select(evidence, candidates, history)
    return conn.execute(
        "INSERT INTO admission_comparisons(show_group,submitted_evidence,candidates,sample_count,source_digest) "
        "VALUES (%s,%s,%s,%s,%s) RETURNING id,show_group,candidates,sample_count,source_digest",
        (group_code, Jsonb({"agreement_field_count": 3}), Jsonb(ranking), len(history), fingerprint),
    ).fetchone()


def detail(conn, ident):
    row = conn.execute(
        "SELECT id,show_group,candidates,sample_count,source_digest FROM admission_comparisons WHERE id=%s",
        (ident,),
    ).fetchone()
    if row is None:
        raise DomainError(404, "Group comparison not found")
    return row


def require_candidate(conn, comparison, group_code, replacement):
    data = detail(conn, comparison)
    if data["show_group"] != group_code or not any(x["code"] == replacement for x in data["candidates"]):
        raise DomainError(409, "Replacement is absent from this group's confirmed identity candidates")
