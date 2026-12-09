from domain.checks import find


def history(conn,key):
    case=find(conn,key)
    placement=conn.execute("SELECT * FROM cubby_entries WHERE check_id=%s ORDER BY id",(key,)).fetchall()
    slip=conn.execute("SELECT * FROM density_slips WHERE check_id=%s",(key,)).fetchone()
    return {"check":case,"placements":placement,"density_slip":slip}
