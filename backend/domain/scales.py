"""叩听刻度（单位口径）。

同一读数换刻度后仍要判成原密度：登记时保留原始读数与所用刻度，
再按 canonical = raw * gain + offset 折算到统一基准刻度，
所有判密度逻辑只消费基准刻度下的 canonical_response。
"""
from core.errors import DomainError

CANONICAL = "CANONICAL"


def get(conn, code: str, *, lock: bool = False):
    query = "SELECT * FROM measurement_scales WHERE code=%s" + (" FOR UPDATE" if lock else "")
    row = conn.execute(query, (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Measurement scale was not found")
    if not row["active"]:
        raise DomainError(409, "Measurement scale is no longer active")
    return row


def normalize(conn, values: list[float], scale_code: str) -> tuple[list[float], dict]:
    """把原始读数折算为基准刻度读数。全零保持全零（不产生偏移量污染）。"""
    scale = get(conn, scale_code)
    if all(v == 0 for v in values):
        return [0.0] * len(values), scale
    return [float(v) * scale["gain"] + scale["bias"] for v in values], scale


def list_scales(conn):
    return conn.execute(
        "SELECT code,label,gain,bias,active,created_at "
        "FROM measurement_scales ORDER BY code"
    ).fetchall()
