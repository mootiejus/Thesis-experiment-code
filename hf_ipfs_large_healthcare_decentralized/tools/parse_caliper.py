#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path
from statistics import mean, median

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
COMPONENT_FIELDS = [
    "metadata_tx_ms",
    "object_io_ms",
    "hash_ms",
    "hash_verify_ms",
    "first_byte_ms",
    "end_to_end_ms",
    "upload_total_ms",
    "upload_commit_ms",
]


def clean_cell(value: str) -> str:
    return ANSI_RE.sub("", value).strip()


def parse_number(value: str) -> float | None:
    cleaned = clean_cell(value).replace(",", "")
    if cleaned in {"", "-", "NaN", "nan", "Infinity", "-Infinity"}:
        return None
    token = cleaned.split()[0]
    return float(token)


def split_table_line(line: str) -> list[str]:
    if "|" not in line:
        return []
    return [clean_cell(part) for part in line.split("|")]


def header_index(parts: list[str]) -> int | None:
    for index, value in enumerate(parts):
        if value == "Name":
            return index
    return None


def find_value(row: dict[str, str], name: str) -> str:
    for key, value in row.items():
        if key.lower() == name.lower():
            return value
    raise KeyError(name)


def find_column_containing(row: dict[str, str], needle: str) -> str:
    needle_lower = needle.lower()
    for key, value in row.items():
        if needle_lower in key.lower():
            return value
    raise KeyError(needle)


def parse_summary(text: str, expected_label: str) -> dict:
    header: list[str] | None = None
    rows: list[dict[str, str]] = []
    for line in text.splitlines():
        parts = split_table_line(line)
        if not parts:
            continue
        index = header_index(parts)
        if index is not None:
            header = [part for part in parts[index:] if part]
            continue
        if header is None:
            continue
        for start, value in enumerate(parts):
            if value == expected_label:
                values = [part for part in parts[start : start + len(header)]]
                if len(values) == len(header):
                    rows.append(dict(zip(header, values)))

    if not rows:
        excerpt = "\n".join(line for line in text.splitlines() if "|" in line)[-2000:]
        raise ValueError(f"Could not parse Caliper summary table for {expected_label}. Table excerpt:\n{excerpt}")

    selected = rows[-1]
    successful = int(find_value(selected, "Succ"))
    failed = int(find_value(selected, "Fail"))
    attempted = successful + failed
    throughput = parse_number(find_column_containing(selected, "Throughput"))
    avg_latency_seconds = parse_number(find_column_containing(selected, "Avg Latency"))
    success_rate = successful / attempted if attempted else 0.0
    raw_throughput = throughput if throughput is not None else 0.0
    return {
        "attempted_transactions": attempted,
        "processed_transactions": successful,
        "failed_transactions": failed,
        "success_rate": success_rate,
        "throughput_ops_per_sec": raw_throughput * success_rate,
        "throughput_ops_per_sec_caliper_raw": raw_throughput,
        "latency_avg_ms_caliper": avg_latency_seconds * 1000 if avg_latency_seconds is not None else None,
    }


def read_detail_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"Missing workload detail log: {path}")
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def numeric_values(rows: list[dict[str, str]], field: str, successful_only: bool = True) -> list[float]:
    values = []
    for row in rows:
        if successful_only and row.get("success") != "1":
            continue
        raw = row.get(field, "")
        if raw == "":
            continue
        values.append(float(raw))
    return values


def distinct_value(rows: list[dict[str, str]], field: str) -> str:
    values = sorted({row.get(field, "") for row in rows if row.get(field, "")})
    if not values:
        return ""
    if len(values) == 1:
        return values[0]
    return "multiple"


def latency_metrics(rows: list[dict[str, str]], expected_successful: int) -> dict:
    latencies = numeric_values(rows, "end_to_end_ms", successful_only=True)
    total_samples = len(rows)
    if expected_successful == 0 or not latencies:
        return {
            "latency_min_ms": None,
            "latency_max_ms": None,
            "latency_median_ms": None,
            "latency_avg_ms": None,
            "latency_samples": 0,
            "latency_total_samples": total_samples,
            "latency_sample_mismatch": bool(latencies) or expected_successful != 0,
        }
    return {
        "latency_min_ms": min(latencies),
        "latency_max_ms": max(latencies),
        "latency_median_ms": median(latencies),
        "latency_avg_ms": mean(latencies),
        "latency_samples": len(latencies),
        "latency_total_samples": total_samples,
        "latency_sample_mismatch": len(latencies) != expected_successful,
    }


def detail_metrics(rows: list[dict[str, str]], operation: str) -> dict:
    metrics: dict[str, object] = {}
    for field in COMPONENT_FIELDS:
        values = numeric_values(rows, field, successful_only=True)
        metrics[field] = mean(values) if values else None

    success_rows = [row for row in rows if row.get("success") == "1"]
    source_rows = success_rows or rows
    failures = sorted({row.get("failure_stage", "") for row in rows if row.get("success") != "1" and row.get("failure_stage", "")})
    hash_values = [row.get("hash_match") for row in rows if row.get("hash_match")]
    cat_values = numeric_values(source_rows, "ipfs_cat_bytes", successful_only=False)
    actual_values = numeric_values(source_rows, "actual_fixture_bytes", successful_only=False)

    metrics.update(
        {
            "fixture_path": distinct_value(source_rows, "fixture_path"),
            "fixture_profile": distinct_value(source_rows, "fixture_profile"),
            "file_ext": distinct_value(source_rows, "file_ext"),
            "actual_fixture_bytes": int(actual_values[0]) if actual_values else None,
            "ipfs_add_cid": distinct_value(source_rows, "ipfs_add_cid"),
            "ipfs_cat_bytes": int(cat_values[0]) if cat_values else None,
            "hash_match": "true" if hash_values and all(value == "true" for value in hash_values) else ("false" if hash_values else ""),
            "failure_stage": "none" if not failures else ";".join(failures),
            "ipfs_node": distinct_value(source_rows, "ipfs_node"),
            "sha256": distinct_value(source_rows, "sha256"),
            "detail_rows": len(rows),
            "detail_success_rows": len(success_rows),
        }
    )
    if operation == "read":
        metrics["hash_ms"] = None
        metrics["upload_total_ms"] = None
        metrics["upload_commit_ms"] = None
    return metrics


def write_csv(csv_path: Path, metrics: dict) -> None:
    write_header = not csv_path.exists()
    with csv_path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(metrics.keys()))
        if write_header:
            writer.writeheader()
        writer.writerow(metrics)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--summary-file", required=True)
    parser.add_argument("--record-type", required=True)
    parser.add_argument("--target-bytes", required=True, type=int)
    parser.add_argument("--operation", required=True, choices=["upload", "read"])
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--output-json", required=True)
    parser.add_argument("--output-csv", required=True)
    parser.add_argument("--serialized-record-bytes", required=True, type=int)
    parser.add_argument("--chaincode-function", required=True)
    parser.add_argument("--detail-log", required=True)
    args = parser.parse_args()

    label = f"{args.operation}_{args.record_type}_{args.target_bytes}"
    summary_metrics = parse_summary(Path(args.summary_file).read_text(encoding="utf-8"), label)
    all_rows = read_detail_rows(Path(args.detail_log))
    # Drop overshoot_skip rows: these are the per-worker overshoots inherent
    # to fixed-load scheduling that the workload now records and skips
    # cleanly, rather than throwing and aborting the round. They are not
    # real measurements and should not be folded into latency or
    # success/failure aggregates.
    overshoot_rows = [row for row in all_rows if row.get("failure_stage") == "overshoot_skip"]
    rows = [row for row in all_rows if row.get("failure_stage") != "overshoot_skip"]
    latency = latency_metrics(rows, int(summary_metrics["processed_transactions"]))
    details = detail_metrics(rows, args.operation)
    details["overshoot_skip_rows"] = len(overshoot_rows)
    metrics = {
        "run_id": args.run_id,
        "record_type": args.record_type,
        "target_payload_bytes": args.target_bytes,
        "operation": args.operation,
        "fabric_tx_type": "submit" if args.operation == "upload" else "evaluate",
        "chaincode_function": args.chaincode_function,
        "channel": "healthcarefileschannel",
        "organization": "Org1MSP" if args.operation == "upload" else "Org2MSP",
        "world_state_db": "LevelDB",
        "serialized_record_bytes": args.serialized_record_bytes,
        **summary_metrics,
        **latency,
        **details,
    }
    output_json = Path(args.output_json)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    write_csv(Path(args.output_csv), metrics)
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
