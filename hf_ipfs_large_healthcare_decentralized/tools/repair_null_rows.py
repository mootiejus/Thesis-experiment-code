#!/usr/bin/env python3
"""Re-parse per-tx detail CSVs for results.csv rows that landed with null
latency despite success_rate=1.0.

Root cause: when caliper exits, the workload module's `fs.appendFileSync`
writes to `operation_details.csv` are not always durable on the host
bind-mount yet. `run_scenario.py` invokes `parse_caliper.py` immediately
after caliper exits, so for some scenarios the parser sees a header-only
file and emits null metrics. The per-tx data shows up on disk seconds (or
minutes) later, after which the row is fully recoverable by re-running the
parser. This script does that recovery in place.

Scenarios where the detail file is *still* empty (only the header) cannot
be recovered from saved artifacts -- those need to be re-run.
"""

from __future__ import annotations

import csv
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS_CSV = ROOT / "results" / "results.csv"
RESULTS_RAW = ROOT / "results" / "raw"
RESULTS_PARSED = ROOT / "results" / "parsed"
PARSE_CALIPER = ROOT / "tools" / "parse_caliper.py"


def needs_repair(row: dict[str, str]) -> bool:
    return row.get("success_rate") == "1.0" and row.get("latency_min_ms", "") == ""


def detail_csv_has_data(detail_log: Path) -> bool:
    if not detail_log.exists():
        return False
    with detail_log.open(encoding="utf-8") as handle:
        reader = csv.reader(handle)
        try:
            next(reader)  # skip header
        except StopIteration:
            return False
        for _ in reader:
            return True
    return False


def reparse(row: dict[str, str]) -> dict[str, str] | None:
    run_id = row["run_id"]
    raw_dir = RESULTS_RAW / run_id
    summary_file = raw_dir / "caliper_stdout.txt"
    detail_log = raw_dir / "operation_details.csv"
    if not detail_csv_has_data(detail_log):
        return None
    if not summary_file.exists():
        return None
    parsed_dir = RESULTS_PARSED / run_id
    parsed_dir.mkdir(parents=True, exist_ok=True)
    metrics_json = parsed_dir / "metrics.json"
    # parse_caliper.py always appends to its --output-csv; we don't want to
    # touch the real results.csv from this script, so direct it at a per-call
    # temp file we delete immediately afterwards.
    with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as tmp:
        scratch_csv = Path(tmp.name)
    try:
        proc = subprocess.run(
            [
                sys.executable,
                str(PARSE_CALIPER),
                "--summary-file",
                str(summary_file),
                "--record-type",
                row["record_type"],
                "--target-bytes",
                row["target_payload_bytes"],
                "--operation",
                row["operation"],
                "--run-id",
                run_id,
                "--output-json",
                str(metrics_json),
                "--output-csv",
                str(scratch_csv),
                "--serialized-record-bytes",
                row["serialized_record_bytes"],
                "--chaincode-function",
                row["chaincode_function"],
                "--detail-log",
                str(detail_log),
            ],
            cwd=ROOT,
            check=False,
            text=True,
            capture_output=True,
        )
    finally:
        scratch_csv.unlink(missing_ok=True)
    if proc.returncode != 0:
        sys.stderr.write(f"[ERROR] re-parse failed for {run_id}: {proc.stderr}\n")
        return None
    metrics = json.loads(metrics_json.read_text(encoding="utf-8"))
    return {key: ("" if value is None else str(value)) for key, value in metrics.items()}


def main() -> None:
    if not RESULTS_CSV.exists():
        sys.exit(f"Missing {RESULTS_CSV}")
    with RESULTS_CSV.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)

    repaired: list[str] = []
    unrecoverable: list[str] = []
    for index, row in enumerate(rows):
        if not needs_repair(row):
            continue
        new = reparse(row)
        if new is None:
            unrecoverable.append(row["run_id"])
            continue
        # Reformat numeric fields the same way the original parser does.
        # parse_caliper.py serialises floats via Python's str(), so reuse
        # whatever it just wrote rather than guessing.
        for key in fieldnames:
            if key in new:
                row[key] = new[key]
        rows[index] = row
        repaired.append(row["run_id"])

    backup = RESULTS_CSV.with_suffix(".csv.bak")
    shutil.copy2(RESULTS_CSV, backup)
    with RESULTS_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})

    print(f"Backup: {backup}")
    print(f"Repaired {len(repaired)} row(s):")
    for run_id in repaired:
        print(f"  - {run_id}")
    if unrecoverable:
        print(f"\nUnrecoverable from saved artifacts ({len(unrecoverable)}):")
        for run_id in unrecoverable:
            print(f"  - {run_id}")
        print("These have only a header in operation_details.csv. Re-run them.")


if __name__ == "__main__":
    main()
