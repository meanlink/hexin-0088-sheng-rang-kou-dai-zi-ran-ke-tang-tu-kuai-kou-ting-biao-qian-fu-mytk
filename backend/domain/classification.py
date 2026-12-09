from core.errors import DomainError
from domain import cabinets,checks,factors


def library(conn):
    rows=conn.execute("SELECT density,response FROM library_knocks ORDER BY fingerprint LIMIT 240").fetchall()
    if len(rows)<30 or len({r["density"] for r in rows})!=3:
        raise DomainError(409,"Density library needs three distinct profiles")
    return rows


def assess(conn,key):
    check=checks.find(conn,key,lock=True)
    if check["state"]!="queued":
        raise DomainError(409,"No queued sound check")
    block=cabinets.specimen(conn,check["specimen_code"])
    result=factors.infer(library(conn),check["response"])
    state="matched" if result["predicted"]==block["signed_density"] and result["confidence"]>=.85 else "review"
    conn.execute(
        "UPDATE acoustic_checks SET state=%s,inferred_density=%s,confidence=%s,factor_x=%s,factor_y=%s WHERE id=%s",
        (state,result["predicted"],result["confidence"],*result["projection"],key),
    )
    return {"check_id":key,"state":state,**result}
