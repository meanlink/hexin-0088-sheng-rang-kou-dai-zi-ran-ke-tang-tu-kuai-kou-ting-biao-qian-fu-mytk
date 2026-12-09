import os
import sys
import uuid
from pathlib import Path

import fakeredis
import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

# 测试库与本地用户态 Postgres 隔离，每个测试会话单独建库。
ADMIN_DSN = "postgresql://hexin@127.0.0.1:18017/postgres"
TEST_DB = f"hexin_test_{uuid.uuid4().hex[:8]}"
DSN = f"postgresql://hexin@127.0.0.1:18017/{TEST_DB}"


@pytest.fixture(scope="session")
def monkeypatch_session():
    from _pytest.monkeypatch import MonkeyPatch
    patch = MonkeyPatch()
    yield patch
    patch.undo()


def _admin_conn():
    import psycopg
    return psycopg.connect(ADMIN_DSN, autocommit=True, connect_timeout=5)


@pytest.fixture(scope="session", autouse=True)
def environment(monkeypatch_session):
    import psycopg
    with _admin_conn() as conn:
        conn.execute(f"DROP DATABASE IF EXISTS {TEST_DB}")
        conn.execute(f"CREATE DATABASE {TEST_DB}")
    monkeypatch_session.setenv("DATABASE_URL", DSN)
    monkeypatch_session.setenv("REDIS_URL", "redis://localhost:6399/0")
    monkeypatch_session.setenv("PROJECT_ID", "hexin-test")
    monkeypatch_session.setenv(
        "JWT_SECRET", "test-secret-test-secret-test-secret-0123456789"
    )
    monkeypatch_session.setenv("SEED_DEMO", "false")

    import core.readiness as readiness
    fake = fakeredis.FakeStrictRedis(server=fakeredis.FakeServer())
    monkeypatch_session.setattr(readiness, "cache", fake)

    from core.bootstrap import migrate
    migrate()
    from core.db import transaction
    from core.passwords import encode_password
    from domain.seed import seed
    with transaction() as conn:
        for role in ("admin", "operator", "viewer"):
            conn.execute(
                "INSERT INTO users(username,password,role) VALUES (%s,%s,%s)",
                (role, encode_password(f"{role}-pw"), role),
            )
        seed(conn)
    yield
    with _admin_conn() as conn:
        conn.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname=%s AND pid<>pg_backend_pid()", (TEST_DB,)
        )
        conn.execute(f"DROP DATABASE IF EXISTS {TEST_DB}")


@pytest.fixture(autouse=True)
def clean_tables(environment):
    """每个用例前清空业务数据，避免在办唯一索引跨用例冲突；保留字典与账号。"""
    from core.db import transaction
    with transaction() as conn:
        conn.execute(
            "TRUNCATE density_slips,cubby_entries,acoustic_checks,"
            "sound_check_batches,jobs,audit_events RESTART IDENTITY CASCADE"
        )
        # 与 domain.seed 的轮转口径保持一致：i%3 -> airy/mixed/dense（i 从 0 起）。
        conn.execute(
            "UPDATE teaching_specimens SET signed_density=CASE "
            "WHEN code IN ('CLAY-4','CLAY-5') THEN 'airy' "
            "ELSE (ARRAY['airy','mixed','dense'])[mod(substring(code FROM '[0-9]+')::int - 1,3)+1] END"
        )


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture
def tokens(client):
    out = {}
    for role in ("admin", "operator", "viewer"):
        resp = client.post(
            "/auth/login", json={"username": role, "password": f"{role}-pw"}
        )
        assert resp.status_code == 200, resp.text
        out[role] = resp.json()["access_token"]
    return out


def auth(token):
    return {"Authorization": f"Bearer {token}"}
