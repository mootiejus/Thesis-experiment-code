#!/usr/bin/env python3
"""Aggregate operation_details.csv + harness_summary.json into per-run metrics.

Output columns mirror the PostgreSQL small experiment's parse_pgbench.py so
existing aggregation/plotting tooling keeps working unchanged.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from statistics import mean, median


def read_detail_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def numeric_values(rows: list[dict[str, str]], field: str, *, successful_only: bool = True) -> list[float]:
    out: list[float] = []
    for row in rows:
        if successful_only and row.get("success") != "1":
            continue
        raw = row.get(field, "")
        if raw == "":
            continue
        try:
            out.append(float(raw))
        except ValueError:
            continue
    return out


def write_csv(csv_path: Path, metrics: dict) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not csv_path.exists()
    with csv_path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(metrics.keys()))
        if write_header:
            writer.writeheader()
        writer.writerow(metrics)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--detail-csv", required=True)
    parser.add_argument("--summary-json", required=True)
    parser.add_argument("--record-type", required=True)
    parser.add_argument("--target-bytes", required=True, type=int)
    parser.add_argument("--operation", required=True, choices=["upload", "read"])
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--output-json", required=True)
    parser.add_argument("--output-csv", required=True)
    args = parser.parse_args()

    summary = json.loads(Path(args.summary_json).read_text(encoding="utf-8"))
    all_rows = read_detail_rows(Path(args.detail_csv))

    # Drop overshoot rows; they are bookkeeping, not measurements.
    rows = [row for row in all_rows if row.get("failure_stage") != "overshoot_skip"]
    overshoot = [row for row in all_rows if row.get("failure_stage") == "overshoot_skip"]

    successes = [row for row in rows if row.get("success") == "1"]
    failures = [row for row in rows if row.get("success") != "1"]

    latencies = numeric_values(rows, "end_to_end_ms", successful_only=True)
    if latencies:
        latency_metrics = {
            "latency_min_ms": min(latencies),
            "latency_max_ms": max(latencies),
            "latency_median_ms": median(latencies),
            "latency_avg_ms": mean(latencies),
            "latency_samples": len(latencies),
        }
    else:
        latency_metrics = {
            "latency_min_ms": None,
            "latency_max_ms": None,
            "latency_median_ms": None,
            "latency_avg_ms": None,
            "latency_samples": 0,
        }

    attempted = len(rows)
    processed = len(successes)
    failed_count = len(failures)
    success_rate = (processed / attempted) if attempted else 0.0
    elapsed_seconds = float(summary.get("elapsed_seconds", 0.0))
    throughput = (processed / elapsed_seconds) if elapsed_seconds > 0 else 0.0

    failure_stages = sorted({row.get("failure_stage", "") for row in failures if row.get("failure_stage", "")})
    hash_values = [row.get("hash_match", "") for row in rows if row.get("hash_match", "")]
    if hash_values:
        all_match = all(value == "true" for value in hash_values)
        hash_match = "true" if all_match else "false"
    else:
        hash_match = ""

    metrics = {
        "run_id": args.run_id,
        "record_type": args.record_type,
        "target_payload_bytes": args.target_bytes,
        "operation": args.operation,
        "attempted_transactions": attempted,
        "processed_transactions": processed,
        "failed_transactions": failed_count,
        "success_rate": success_rate,
        "throughput_ops_per_sec": throughput,
        "throughput_ops_per_sec_harness_raw": float(summary.get("throughput_ops_per_sec", 0.0)),
        **latency_metrics,
        "elapsed_seconds": elapsed_seconds,
        "overshoot_skip_rows": len(overshoot),
        "hash_match": hash_match,
        "failure_stage": "none" if not failure_stages else ";".join(failure_stages),
    }

    Path(args.output_json).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output_json).write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    write_csv(Path(args.output_csv), metrics)
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
