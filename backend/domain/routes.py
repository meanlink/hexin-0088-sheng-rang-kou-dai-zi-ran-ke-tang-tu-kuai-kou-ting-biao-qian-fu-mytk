from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import batches, cabinets, checks, placement, reads, relabel, scales
from domain.contracts import AcousticSample, Code, CubbySelection, DensitySlip, SoundBatch

router = APIRouter()


@router.get("/specimens/{code}")
def specimen(code: Code, _=Depends(allow())):
    with transaction() as conn:
        return cabinets.specimen(conn, code)


@router.get("/classroom-cubbies")
def cubbies(_=Depends(allow())):
    with transaction() as conn:
        return {"cubbies": cabinets.occupancy(conn)}


@router.get("/measurement-scales")
def measurement_scales(_=Depends(allow())):
    with transaction() as conn:
        return {"scales": scales.list_scales(conn)}


@router.post("/specimens/{code}/sound-check", status_code=202)
def classify(code: Code, body: AcousticSample, user=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return checks.start(conn, code, body, user["id"])


@router.post("/sound-batches", status_code=202)
def submit_batch(body: SoundBatch, user=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return batches.ingest(conn, body, user["id"])


@router.get("/sound-batches/{batch_key}")
def batch_detail(batch_key: str, _=Depends(allow())):
    with transaction() as conn:
        return batches.detail(conn, batch_key)


@router.get("/pending-rechecks")
def pending_rechecks(batch_key: str | None = None, _=Depends(allow())):
    with transaction() as conn:
        return batches.pending_list(conn, batch_key)


@router.get("/zero-readings")
def zero_readings(batch_key: str | None = None, _=Depends(allow())):
    with transaction() as conn:
        return batches.zero_list(conn, batch_key)


@router.get("/sound-checks/{key}")
def detail(key: int, _=Depends(allow())):
    with transaction() as conn:
        return reads.history(conn, key)


@router.post("/sound-checks/{key}/cubby", status_code=201)
def place(key: int, body: CubbySelection, user=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return placement.place(conn, key, body.cubby_code, user["id"])


@router.post("/sound-checks/{key}/density-slip", status_code=201)
def sign(key: int, body: DensitySlip, user=Depends(allow("admin"))):
    with transaction() as conn:
        return relabel.sign(conn, key, body, user["id"])
