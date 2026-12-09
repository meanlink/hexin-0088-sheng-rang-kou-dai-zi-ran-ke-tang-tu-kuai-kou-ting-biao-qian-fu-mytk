from random import Random


def seed(conn):
    for code,name,kind in (("CLAY-4","潮湾叩听土样","airy"),("CLAY-5","松石园对照样","airy")):
        conn.execute(
            "INSERT INTO teaching_specimens(code,label,signed_density) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
            (code,name,kind),
        )
    for code,family,size in (("CUBE-I","isolation",1),("CUBE-A","airy",3),("CUBE-D","dense",2),("CUBE-M","mixed",2)):
        conn.execute(
            "INSERT INTO specimen_cubbies(code,family,capacity) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
            (code,family,size),
        )
    bases={"airy":[23,48,59,44,31,21],"mixed":[45,47,42,34,32,29],"dense":[65,41,22,20,38,48]}
    rand=Random(88)
    for kind,basis in bases.items():
        for i in range(34):
            noise=rand.uniform(-2.5,2.5)
            values=[float(n+noise+rand.uniform(-1.8,1.8)) for n in basis]
            conn.execute(
                "INSERT INTO library_knocks(fingerprint,density,response) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                (f"REF-{kind}-{i:02}",kind,values),
            )
