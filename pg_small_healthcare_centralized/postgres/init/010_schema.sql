CREATE SCHEMA IF NOT EXISTS hc_bench;

CREATE TABLE IF NOT EXISTS hc_bench.encounter_metadata (
    record_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    patient_id BIGINT NOT NULL,
    provider_id INTEGER NOT NULL,
    encounter_type TEXT NOT NULL,
    department_code TEXT NOT NULL,
    admission_time TIMESTAMPTZ NOT NULL,
    discharge_time TIMESTAMPTZ NOT NULL,
    status TEXT NOT NULL,
    diagnosis_code TEXT NOT NULL,
    triage_note TEXT NOT NULL,
    care_plan_note TEXT NOT NULL,
    discharge_note TEXT NOT NULL,
    notes_primary TEXT NOT NULL,
    notes_secondary TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS hc_bench.lab_result_metadata (
    record_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    patient_id BIGINT NOT NULL,
    provider_id INTEGER NOT NULL,
    test_code TEXT NOT NULL,
    sample_type TEXT NOT NULL,
    collected_at TIMESTAMPTZ NOT NULL,
    reported_at TIMESTAMPTZ NOT NULL,
    result_value NUMERIC(10,2) NOT NULL,
    unit TEXT NOT NULL,
    reference_range TEXT NOT NULL,
    abnormal_flag TEXT NOT NULL,
    specimen_note TEXT NOT NULL,
    clinical_note TEXT NOT NULL,
    interpretation_note TEXT NOT NULL,
    quality_note TEXT NOT NULL,
    reference_note TEXT NOT NULL,
    followup_note TEXT NOT NULL,
    comments_a TEXT NOT NULL,
    comments_b TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS hc_bench.imaging_study_header (
    record_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    patient_id BIGINT NOT NULL,
    provider_id INTEGER NOT NULL,
    study_uid TEXT NOT NULL,
    modality TEXT NOT NULL,
    body_part TEXT NOT NULL,
    study_date TIMESTAMPTZ NOT NULL,
    series_count INTEGER NOT NULL,
    instance_count INTEGER NOT NULL,
    accession_number TEXT NOT NULL,
    institution_name TEXT NOT NULL,
    storage_reference TEXT NOT NULL,
    integrity_hash TEXT NOT NULL,
    description_short TEXT NOT NULL,
    extended_metadata_large TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_encounter_patient_id
    ON hc_bench.encounter_metadata (patient_id);

CREATE INDEX IF NOT EXISTS idx_lab_result_patient_id
    ON hc_bench.lab_result_metadata (patient_id);

CREATE INDEX IF NOT EXISTS idx_imaging_patient_id
    ON hc_bench.imaging_study_header (patient_id);
