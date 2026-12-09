from core.errors import DomainError
from domain.classification import assess


def run(conn,kind,payload):
    if kind!="compare-resonance":
        raise DomainError(400,"Unsupported classroom specimen check")
    return assess(conn,payload["check_id"])
