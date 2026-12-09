CREATE TABLE teaching_specimens(
    code text PRIMARY KEY,label text NOT NULL,
    signed_density text NOT NULL CHECK(signed_density IN ('airy','mixed','dense'))
);
CREATE TABLE specimen_cubbies(
    code text PRIMARY KEY,
    family text NOT NULL CHECK(family IN ('isolation','airy','mixed','dense')),
    capacity smallint NOT NULL CHECK(capacity BETWEEN 1 AND 8),
    CHECK(family<>'isolation' OR capacity=1)
);
CREATE TABLE library_knocks(
    fingerprint text PRIMARY KEY,
    density text NOT NULL CHECK(density IN ('airy','mixed','dense')),
    response double precision[] NOT NULL CHECK(cardinality(response)=6)
);
