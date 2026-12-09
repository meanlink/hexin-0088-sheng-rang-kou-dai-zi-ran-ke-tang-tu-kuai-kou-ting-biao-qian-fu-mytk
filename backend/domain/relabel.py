from core.errors import DomainError
from domain import checks, classification, factors, scales


def sign(conn, key, body, actor):
    row = checks.find(conn, key, lock=True)
    if row["state"] != "isolated" or row["teacher"] == actor:
        raise DomainError(409, "An independent curator must recheck an item in the solo cubby")
    if row["response"] == body.second_response:
        raise DomainError(409, "A repeated pointer to the first reading is not a new acoustic check")
    canonical, scale = scales.normalize(conn, body.second_response, body.scale_code or scales.CANONICAL)
    score = factors.infer(classification.library(conn), canonical)
    if score["predicted"] != row["inferred_density"] or body.authorized_density != score["predicted"] or score["confidence"] < .85:
        raise DomainError(409, "New measurement must support the same density with high confidence")
    proof = conn.execute(
        "INSERT INTO density_slips(check_id,authorized_density,curator,proof,second_response,second_confidence) "
        "VALUES (%s,%s,%s,%s,%s,%s) RETURNING *",
        (key, body.authorized_density, actor, body.proof, body.second_response, score["confidence"]),
    ).fetchone()
    conn.execute("UPDATE teaching_specimens SET signed_density=%s WHERE code=%s",
                 (body.authorized_density, row["specimen_code"]))
    conn.execute("UPDATE acoustic_checks SET state='relabelled' WHERE id=%s", (key,))
    return {**proof, "new_reading": score, "scale_code": scale["code"]}
