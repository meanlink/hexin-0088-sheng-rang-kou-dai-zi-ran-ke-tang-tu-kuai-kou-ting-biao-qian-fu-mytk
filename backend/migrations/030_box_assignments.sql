CREATE TABLE cubby_entries(
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    check_id bigint NOT NULL REFERENCES acoustic_checks(id),
    cubby_code text NOT NULL REFERENCES specimen_cubbies(code),
    deposited_by bigint NOT NULL REFERENCES users(id),
    state text NOT NULL DEFAULT 'active' CHECK(state IN ('active','removed')),
    placed_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX one_active_slot ON cubby_entries(check_id) WHERE state='active';
CREATE TABLE density_slips(
    check_id bigint PRIMARY KEY REFERENCES acoustic_checks(id),
    authorized_density text NOT NULL CHECK(authorized_density IN ('airy','mixed','dense')),
    curator bigint NOT NULL REFERENCES users(id),
    proof text NOT NULL UNIQUE,
    second_response double precision[] NOT NULL CHECK(cardinality(second_response)=6),
    second_confidence double precision NOT NULL CHECK(second_confidence BETWEEN 0 AND 1)
);
