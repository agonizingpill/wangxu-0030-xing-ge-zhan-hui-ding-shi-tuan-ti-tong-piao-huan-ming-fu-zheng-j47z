"""Queue entry point for the group-limited linkage model."""
from core.errors import DomainError
from domain.comparisons import evaluate


def run(conn, kind, payload):
    if kind == "candidate_compare":
        return evaluate(conn, payload["group"], payload["identity"])
    raise DomainError(422, "Unknown admission task")
