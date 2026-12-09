from core.errors import DomainError
from core.jobs import enqueue
from domain import scales
from domain.cabinets import specimen


def find(conn, key, *, lock=False):
    query = "SELECT * FROM acoustic_checks WHERE id=%s" + (" FOR UPDATE" if lock else "")
    checker = conn.execute(query, (key,)).fetchone()
    if checker is None:
        raise DomainError(404, "Specimen sound check was not found")
    return checker


def _is_zero(values):
    return all(float(v) == 0.0 for v in values)


def start(conn, code, body, actor):
    specimen(conn, code, lock=True)
    if conn.execute(
        "SELECT 1 FROM acoustic_checks a JOIN cubby_entries c ON a.id=c.check_id "
        "WHERE a.specimen_code=%s AND a.state='filed' AND c.state='active'", (code,),
    ).fetchone():
        raise DomainError(409, "This specimen is already filed in a permanent cubby")
    scale_code = body.scale_code or scales.CANONICAL
    canonical, scale = scales.normalize(conn, body.response, scale_code)
    zero = _is_zero(canonical)
    row = conn.execute(
        "INSERT INTO acoustic_checks"
        "(specimen_code,teacher,response,canonical_response,scale_code,state) "
        "VALUES (%s,%s,%s,%s,%s,%s) RETURNING id,state",
        (code, actor, body.response, canonical, scale["code"],
         "zero" if zero else "queued"),
    ).fetchone()
    if zero:
        # 全零读数单独列出，不算作任何密度，也不产生判密度任务。
        return {"check_id": row["id"], "state": "zero", "job": None,
                "scale_code": scale["code"]}
    job = enqueue(conn, "compare-resonance", {"check_id": row["id"]})
    conn.execute("UPDATE acoustic_checks SET job_id=%s WHERE id=%s", (job["id"], row["id"]))
    return {"check_id": row["id"], "job": job, "scale_code": scale["code"]}
