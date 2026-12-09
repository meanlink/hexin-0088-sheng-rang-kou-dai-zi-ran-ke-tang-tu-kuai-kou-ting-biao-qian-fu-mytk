CREATE TABLE acoustic_checks(
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    specimen_code text NOT NULL REFERENCES teaching_specimens(code),
    teacher bigint NOT NULL REFERENCES users(id),
    response double precision[] NOT NULL CHECK(cardinality(response)=6),
    state text NOT NULL DEFAULT 'queued' CHECK(state IN ('queued','matched','review','isolated','relabelled','filed')),
    job_id bigint REFERENCES jobs(id),
    inferred_density text CHECK(inferred_density IN ('airy','mixed','dense')),
    confidence double precision CHECK(confidence BETWEEN 0 AND 1),
    factor_x double precision,
    factor_y double precision
);
CREATE UNIQUE INDEX one_specimen_in_work ON acoustic_checks(specimen_code) WHERE state<>'filed';
