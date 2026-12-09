from core.errors import DomainError
from domain import cabinets,checks


def place(conn,key,code,actor):
    row=checks.find(conn,key,lock=True)
    if row["teacher"]!=actor or row["state"] not in {"matched","review","relabelled"}:
        raise DomainError(409,"The recording teacher places only a checked block")
    bin=cabinets.cubby(conn,code)
    expected="isolation" if row["state"]=="review" else row["inferred_density"]
    if bin["family"]!=expected:
        raise DomainError(409,"Cabinet family must match density, and disputed labels need a solo cubby")
    used=conn.execute("SELECT count(*) AS total FROM cubby_entries WHERE cubby_code=%s AND state='active'",(code,)).fetchone()["total"]
    if used>=bin["capacity"]:
        raise DomainError(409,"The chosen cubby is full")
    if row["state"]=="relabelled":
        conn.execute("UPDATE cubby_entries SET state='removed' WHERE check_id=%s AND state='active'",(key,))
    entry=conn.execute(
        "INSERT INTO cubby_entries(check_id,cubby_code,deposited_by) VALUES (%s,%s,%s) RETURNING *",(key,code,actor),
    ).fetchone()
    conn.execute("UPDATE acoustic_checks SET state=%s WHERE id=%s",
                 ("isolated" if expected=="isolation" else "filed",key))
    return entry
