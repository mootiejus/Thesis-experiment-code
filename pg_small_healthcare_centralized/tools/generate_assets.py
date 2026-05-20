#!/usr/bin/env python3
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "scenarios.json"
GENERATED_FIXTURES = ROOT / "generated" / "fixtures"
GENERATED_PGBENCH = ROOT / "generated" / "pgbench"
SCENARIO_METADATA_PATH = ROOT / "generated" / "scenario_metadata.json"

ASCII = "ascii"
READ_COLUMNS = {
    "encounter": [
        "record_id",
        "patient_id",
        "provider_id",
        "encounter_type",
        "department_code",
        "admission_time",
        "discharge_time",
        "status",
        "diagnosis_code",
        "triage_note",
        "care_plan_note",
        "discharge_note",
        "notes_primary",
        "notes_secondary",
    ],
    "lab": [
        "record_id",
        "patient_id",
        "provider_id",
        "test_code",
        "sample_type",
        "collected_at",
        "reported_at",
        "result_value",
        "unit",
        "reference_range",
        "abnormal_flag",
        "specimen_note",
        "clinical_note",
        "interpretation_note",
        "quality_note",
        "reference_note",
        "followup_note",
        "comments_a",
        "comments_b",
    ],
    "imaging": [
        "record_id",
        "patient_id",
        "provider_id",
        "study_uid",
        "modality",
        "body_part",
        "study_date",
        "series_count",
        "instance_count",
        "accession_number",
        "institution_name",
        "storage_reference",
        "integrity_hash",
        "description_short",
        "extended_metadata_large",
    ],
}
TABLE_METADATA = {
    "encounter": {
        "table": "hc_bench.encounter_metadata",
        "columns": "(patient_id, provider_id, encounter_type, department_code, admission_time, discharge_time, status, diagnosis_code, triage_note, care_plan_note, discharge_note, notes_primary, notes_secondary)",
        "truncate": "TRUNCATE TABLE hc_bench.encounter_metadata RESTART IDENTITY;",
    },
    "lab": {
        "table": "hc_bench.lab_result_metadata",
        "columns": "(patient_id, provider_id, test_code, sample_type, collected_at, reported_at, result_value, unit, reference_range, abnormal_flag, specimen_note, clinical_note, interpretation_note, quality_note, reference_note, followup_note, comments_a, comments_b)",
        "truncate": "TRUNCATE TABLE hc_bench.lab_result_metadata RESTART IDENTITY;",
    },
    "imaging": {
        "table": "hc_bench.imaging_study_header",
        "columns": "(patient_id, provider_id, study_uid, modality, body_part, study_date, series_count, instance_count, accession_number, institution_name, storage_reference, integrity_hash, description_short, extended_metadata_large)",
        "truncate": "TRUNCATE TABLE hc_bench.imaging_study_header RESTART IDENTITY;",
    },
}


def sql_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def make_filler(prefix: str, length: int) -> str:
    if length <= 0:
        return ""
    chunk = prefix.upper() + "|"
    out: list[str] = []
    total = 0
    idx = 0
    while total < length:
        piece = f"{chunk}{idx:08d}|"
        out.append(piece)
        total += len(piece.encode(ASCII))
        idx += 1
    return "".join(out).encode(ASCII)[:length].decode(ASCII)


def distribute(total: int, weights: list[int]) -> list[int]:
    if total < 0:
        total = 0
    weight_sum = sum(weights)
    raw = [total * weight // weight_sum for weight in weights]
    remainder = total - sum(raw)
    idx = 0
    while remainder > 0:
        raw[idx % len(raw)] += 1
        remainder -= 1
        idx += 1
    return raw


def text_bytes(values: list[str]) -> int:
    return sum(len(value.encode(ASCII)) for value in values)


def scenario_suffix(target_bytes: int) -> str:
    return str(target_bytes)


def batch_size_for(target_bytes: int) -> int:
    if target_bytes <= 4096:
        return 200
    if target_bytes <= 65536:
        return 50
    if target_bytes <= 262144:
        return 10
    if target_bytes <= 1048576:
        return 2
    return 1


@dataclass
class RowSpec:
    insert_sql: str
    preload_values_sql: str
    payload_bytes: int
    variable_bytes: dict[str, int]


class Builder:
    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config

    def build(self) -> None:
        GENERATED_FIXTURES.mkdir(parents=True, exist_ok=True)
        GENERATED_PGBENCH.mkdir(parents=True, exist_ok=True)
        for directory in (GENERATED_FIXTURES, GENERATED_PGBENCH):
            for old_file in directory.glob("*.sql"):
                old_file.unlink()

        scenario_metadata: list[dict[str, Any]] = []
        for scenario in self.config["scenarios"]:
            target_bytes = int(scenario["target_payload_bytes"])
            preload_rows = int(scenario["preload_rows"])
            suffix = scenario_suffix(target_bytes)
            metadata_entry: dict[str, Any] = {
                "target_payload_bytes": target_bytes,
                "preload_rows": preload_rows,
                "upload_transactions": int(scenario["upload_transactions"]),
                "read_transactions": int(scenario["read_transactions"]),
                "files": {},
                "record_types": {},
            }

            for record_type, record_cfg in self.config["record_types"].items():
                row = self.row_values(record_type, target_bytes, row_index=1)
                upload_script = self.render_upload_script(row)
                read_script = self.render_read_script(record_type, preload_rows)
                fixture_sql = self.render_fixture_sql(record_type, target_bytes, preload_rows)

                upload_file = GENERATED_PGBENCH / f"upload_{record_type}_{suffix}.sql"
                read_file = GENERATED_PGBENCH / f"read_{record_type}_{suffix}.sql"
                fixture_file = GENERATED_FIXTURES / f"{record_type}_{suffix}.sql"
                upload_file.write_text(upload_script, encoding="utf-8")
                read_file.write_text(read_script, encoding="utf-8")
                fixture_file.write_text(fixture_sql, encoding="utf-8")

                metadata_entry["files"][record_type] = {
                    "upload_script": str(upload_file.relative_to(ROOT)).replace("\\", "/"),
                    "read_script": str(read_file.relative_to(ROOT)).replace("\\", "/"),
                    "fixture_sql": str(fixture_file.relative_to(ROOT)).replace("\\", "/"),
                }
                metadata_entry["record_types"][record_type] = {
                    "profile": record_cfg["profile"],
                    "actual_payload_bytes": row.payload_bytes,
                    "variable_text_bytes": row.variable_bytes,
                }

            scenario_metadata.append(metadata_entry)

        SCENARIO_METADATA_PATH.write_text(json.dumps(scenario_metadata, indent=2), encoding="utf-8")

    def render_upload_script(self, row: RowSpec) -> str:
        return row.insert_sql + "\n"

    def render_read_script(self, record_type: str, preload_rows: int) -> str:
        table = TABLE_METADATA[record_type]["table"]
        cols = ",\n       ".join(READ_COLUMNS[record_type])
        return f"""\\set record_id random(1, {preload_rows})
BEGIN;
SELECT {cols}
  FROM {table}
 WHERE record_id = :record_id;
END;"""

    def render_fixture_sql(self, record_type: str, target_bytes: int, preload_rows: int) -> str:
        rows = [
            self.row_values(record_type, target_bytes, row_index=index + 1).preload_values_sql
            for index in range(preload_rows)
        ]
        table_meta = TABLE_METADATA[record_type]
        statements = ["BEGIN;", table_meta["truncate"]]
        batch_size = batch_size_for(target_bytes)
        for index in range(0, len(rows), batch_size):
            batch = rows[index:index + batch_size]
            statements.append(
                f"INSERT INTO {table_meta['table']} {table_meta['columns']}\nVALUES\n  " + ",\n  ".join(batch) + ";"
            )
        statements.append("COMMIT;")
        return "\n\n".join(statements) + "\n"

    def row_values(self, record_type: str, target_bytes: int, row_index: int) -> RowSpec:
        if record_type == "encounter":
            return self._encounter_row(target_bytes, row_index)
        if record_type == "lab":
            return self._lab_row(target_bytes, row_index)
        return self._imaging_row(target_bytes, row_index)

    def _encounter_row(self, target_bytes: int, row_index: int) -> RowSpec:
        encounter_type = "E"
        department_code = "D"
        status = "C"
        diagnosis_code = "I10"
        fixed_text = [encounter_type, department_code, status, diagnosis_code]
        triage_len, care_len, discharge_len, primary_len, secondary_len = distribute(
            target_bytes - text_bytes(fixed_text),
            [15, 12, 10, 55, 8],
        )
        triage_note = make_filler(f"ECT{row_index}", triage_len)
        care_plan_note = make_filler(f"ECC{row_index}", care_len)
        discharge_note = make_filler(f"ECD{row_index}", discharge_len)
        notes_primary = make_filler(f"ECP{row_index}", primary_len)
        notes_secondary = make_filler(f"ECS{row_index}", secondary_len)
        payload_bytes = text_bytes(
            [*fixed_text, triage_note, care_plan_note, discharge_note, notes_primary, notes_secondary]
        )
        variable_bytes = {
            "triage_note": triage_len,
            "care_plan_note": care_len,
            "discharge_note": discharge_len,
            "notes_primary": primary_len,
            "notes_secondary": secondary_len,
        }
        preload = (
            f"({1000000 + row_index}, {(row_index % 50) + 1}, {sql_quote(encounter_type)}, "
            f"{sql_quote(department_code)}, TIMESTAMPTZ '2026-01-01 00:00:00+00' + INTERVAL '{row_index} seconds', "
            f"TIMESTAMPTZ '2026-01-01 00:05:00+00' + INTERVAL '{row_index} seconds', {sql_quote(status)}, "
            f"{sql_quote(diagnosis_code)}, {sql_quote(triage_note)}, {sql_quote(care_plan_note)}, "
            f"{sql_quote(discharge_note)}, {sql_quote(notes_primary)}, {sql_quote(notes_secondary)})"
        )
        insert = f"""\\set patient_id random(1000000, 9999999)
\\set provider_id random(1, 50)
BEGIN;
INSERT INTO hc_bench.encounter_metadata (
    patient_id,
    provider_id,
    encounter_type,
    department_code,
    admission_time,
    discharge_time,
    status,
    diagnosis_code,
    triage_note,
    care_plan_note,
    discharge_note,
    notes_primary,
    notes_secondary
) VALUES (
    :patient_id,
    :provider_id,
    {sql_quote(encounter_type)},
    {sql_quote(department_code)},
    clock_timestamp(),
    clock_timestamp(),
    {sql_quote(status)},
    {sql_quote(diagnosis_code)},
    {sql_quote(triage_note)},
    {sql_quote(care_plan_note)},
    {sql_quote(discharge_note)},
    {sql_quote(notes_primary)},
    {sql_quote(notes_secondary)}
);
END;"""
        return RowSpec(insert_sql=insert, preload_values_sql=preload, payload_bytes=payload_bytes, variable_bytes=variable_bytes)

    def _lab_row(self, target_bytes: int, row_index: int) -> RowSpec:
        test_code = "T1"
        sample_type = "B"
        unit = "U"
        reference_range = "R"
        abnormal_flag = "N"
        fixed_text = [test_code, sample_type, unit, reference_range, abnormal_flag]
        lengths = distribute(target_bytes - text_bytes(fixed_text), [1, 1, 1, 1, 1, 1, 1, 1])
        specimen_note = make_filler(f"LSP{row_index}", lengths[0])
        clinical_note = make_filler(f"LCL{row_index}", lengths[1])
        interpretation_note = make_filler(f"LIN{row_index}", lengths[2])
        quality_note = make_filler(f"LQU{row_index}", lengths[3])
        reference_note = make_filler(f"LRE{row_index}", lengths[4])
        followup_note = make_filler(f"LFO{row_index}", lengths[5])
        comments_a = make_filler(f"LCA{row_index}", lengths[6])
        comments_b = make_filler(f"LCB{row_index}", lengths[7])
        payload_bytes = text_bytes(
            [
                *fixed_text,
                specimen_note,
                clinical_note,
                interpretation_note,
                quality_note,
                reference_note,
                followup_note,
                comments_a,
                comments_b,
            ]
        )
        variable_bytes = {
            "specimen_note": lengths[0],
            "clinical_note": lengths[1],
            "interpretation_note": lengths[2],
            "quality_note": lengths[3],
            "reference_note": lengths[4],
            "followup_note": lengths[5],
            "comments_a": lengths[6],
            "comments_b": lengths[7],
        }
        result_value = f"{(row_index % 200) / 3.0 + 20.0:.2f}"
        preload = (
            f"({2000000 + row_index}, {(row_index % 50) + 1}, {sql_quote(test_code)}, {sql_quote(sample_type)}, "
            f"TIMESTAMPTZ '2026-01-01 01:00:00+00' + INTERVAL '{row_index} seconds', "
            f"TIMESTAMPTZ '2026-01-01 01:05:00+00' + INTERVAL '{row_index} seconds', {result_value}, "
            f"{sql_quote(unit)}, {sql_quote(reference_range)}, {sql_quote(abnormal_flag)}, {sql_quote(specimen_note)}, "
            f"{sql_quote(clinical_note)}, {sql_quote(interpretation_note)}, {sql_quote(quality_note)}, "
            f"{sql_quote(reference_note)}, {sql_quote(followup_note)}, {sql_quote(comments_a)}, {sql_quote(comments_b)})"
        )
        insert = f"""\\set patient_id random(1000000, 9999999)
\\set provider_id random(1, 50)
BEGIN;
INSERT INTO hc_bench.lab_result_metadata (
    patient_id,
    provider_id,
    test_code,
    sample_type,
    collected_at,
    reported_at,
    result_value,
    unit,
    reference_range,
    abnormal_flag,
    specimen_note,
    clinical_note,
    interpretation_note,
    quality_note,
    reference_note,
    followup_note,
    comments_a,
    comments_b
) VALUES (
    :patient_id,
    :provider_id,
    {sql_quote(test_code)},
    {sql_quote(sample_type)},
    clock_timestamp(),
    clock_timestamp(),
    41.25,
    {sql_quote(unit)},
    {sql_quote(reference_range)},
    {sql_quote(abnormal_flag)},
    {sql_quote(specimen_note)},
    {sql_quote(clinical_note)},
    {sql_quote(interpretation_note)},
    {sql_quote(quality_note)},
    {sql_quote(reference_note)},
    {sql_quote(followup_note)},
    {sql_quote(comments_a)},
    {sql_quote(comments_b)}
);
END;"""
        return RowSpec(insert_sql=insert, preload_values_sql=preload, payload_bytes=payload_bytes, variable_bytes=variable_bytes)

    def _imaging_row(self, target_bytes: int, row_index: int) -> RowSpec:
        study_uid = f"1.2.3.{(row_index % 10) + 1}"
        modality = "M"
        body_part = "H"
        accession_number = f"A{row_index % 10}"
        institution_name = "H1"
        storage_reference = f"S{row_index % 10}"
        integrity_hash = f"{row_index:08x}{row_index:08x}"
        fixed_text = [
            study_uid,
            modality,
            body_part,
            accession_number,
            institution_name,
            storage_reference,
            integrity_hash,
        ]
        description_len, metadata_len = distribute(target_bytes - text_bytes(fixed_text), [12, 88])
        description_short = make_filler(f"IMD{row_index}", description_len)
        extended_metadata_large = make_filler(f"IMM{row_index}", metadata_len)
        payload_bytes = text_bytes([*fixed_text, description_short, extended_metadata_large])
        variable_bytes = {
            "description_short": description_len,
            "extended_metadata_large": metadata_len,
        }
        preload = (
            f"({3000000 + row_index}, {(row_index % 50) + 1}, {sql_quote(study_uid)}, {sql_quote(modality)}, "
            f"{sql_quote(body_part)}, TIMESTAMPTZ '2026-01-01 02:00:00+00' + INTERVAL '{row_index} seconds', "
            f"12, 480, {sql_quote(accession_number)}, {sql_quote(institution_name)}, {sql_quote(storage_reference)}, "
            f"{sql_quote(integrity_hash)}, {sql_quote(description_short)}, {sql_quote(extended_metadata_large)})"
        )
        insert = f"""\\set patient_id random(1000000, 9999999)
\\set provider_id random(1, 50)
BEGIN;
INSERT INTO hc_bench.imaging_study_header (
    patient_id,
    provider_id,
    study_uid,
    modality,
    body_part,
    study_date,
    series_count,
    instance_count,
    accession_number,
    institution_name,
    storage_reference,
    integrity_hash,
    description_short,
    extended_metadata_large
) VALUES (
    :patient_id,
    :provider_id,
    {sql_quote(study_uid)},
    {sql_quote(modality)},
    {sql_quote(body_part)},
    clock_timestamp(),
    12,
    480,
    {sql_quote(accession_number)},
    {sql_quote(institution_name)},
    {sql_quote(storage_reference)},
    {sql_quote(integrity_hash)},
    {sql_quote(description_short)},
    {sql_quote(extended_metadata_large)}
);
END;"""
        return RowSpec(insert_sql=insert, preload_values_sql=preload, payload_bytes=payload_bytes, variable_bytes=variable_bytes)


def main() -> None:
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    Builder(config).build()
    print("[OK] generated pgbench scripts, fixture SQL files, and scenario metadata")


if __name__ == "__main__":
    main()
