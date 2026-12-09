from core.errors import DomainError
from domain import cabinets, checks, factors


def library(conn):
    rows = conn.execute(
        "SELECT fingerprint,density,response FROM library_knocks "
        "ORDER BY fingerprint LIMIT 240"
    ).fetchall()
    if len(rows) < 30 or len({r["density"] for r in rows}) != 3:
        raise DomainError(409, "Density library needs three distinct profiles")
    return rows


def _is_zero(values):
    return all(float(v) == 0.0 for v in values)


def assess(conn, key):
    check = checks.find(conn, key, lock=True)
    if check["state"] != "queued":
        raise DomainError(409, "No queued sound check")
    # 判密度只消费基准刻度下的折算读数：换刻度不改变同一读数的判定结果。
    canonical = check["canonical_response"]
    if _is_zero(canonical):
        conn.execute(
            "UPDATE acoustic_checks SET state='zero' WHERE id=%s", (key,)
        )
        return {"check_id": key, "state": "zero", "predicted": None,
                "confidence": None, "projection": None}
    block = cabinets.specimen(conn, check["specimen_code"])
    result = factors.infer(library(conn), canonical)
    state = (
        "matched"
        if result["predicted"] == block["signed_density"] and result["confidence"] >= .85
        else "review"
    )
    conn.execute(
        "UPDATE acoustic_checks SET state=%s,inferred_density=%s,confidence=%s,"
        "factor_x=%s,factor_y=%s WHERE id=%s",
        (state, result["predicted"], result["confidence"], *result["projection"], key),
    )
    return {"check_id": key, "state": state, **result}


def assess_batch(conn, batch_id):
    """一个事务内处理整批 queued 读数；全零单独成态，不判任何密度。"""
    queued = conn.execute(
        "SELECT * FROM acoustic_checks WHERE batch_id=%s AND state='queued' "
        "ORDER BY id FOR UPDATE SKIP LOCKED",
        (batch_id,),
    ).fetchall()
    refs = library(conn)
    output = []
    for check in queued:
        key = check["id"]
        canonical = check["canonical_response"]
        if _is_zero(canonical):
            conn.execute("UPDATE acoustic_checks SET state='zero' WHERE id=%s", (key,))
            output.append({"check_id": key, "reading_key": check["reading_key"],
                           "specimen_code": check["specimen_code"], "state": "zero"})
            continue
        block = cabinets.specimen(conn, check["specimen_code"])
        result = factors.infer(refs, canonical)
        state = (
            "matched"
            if result["predicted"] == block["signed_density"] and result["confidence"] >= .85
            else "review"
        )
        conn.execute(
            "UPDATE acoustic_checks SET state=%s,inferred_density=%s,confidence=%s,"
            "factor_x=%s,factor_y=%s WHERE id=%s",
            (state, result["predicted"], result["confidence"],
             *result["projection"], key),
        )
        output.append({
            "check_id": key, "reading_key": check["reading_key"],
            "specimen_code": check["specimen_code"], "state": state,
            "predicted": result["predicted"], "confidence": result["confidence"],
        })
    return output
