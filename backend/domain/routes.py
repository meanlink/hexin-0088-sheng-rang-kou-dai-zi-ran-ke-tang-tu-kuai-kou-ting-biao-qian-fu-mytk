from fastapi import APIRouter,Depends

from core.access import allow
from core.db import transaction
from domain import cabinets,checks,placement,reads,relabel
from domain.contracts import AcousticSample,Code,CubbySelection,DensitySlip

router=APIRouter()


@router.get("/specimens/{code}")
def specimen(code:Code,_=Depends(allow())):
    with transaction() as conn:
        return cabinets.specimen(conn,code)


@router.get("/classroom-cubbies")
def cubbies(_=Depends(allow())):
    with transaction() as conn:
        return {"cubbies":cabinets.occupancy(conn)}


@router.post("/specimens/{code}/sound-check",status_code=202)
def classify(code:Code,body:AcousticSample,user=Depends(allow("operator","admin"))):
    with transaction() as conn:
        return checks.start(conn,code,body,user["id"])


@router.get("/sound-checks/{key}")
def detail(key:int,_=Depends(allow())):
    with transaction() as conn:
        return reads.history(conn,key)


@router.post("/sound-checks/{key}/cubby",status_code=201)
def place(key:int,body:CubbySelection,user=Depends(allow("operator","admin"))):
    with transaction() as conn:
        return placement.place(conn,key,body.cubby_code,user["id"])


@router.post("/sound-checks/{key}/density-slip",status_code=201)
def sign(key:int,body:DensitySlip,user=Depends(allow("admin"))):
    with transaction() as conn:
        return relabel.sign(conn,key,body,user["id"])
