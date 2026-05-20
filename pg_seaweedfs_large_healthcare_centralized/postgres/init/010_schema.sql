CREATE SCHEMA IF NOT EXISTS hc_bench;

CREATE TABLE IF NOT EXISTS hc_bench.file_records (
    record_id     TEXT PRIMARY KEY,
    record_type   TEXT NOT NULL CHECK (record_type IN ('encounter', 'lab', 'imaging')),
    s3_bucket     TEXT NOT NULL,
    s3_key        TEXT NOT NULL,
    sha256        CHAR(64) NOT NULL,
    size_bytes    BIGINT NOT NULL CHECK (size_bytes >= 0),
    owner_msp     TEXT NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS file_records_type_idx
    ON hc_bench.file_records (record_type);
