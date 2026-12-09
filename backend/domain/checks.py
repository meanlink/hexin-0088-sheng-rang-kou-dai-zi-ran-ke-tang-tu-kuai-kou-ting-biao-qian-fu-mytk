from core.errors import DomainError
from core.jobs import enqueue
from domain.cabinets import specimen


def find(conn,key,*,lock=False):
    query="SELECT * FROM acoustic_checks WHERE id=%s"+(" FOR UPDATE" if lock else "")
    checker=conn.execute(query,(key,)).fetchone()
    if checker is None:
        raise DomainError(404,"Specimen sound check was not found")
    return checker


def start(conn,code,body,actor):
    specimen(conn,code,lock=True)
    if conn.execute(
        "SELECT 1 FROM acoustic_checks a JOIN cubby_entries c ON a.id=c.check_id "
        "WHERE a.specimen_code=%s AND a.state='filed' AND c.state='active'",(code,),
    ).fetchone():
        raise DomainError(409,"This specimen is already filed in a permanent cubby")
    row=conn.execute(
        "INSERT INTO acoustic_checks(specimen_code,teacher,response) VALUES (%s,%s,%s) RETURNING id",
        (code,actor,body.response),
    ).fetchone()
    job=enqueue(conn,"compare-resonance",{"check_id":row["id"]})
    conn.execute("UPDATE acoustic_checks SET job_id=%s WHERE id=%s",(job["id"],row["id"]))
    return {"check_id":row["id"],"job":job}
