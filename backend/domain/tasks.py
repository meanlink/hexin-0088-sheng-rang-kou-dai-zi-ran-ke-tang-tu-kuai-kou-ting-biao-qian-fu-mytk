from core.errors import DomainError
from domain import batches, classification


def run(conn, kind, payload):
    if kind == "compare-resonance":
        return classification.assess(conn, payload["check_id"])
    if kind == "compare-batch":
        return batches.process(conn, payload["batch_id"])
    raise DomainError(400, "Unsupported classroom specimen check")
