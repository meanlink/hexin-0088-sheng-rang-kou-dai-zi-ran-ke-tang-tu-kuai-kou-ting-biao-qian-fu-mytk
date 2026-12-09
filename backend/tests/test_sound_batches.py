import random
import time

import pytest

from tests.conftest import auth

BASES = {
    "airy": [23, 48, 59, 44, 31, 21],
    "mixed": [45, 47, 42, 34, 32, 29],
    "dense": [65, 41, 22, 20, 38, 48],
}
# 与 measurement_scales 迁移中的刻度口径保持一致。
SCALES = {
    "CANONICAL": (1.0, 0.0),
    "LEGACY-CLASSIC": (0.8, 4.0),
    "SCALE-V2": (1.25, -5.0),
}


def jittered(basis, spread=1.0):
    return [round(max(0.0, min(100.0, v + random.uniform(-spread, spread))), 4) for v in basis]


def to_scale(canonical_values, scale_code):
    gain, offset = SCALES[scale_code]
    # canonical = raw * gain + offset  =>  raw = (canonical - offset) / gain
    return [round((v - offset) / gain, 4) for v in canonical_values]


def make_batch_payload(batch_key, scale_code="CANONICAL", n=360, zero_indexes=()):
    readings = []
    for i in range(n):
        density = ("airy", "mixed", "dense")[i % 3]
        canonical = [0.0] * 6 if i in zero_indexes else jittered(BASES[density])
        readings.append({
            "reading_key": f"R-{i:03d}",
            "specimen_code": f"CLS-{i + 1:03d}",
            "response": to_scale(canonical, scale_code),
        })
    return {"batch_key": batch_key, "scale_code": scale_code, "readings": readings}


def drain_jobs(conn_factory):
    """同步跑空队列，模拟 worker。"""
    from domain.tasks import run
    from psycopg.types.json import Jsonb
    while True:
        with conn_factory() as conn:
            job = conn.execute(
                "SELECT id,kind,payload FROM jobs WHERE status='queued' "
                "ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED"
            ).fetchone()
            if job is None:
                return
            try:
                with conn.transaction():
                    result = Jsonb(run(conn, job["kind"], job["payload"]))
                    conn.execute(
                        "UPDATE jobs SET status='succeeded',result=%s,completed_at=now() WHERE id=%s",
                        (result, job["id"]),
                    )
            except Exception as exc:  # pragma: no cover - 测试中需要显式失败
                conn.execute(
                    "UPDATE jobs SET status='failed',error=%s,completed_at=now() WHERE id=%s",
                    (str(exc), job["id"]),
                )
                raise


@pytest.fixture
def conn_factory():
    from core.db import transaction
    return transaction


def test_measurement_scales_seeded(client, tokens):
    resp = client.get("/measurement-scales", headers=auth(tokens["viewer"]))
    assert resp.status_code == 200
    codes = {row["code"] for row in resp.json()["scales"]}
    assert {"CANONICAL", "LEGACY-CLASSIC", "SCALE-V2"} <= codes


def test_full_batch_360_queryable_under_10_seconds(client, tokens, conn_factory):
    payload = make_batch_payload("morning-20261209-a", zero_indexes=(7, 88, 301))
    started = time.perf_counter()
    resp = client.post("/sound-batches", json=payload, headers=auth(tokens["operator"]))
    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["inserted"] == 360
    assert body["submitted"] == 360
    assert body["zero_readings"] == 3

    drain_jobs(conn_factory)

    detail = client.get(
        "/sound-batches/morning-20261209-a", headers=auth(tokens["viewer"])
    ).json()
    elapsed = time.perf_counter() - started
    assert detail["batch"]["state"] == "processed"
    assert detail["total"] == 360
    assert len(detail["zero_readings"]) == 3
    assert {row["state"] for row in detail["zero_readings"]} == {"zero"}
    assert all(row["inferred_density"] is None for row in detail["zero_readings"])
    # 从交齐到可查不超过 10 秒（含整批判密度）。
    assert elapsed < 10.0

    pending = client.get(
        "/pending-rechecks?batch_key=morning-20261209-a", headers=auth(tokens["viewer"])
    ).json()
    pending_keys = {item["reading_key"] for item in pending["items"]}
    zero_keys = {row["reading_key"] for row in detail["zero_readings"]}
    assert not (pending_keys & zero_keys)
    assert pending["count"] == 360 - 3

    zeros = client.get(
        "/zero-readings?batch_key=morning-20261209-a", headers=auth(tokens["viewer"])
    ).json()
    assert zeros["count"] == 3
    assert {item["reading_key"] for item in zeros["items"]} == zero_keys


def test_rerun_same_batch_is_idempotent(client, tokens, conn_factory):
    payload = make_batch_payload("rerun-20261209", zero_indexes=(3,))
    first = client.post("/sound-batches", json=payload, headers=auth(tokens["operator"]))
    assert first.status_code == 202
    drain_jobs(conn_factory)

    # 模拟中途失败后的恢复重跑：同一批次键、同样读数再次提交。
    second = client.post("/sound-batches", json=payload, headers=auth(tokens["operator"]))
    assert second.status_code == 202
    rerun = second.json()
    assert rerun["inserted"] == 0
    assert rerun["skipped_existing"] == 360
    assert rerun["queued"] == 0
    drain_jobs(conn_factory)

    from core.db import transaction
    with transaction() as conn:
        total = conn.execute(
            "SELECT count(*) AS n FROM acoustic_checks a "
            "JOIN sound_check_batches b ON b.id=a.batch_id "
            "WHERE b.batch_key=%s", ("rerun-20261209",)
        ).fetchone()["n"]
        jobs = conn.execute(
            "SELECT count(*) AS n FROM jobs j JOIN sound_check_batches b ON b.job_id=j.id "
            "WHERE b.batch_key=%s", ("rerun-20261209",)
        ).fetchone()["n"]
    assert total == 360
    # 重跑不新增作业，更不新增重复件。
    assert jobs == 1


def test_failed_job_then_recovery_creates_no_duplicates(client, tokens, conn_factory):
    """判密度作业中途失败：读数已落库，恢复后重跑同一批不新增重复件。"""
    payload = make_batch_payload("fail-recover-20261209", n=24, zero_indexes=(5,))
    resp = client.post("/sound-batches", json=payload, headers=auth(tokens["operator"]))
    assert resp.status_code == 202
    job_id = resp.json()["job"]["id"]

    # 模拟作业在判密度过程中失败：读数仍处于 queued，批次仍 open。
    from core.db import transaction
    with transaction() as conn:
        conn.execute(
            "UPDATE jobs SET status='failed',error='simulated outage',completed_at=now() WHERE id=%s",
            (job_id,),
        )

    # 恢复：以同一批次键原样重交。已登记 24 条全部跳过，不产生重复件；
    # 仅为仍 queued 的读数补一个新作业。
    recovery = client.post("/sound-batches", json=payload, headers=auth(tokens["operator"]))
    assert recovery.status_code == 202
    body = recovery.json()
    assert body["inserted"] == 0
    assert body["skipped_existing"] == 24
    assert body["queued"] == 23  # 全零已在登记时为 zero，其余 23 条重新入队
    drain_jobs(conn_factory)

    detail = client.get(
        "/sound-batches/fail-recover-20261209", headers=auth(tokens["viewer"])
    ).json()
    assert detail["batch"]["state"] == "processed"
    assert detail["total"] == 24
    assert len(detail["zero_readings"]) == 1
    with transaction() as conn:
        n = conn.execute(
            "SELECT count(*) AS n FROM acoustic_checks a JOIN sound_check_batches b "
            "ON b.id=a.batch_id WHERE b.batch_key=%s", ("fail-recover-20261209",)
        ).fetchone()["n"]
        states = conn.execute(
            "SELECT a.state,count(*) AS n FROM acoustic_checks a JOIN sound_check_batches b "
            "ON b.id=a.batch_id WHERE b.batch_key=%s GROUP BY a.state",
            ("fail-recover-20261209",),
        ).fetchall()
    assert n == 24
    assert {row["state"] for row in states} <= {"matched", "review", "zero"}


def test_rerun_partial_batch_extends_without_duplicates(client, tokens, conn_factory):
    payload = make_batch_payload("partial-20261209")
    half = dict(payload, readings=payload["readings"][:180])
    resp = client.post("/sound-batches", json=half, headers=auth(tokens["operator"]))
    assert resp.status_code == 202
    drain_jobs(conn_factory)

    again = client.post(
        "/sound-batches", json=dict(payload, readings=payload["readings"][:180]),
        headers=auth(tokens["operator"]),
    ).json()
    assert again["inserted"] == 0 and again["skipped_existing"] == 180

    full = client.post("/sound-batches", json=payload, headers=auth(tokens["operator"]))
    assert full.status_code == 202
    assert full.json()["inserted"] == 180
    drain_jobs(conn_factory)

    detail = client.get(
        "/sound-batches/partial-20261209", headers=auth(tokens["viewer"])
    ).json()
    assert detail["total"] == 360


def test_same_reading_on_new_scale_keeps_density(client, tokens, conn_factory):
    """同一物理读数换刻度后仍判成原密度。"""
    canonical = jittered(BASES["dense"], spread=0.6)
    raw_canonical = to_scale(canonical, "CANONICAL")
    raw_v2 = to_scale(canonical, "SCALE-V2")
    raw_legacy = to_scale(canonical, "LEGACY-CLASSIC")

    # CLS-003/006/009 的轮转档案签均为 dense（mod(n,3)=0）。
    payloads = [
        ("scale-invariance-1", "CANONICAL", "CLS-003", raw_canonical),
        ("scale-invariance-2", "SCALE-V2", "CLS-006", raw_v2),
        ("scale-invariance-3", "LEGACY-CLASSIC", "CLS-009", raw_legacy),
    ]
    for key, scale, specimen, response in payloads:
        resp = client.post(
            "/sound-batches",
            json={"batch_key": key, "scale_code": scale, "readings": [
                {"reading_key": "ONLY", "specimen_code": specimen, "response": response}
            ]},
            headers=auth(tokens["operator"]),
        )
        assert resp.status_code == 202, resp.text
    drain_jobs(conn_factory)

    from core.db import transaction
    with transaction() as conn:
        rows = conn.execute(
            "SELECT b.batch_key,a.state,a.inferred_density,a.canonical_response "
            "FROM acoustic_checks a JOIN sound_check_batches b ON b.id=a.batch_id "
            "WHERE b.batch_key LIKE 'scale-invariance-%' ORDER BY b.batch_key"
        ).fetchall()
    assert len(rows) == 3
    densities = {row["inferred_density"] for row in rows}
    states = {row["state"] for row in rows}
    assert densities == {"dense"}
    assert states == {"matched"}
    # 折算回原读数只含四舍五入级别的浮点误差（测试原始值保留 4 位小数，约 1e-4）；
    # 真正的不变量是三条记录判出同一密度、同一状态。
    for row in rows[1:]:
        for a, b in zip(row["canonical_response"], rows[0]["canonical_response"]):
            assert a == pytest.approx(b, abs=1e-4)


def test_zero_reading_single_entry_is_zero_state(client, tokens, conn_factory):
    resp = client.post(
        "/specimens/CLS-010/sound-check",
        json={"response": [0, 0, 0, 0, 0, 0], "scale_code": "SCALE-V2"},
        headers=auth(tokens["operator"]),
    )
    assert resp.status_code == 202
    body = resp.json()
    assert body["state"] == "zero" and body["job"] is None
    check_id = body["check_id"]
    drain_jobs(conn_factory)  # 全零不入队，队列里没有它的作业

    detail = client.get(f"/sound-checks/{check_id}", headers=auth(tokens["viewer"])).json()
    assert detail["check"]["state"] == "zero"
    assert detail["check"]["inferred_density"] is None
    # 折算后仍是全零，没有被偏移量污染。
    assert detail["check"]["canonical_response"] == [0.0] * 6


def test_legacy_unitless_records_backfilled_and_immutable_labels(client, tokens, conn_factory):
    """模拟迁移前的无单位旧记录：迁移补口径后判定不随新刻度漂移；旧签不动。"""
    from core.db import transaction
    with transaction() as conn:
        before = conn.execute(
            "SELECT code,signed_density FROM teaching_specimens WHERE code='CLS-004'"
        ).fetchone()
        # 迁移已为历史行补 LEGACY-CLASSIC 口径且 canonical 非空。
        nulls = conn.execute(
            "SELECT count(*) AS n FROM acoustic_checks "
            "WHERE scale_code IS NULL OR canonical_response IS NULL"
        ).fetchone()["n"]
    assert nulls == 0

    payload = make_batch_payload("legacy-batch", scale_code="LEGACY-CLASSIC", n=12)
    resp = client.post("/sound-batches", json=payload, headers=auth(tokens["operator"]))
    assert resp.status_code == 202
    drain_jobs(conn_factory)

    with transaction() as conn:
        after = conn.execute(
            "SELECT signed_density FROM teaching_specimens WHERE code='CLS-004'"
        ).fetchone()
    # 批次判定流程不改写任何样本的档案旧签。
    assert after["signed_density"] == before["signed_density"]


def test_issued_slip_and_old_label_survive_reingestion(client, tokens, conn_factory):
    """完整复核单链路：签发的复核单与旧签在后续批次重跑后仍按原样回读。"""
    # 1) 造一条 review 件（读数与档案签不符，进隔离复核）。
    canonical = jittered(BASES["dense"], spread=0.4)
    resp = client.post(
        "/specimens/CLS-004/sound-check",
        json={"response": canonical, "scale_code": "CANONICAL"},
        headers=auth(tokens["operator"]),
    )
    check_id = resp.json()["check_id"]
    drain_jobs(conn_factory)
    case = client.get(f"/sound-checks/{check_id}", headers=auth(tokens["viewer"])).json()
    assert case["check"]["state"] == "review"

    # 2) 操作员送隔离格。
    placed = client.post(
        f"/sound-checks/{check_id}/cubby",
        json={"cubby_code": "CUBE-I"}, headers=auth(tokens["operator"]),
    )
    assert placed.status_code == 201, placed.text

    # 3) 管理员独立复核并签发 dense 复核单（第二读数不同但同类高置信）。
    second = jittered(BASES["dense"], spread=0.4)
    slip = client.post(
        f"/sound-checks/{check_id}/density-slip",
        json={"proof": "PROOF-0001", "second_response": second,
              "scale_code": "CANONICAL", "authorized_density": "dense"},
        headers=auth(tokens["admin"]),
    )
    assert slip.status_code == 201, slip.text
    signed = slip.json()

    history = client.get(f"/sound-checks/{check_id}", headers=auth(tokens["viewer"])).json()
    assert history["density_slip"]["proof"] == "PROOF-0001"
    assert history["density_slip"]["authorized_density"] == "dense"

    # 4) 用新刻度重跑同一物理读数的批次，已签发复核单与新签保持原样。
    payload = {
        "batch_key": "post-slip-rerun", "scale_code": "SCALE-V2",
        "readings": [{
            "reading_key": "AGAIN", "specimen_code": "CLS-004",
            "response": to_scale(canonical, "SCALE-V2"),
        }],
    }
    # 该样本已有未归档在办件，新登记受唯一在办索引约束；先转入正式格再重跑。
    blocked = client.post("/sound-batches", json=payload, headers=auth(tokens["operator"]))
    assert blocked.status_code in (202, 409)

    moved = client.post(
        f"/sound-checks/{check_id}/cubby",
        json={"cubby_code": "CUBE-D"}, headers=auth(tokens["operator"]),
    )
    assert moved.status_code == 201, moved.text

    rerun = client.post("/sound-batches", json=payload, headers=auth(tokens["operator"]))
    assert rerun.status_code == 202, rerun.text
    drain_jobs(conn_factory)

    # 已签发复核单原样可查。
    history2 = client.get(f"/sound-checks/{check_id}", headers=auth(tokens["viewer"])).json()
    assert history2["density_slip"] == history["density_slip"]
    assert history2["check"]["state"] == "filed"

    from core.db import transaction
    with transaction() as conn:
        label = conn.execute(
            "SELECT signed_density FROM teaching_specimens WHERE code='CLS-004'"
        ).fetchone()
    assert label["signed_density"] == signed["authorized_density"] == "dense"


def test_batch_rejects_conflicting_scale_on_rerun(client, tokens):
    payload = make_batch_payload("scale-conflict-batch", n=6)
    first = client.post("/sound-batches", json=payload, headers=auth(tokens["operator"]))
    assert first.status_code == 202
    conflict = client.post(
        "/sound-batches", json=dict(payload, scale_code="SCALE-V2"),
        headers=auth(tokens["operator"]),
    )
    assert conflict.status_code == 409


def test_unknown_specimen_rejects_whole_batch(client, tokens):
    payload = make_batch_payload("bad-specimen-batch", n=3)
    payload["readings"][1]["specimen_code"] = "GHOST-999"
    resp = client.post("/sound-batches", json=payload, headers=auth(tokens["operator"]))
    assert resp.status_code == 404
    # 整批拒绝，不留半截数据。
    detail = client.get(
        "/sound-batches/bad-specimen-batch", headers=auth(tokens["viewer"])
    )
    assert detail.status_code == 404


def test_all_zero_batch_processes_without_job(client, tokens):
    payload = make_batch_payload("all-zero-batch", n=5, zero_indexes=tuple(range(5)))
    resp = client.post("/sound-batches", json=payload, headers=auth(tokens["operator"]))
    assert resp.status_code == 202
    body = resp.json()
    assert body["queued"] == 0 and body["job"] is None and body["zero_readings"] == 5
    detail = client.get(
        "/sound-batches/all-zero-batch", headers=auth(tokens["viewer"])
    ).json()
    assert detail["batch"]["state"] == "processed"
    assert detail["total"] == 5 and len(detail["zero_readings"]) == 5
    pending = client.get(
        "/pending-rechecks?batch_key=all-zero-batch", headers=auth(tokens["viewer"])
    ).json()
    assert pending["count"] == 0


def test_viewer_cannot_ingest(client, tokens):
    payload = make_batch_payload("forbidden-batch", n=3)
    resp = client.post("/sound-batches", json=payload, headers=auth(tokens["viewer"]))
    assert resp.status_code == 403


def test_duplicate_reading_key_inside_batch_rejected(client, tokens):
    payload = make_batch_payload("dup-key-batch", n=4)
    payload["readings"][2]["reading_key"] = payload["readings"][0]["reading_key"]
    resp = client.post("/sound-batches", json=payload, headers=auth(tokens["operator"]))
    assert resp.status_code == 409


def test_role_gates_on_single_entry(client, tokens):
    resp = client.post(
        "/specimens/CLS-020/sound-check",
        json={"response": jittered(BASES["airy"])},
        headers=auth(tokens["viewer"]),
    )
    assert resp.status_code == 403
