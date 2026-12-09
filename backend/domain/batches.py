"""早读批次登记与回读。

设计要点：
- 批次键（batch_key）唯一：中途失败后带同一批次键重跑，已登记读数跳过，不新增重复件。
- 登记与原始证据同一事务落库；判密度走异步任务，只消费基准刻度折算值。
- 全零读数保留原始证据但单独成态（zero），不判任何密度、不进待复测清单。
- 旧签（teaching_specimens.signed_density）与已签发复核单（density_slips）不在本流程改写。
"""
from core.errors import DomainError
from core.jobs import enqueue
from domain import scales

_ZERO_STATES = {"zero"}
_PENDING_STATES = ("matched", "review")


def _is_zero(values):
    return all(float(v) == 0.0 for v in values)


def _find_batch(conn, batch_key, *, lock=False):
    query = "SELECT * FROM sound_check_batches WHERE batch_key=%s" + (
        " FOR UPDATE" if lock else ""
    )
    row = conn.execute(query, (batch_key,)).fetchone()
    if row is None:
        raise DomainError(404, "Sound check batch was not found")
    return row


def ingest(conn, body, actor):
    if not body.readings:
        raise DomainError(400, "A batch needs at least one reading")
    keys = [item.reading_key for item in body.readings]
    if len(set(keys)) != len(keys):
        raise DomainError(409, "Duplicate reading_key inside the submitted batch")

    scale = scales.get(conn, body.scale_code)
    batch = conn.execute(
        "SELECT * FROM sound_check_batches WHERE batch_key=%s FOR UPDATE",
        (body.batch_key,),
    ).fetchone()
    if batch is None:
        batch = conn.execute(
            "INSERT INTO sound_check_batches(batch_key,scale_code,note) "
            "VALUES (%s,%s,%s) RETURNING *",
            (body.batch_key, body.scale_code, body.note),
        ).fetchone()
    elif batch["scale_code"] != body.scale_code:
        raise DomainError(
            409, "Batch already exists with a different measurement scale"
        )

    # 预校验全部样本存在，避免部分插入导致重跑时出现半截批次。
    codes = {item.specimen_code for item in body.readings}
    found = {
        row["code"]
        for row in conn.execute(
            "SELECT code FROM teaching_specimens WHERE code = ANY(%s)", (list(codes),)
        ).fetchall()
    }
    missing = sorted(codes - found)
    if missing:
        raise DomainError(404, f"Unknown specimen codes: {', '.join(missing)}")

    existing = {
        row["reading_key"]: row
        for row in conn.execute(
            "SELECT * FROM acoustic_checks WHERE batch_id=%s FOR UPDATE",
            (batch["id"],),
        ).fetchall()
    }

    inserted, skipped, zero_inserted = [], 0, 0
    for item in body.readings:
        prior = existing.get(item.reading_key)
        if prior is not None:
            # 恢复重跑：原读数原样保留，不产生重复件。
            skipped += 1
            continue
        canonical, _ = scales.normalize(conn, item.response, body.scale_code)
        is_zero = _is_zero(canonical)
        # 全零读数登记即单独成态，不进判密度队列，与单条入口口径一致。
        row = conn.execute(
            "INSERT INTO acoustic_checks"
            "(specimen_code,teacher,response,canonical_response,scale_code,"
            "batch_id,reading_key,state) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) "
            "RETURNING id,reading_key,specimen_code,state",
            (item.specimen_code, actor, item.response, canonical,
             scale["code"], batch["id"], item.reading_key,
             "zero" if is_zero else "queued"),
        ).fetchone()
        inserted.append(row)
        if is_zero:
            zero_inserted += 1

    queued = conn.execute(
        "SELECT id FROM acoustic_checks WHERE batch_id=%s AND state='queued' ORDER BY id",
        (batch["id"],),
    ).fetchall()
    job = None
    if queued:
        job = enqueue(conn, "compare-batch", {"batch_id": batch["id"]})
        conn.execute(
            "UPDATE sound_check_batches SET job_id=%s,state='open' WHERE id=%s",
            (job["id"], batch["id"]),
        )
    else:
        # 没有待判密度条目（整批全零或重跑已处理完）：批次即处于终态。
        conn.execute(
            "UPDATE sound_check_batches SET state='processed',"
            "processed_at=COALESCE(processed_at,now()) WHERE id=%s",
            (batch["id"],),
        )
    return {
        "batch_id": batch["id"],
        "batch_key": batch["batch_key"],
        "scale_code": scale["code"],
        "submitted": len(body.readings),
        "inserted": len(inserted),
        "skipped_existing": skipped,
        "zero_readings": zero_inserted,
        "queued": len(queued),
        "job": job,
    }


def process(conn, batch_id):
    batch = conn.execute(
        "SELECT * FROM sound_check_batches WHERE id=%s FOR UPDATE", (batch_id,)
    ).fetchone()
    if batch is None:
        raise DomainError(404, "Sound check batch was not found")
    from domain import classification

    results = classification.assess_batch(conn, batch_id)
    leftover = conn.execute(
        "SELECT count(*) AS total FROM acoustic_checks "
        "WHERE batch_id=%s AND state='queued'", (batch_id,)
    ).fetchone()["total"]
    if leftover == 0:
        conn.execute(
            "UPDATE sound_check_batches SET state='processed',processed_at=now() WHERE id=%s",
            (batch_id,),
        )
    counts: dict[str, int] = {}
    for item in results:
        counts[item["state"]] = counts.get(item["state"], 0) + 1
    return {"batch_id": batch_id, "processed": len(results),
            "remaining_queued": leftover, "states": counts, "results": results}


def detail(conn, batch_key):
    batch = _find_batch(conn, batch_key)
    checks = conn.execute(
        "SELECT id,specimen_code,reading_key,response,canonical_response,scale_code,"
        "state,inferred_density,confidence,factor_x,factor_y,job_id "
        "FROM acoustic_checks WHERE batch_id=%s ORDER BY id",
        (batch["id"],),
    ).fetchall()
    pending = [row for row in checks if row["state"] in _PENDING_STATES]
    zero = [row for row in checks if row["state"] in _ZERO_STATES]
    return {
        "batch": batch,
        "total": len(checks),
        "pending_recheck": pending,
        "zero_readings": zero,
        "checks": checks,
    }


def pending_list(conn, batch_key=None):
    """当天待复测清单：review 件进隔离格由独立管理员复核；matched 件待入正式格。"""
    where, params = "", []
    if batch_key is not None:
        batch = _find_batch(conn, batch_key)
        where, params = " AND a.batch_id=%s", [batch["id"]]
    rows = conn.execute(
        "SELECT a.id,a.batch_id,b.batch_key,a.specimen_code,a.reading_key,"
        "a.scale_code,a.state,a.inferred_density,a.confidence "
        "FROM acoustic_checks a LEFT JOIN sound_check_batches b ON b.id=a.batch_id "
        "WHERE a.state IN ('matched','review')" + where + " ORDER BY a.id",
        params,
    ).fetchall()
    return {"count": len(rows), "items": rows}


def zero_list(conn, batch_key=None):
    where, params = "", []
    if batch_key is not None:
        batch = _find_batch(conn, batch_key)
        where, params = " AND a.batch_id=%s", [batch["id"]]
    rows = conn.execute(
        "SELECT a.id,a.batch_id,b.batch_key,a.specimen_code,a.reading_key,"
        "a.scale_code,a.response,a.canonical_response "
        "FROM acoustic_checks a LEFT JOIN sound_check_batches b ON b.id=a.batch_id "
        "WHERE a.state='zero'" + where + " ORDER BY a.id",
        params,
    ).fetchall()
    return {"count": len(rows), "items": rows}
