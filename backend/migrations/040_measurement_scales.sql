-- 叩听刻度（单位口径）：所有读数统一折算到 CANONICAL 基准刻度后再判密度。
-- 更早一批没有写单位的叩听记录，按 LEGACY-CLASSIC 旧刻度补齐口径。
CREATE TABLE measurement_scales(
    code text PRIMARY KEY,
    label text NOT NULL,
    -- canonical_value = raw_value * gain + bias
    gain double precision NOT NULL CHECK(gain > 0),
    bias double precision NOT NULL DEFAULT 0,
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);

INSERT INTO measurement_scales(code,label,gain,bias,active) VALUES
    ('CANONICAL','标准六频带刻度（基准单位）',1.0,0.0,true),
    ('LEGACY-CLASSIC','旧版叩听刻度（早期无单位记录补口径）',0.8,4.0,true),
    ('SCALE-V2','上周更换后的新刻度',1.25,-5.0,true)
ON CONFLICT DO NOTHING;

-- 早读批次：一次收齐全班读数，按批次回读待复测清单；批次键保证重跑幂等。
CREATE TABLE sound_check_batches(
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_key text NOT NULL UNIQUE,
    scale_code text NOT NULL REFERENCES measurement_scales(code),
    note text,
    state text NOT NULL DEFAULT 'open' CHECK(state IN ('open','processed')),
    job_id bigint REFERENCES jobs(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    processed_at timestamptz
);

-- 全零读数单独成态，不归入任何密度类别。
ALTER TABLE acoustic_checks DROP CONSTRAINT acoustic_checks_state_check;
ALTER TABLE acoustic_checks ADD CONSTRAINT acoustic_checks_state_check
    CHECK(state IN ('queued','matched','review','isolated','relabelled','filed','zero'));

ALTER TABLE acoustic_checks ADD COLUMN batch_id bigint REFERENCES sound_check_batches(id);
ALTER TABLE acoustic_checks ADD COLUMN reading_key text;
ALTER TABLE acoustic_checks ADD COLUMN scale_code text REFERENCES measurement_scales(code);
ALTER TABLE acoustic_checks ADD COLUMN canonical_response double precision[];

-- 早期无单位记录按旧刻度补口径
UPDATE acoustic_checks
SET scale_code='LEGACY-CLASSIC',
    canonical_response=ARRAY(
        SELECT v * 0.8 + 4.0 FROM unnest(response) AS v
    )
WHERE scale_code IS NULL;
UPDATE acoustic_checks SET scale_code='CANONICAL' WHERE scale_code IS NULL;
ALTER TABLE acoustic_checks ALTER COLUMN scale_code SET NOT NULL;
UPDATE acoustic_checks SET canonical_response=response
WHERE canonical_response IS NULL AND cardinality(response)=6;
ALTER TABLE acoustic_checks ALTER COLUMN canonical_response SET NOT NULL;
ALTER TABLE acoustic_checks ADD CONSTRAINT acoustic_checks_canonical_six
    CHECK(cardinality(canonical_response)=6);

-- 同一批次内同一读数键只能登记一次：恢复重跑同一批不新增重复件。
CREATE UNIQUE INDEX one_reading_per_batch
    ON acoustic_checks(batch_id, reading_key)
    WHERE batch_id IS NOT NULL;
CREATE INDEX acoustic_checks_batch ON acoustic_checks(batch_id);
CREATE INDEX acoustic_checks_zero ON acoustic_checks(id) WHERE state='zero';
