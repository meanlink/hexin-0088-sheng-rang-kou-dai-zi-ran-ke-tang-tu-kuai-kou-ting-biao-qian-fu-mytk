from core.errors import DomainError


def specimen(conn,code,*,lock=False):
    q="SELECT * FROM teaching_specimens WHERE code=%s"+(" FOR UPDATE" if lock else "")
    row=conn.execute(q,(code,)).fetchone()
    if row is None:
        raise DomainError(404,"Teaching mineral specimen was not found")
    return row


def cubby(conn,code):
    row=conn.execute("SELECT * FROM specimen_cubbies WHERE code=%s FOR UPDATE",(code,)).fetchone()
    if row is None:
        raise DomainError(404,"Specimen cubby was not found")
    return row


def occupancy(conn):
    return conn.execute(
        "SELECT c.*,count(e.id) AS occupied FROM specimen_cubbies c LEFT JOIN cubby_entries e "
        "ON e.cubby_code=c.code AND e.state='active' GROUP BY c.code ORDER BY c.code"
    ).fetchall()
