from random import Random

DENSITIES = ("airy", "mixed", "dense")


def seed(conn):
    for code, name, kind in (("CLAY-4", "潮湾叩听土样", "airy"), ("CLAY-5", "松石园对照样", "airy")):
        conn.execute(
            "INSERT INTO teaching_specimens(code,label,signed_density) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
            (code, name, kind),
        )
    # 全班 360 个样本，供早读整班批次登记；密度签轮转分配。
    for i in range(360):
        code = f"CLS-{i + 1:03d}"
        conn.execute(
            "INSERT INTO teaching_specimens(code,label,signed_density) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
            (code, f"课堂样本{i + 1:03d}", DENSITIES[i % 3]),
        )
    # 额外备用样本，供整班批次之外的单条复核/刻度校验，不占 360 个在读名额。
    for i in range(360, 369):
        code = f"CLS-{i + 1:03d}"
        conn.execute(
            "INSERT INTO teaching_specimens(code,label,signed_density) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
            (code, f"备用样本{i + 1:03d}", DENSITIES[i % 3]),
        )
    for code, family, size in (
        ("CUBE-I", "isolation", 1), ("CUBE-A", "airy", 3),
        ("CUBE-D", "dense", 2), ("CUBE-M", "mixed", 2),
    ):
        conn.execute(
            "INSERT INTO specimen_cubbies(code,family,capacity) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
            (code, family, size),
        )
    bases = {"airy": [23, 48, 59, 44, 31, 21], "mixed": [45, 47, 42, 34, 32, 29], "dense": [65, 41, 22, 20, 38, 48]}
    rand = Random(88)
    for kind, basis in bases.items():
        for i in range(34):
            noise = rand.uniform(-2.5, 2.5)
            values = [float(n + noise + rand.uniform(-1.8, 1.8)) for n in basis]
            conn.execute(
                "INSERT INTO library_knocks(fingerprint,density,response) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                (f"REF-{kind}-{i:02}", kind, values),
            )
