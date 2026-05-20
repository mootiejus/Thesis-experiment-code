#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path
from statistics import mean, median

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def clean_cell(value: str) -> str:
    return ANSI_RE.sub("", value).strip()


def parse_number(value: str) -> float | None:
    cleaned = clean_cell(value).replace(",", "")
    if cleaned in {"", "-", "NaN", "nan", "Infinity", "-Infinity"}:
        return None
    # Caliper reports current versions as plain numbers in seconds/TPS, while
    # older examples may include units such as "39.7 tps" or "0.15 s".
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


def empty_latency_metrics(total_samples: int, mismatch: bool = False) -> dict:
    return {
        "latency_min_ms": None,
        "latency_max_ms": None,
        "latency_median_ms": None,
        "latency_avg_ms": None,
        "latency_samples": 0,
        "latency_total_samples": total_samples,
        "latency_sample_mismatch": mismatch,
    }


def parse_latency_log(path: Path, expected_successful: int) -> dict:
    latencies = []
    total_samples = 0
    if not path.exists():
        raise FileNotFoundError(f"Missing workload latency log: {path}")
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        total_samples += 1
        success, latency_ms = line.split(",", 1)
        if success == "1":
            latencies.append(float(latency_ms))
    if expected_successful == 0:
        return empty_latency_metrics(total_samples, bool(latencies))
    if not latencies:
        return empty_latency_metrics(total_samples, expected_successful != 0)
    return {
        "latency_min_ms": min(latencies),
        "latency_max_ms": max(latencies),
        "latency_median_ms": median(latencies),
        "latency_avg_ms": mean(latencies),
        "latency_samples": len(latencies),
        "latency_total_samples": total_samples,
        "latency_sample_mismatch": len(latencies) != expected_successful,
    }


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
    parser.add_argument("--latency-log", required=True)
    args = parser.parse_args()

    label = f"{args.operation}_{args.record_type}_{args.target_bytes}"
    summary_metrics = parse_summary(Path(args.summary_file).read_text(encoding="utf-8"), label)
    latency_metrics = parse_latency_log(Path(args.latency_log), int(summary_metrics["processed_transactions"]))
    metrics = {
        "run_id": args.run_id,
        "record_type": args.record_type,
        "target_payload_bytes": args.target_bytes,
        "operation": args.operation,
        "fabric_tx_type": "submit" if args.operation == "upload" else "evaluate",
        "chaincode_function": args.chaincode_function,
        "channel": "healthcarechannel",
        "organization": "Org1MSP",
        "world_state_db": "LevelDB",
        "serialized_record_bytes": args.serialized_record_bytes,
        **summary_metrics,
        **latency_metrics,
    }
    output_json = Path(args.output_json)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    write_csv(Path(args.output_csv), metrics)
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
