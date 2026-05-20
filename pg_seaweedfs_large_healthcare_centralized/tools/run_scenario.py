#!/usr/bin/env python3
"""Run one (record_type, target_bytes, operation) scenario end-to-end.

Generates fixtures on the host (host needs ffmpeg for encounter MP4s), then
drives the harness inside the bench container so the in-network endpoints
(postgres, seaweed-s3) resolve.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "config" / "scenarios.json").read_text(encoding="utf-8"))
RESULTS_RAW = ROOT / "results" / "raw"
RESULTS_PARSED = ROOT / "results" / "parsed"


def run(cmd: list[str], *, capture: bool = False, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=ROOT, check=check, text=True, capture_output=capture)


def docker_exec(*args: str, capture: bool = False, check: bool = True) -> subprocess.CompletedProcess[str]:
    cmd = ["docker", "compose", "exec", "-T", "bench", *args]
    return run(cmd, capture=capture, check=check)


def find_scenario(target_bytes: int) -> dict[str, Any]:
    for scenario in CONFIG["scenarios"]:
        if int(scenario["target_payload_bytes"]) == target_bytes:
            return scenario
    raise KeyError(f"Unknown target payload size: {target_bytes}")


def target_choices() -> list[int]:
    return [int(scenario["target_payload_bytes"]) for scenario in CONFIG["scenarios"]]


def fixture_count_for(scenario: dict[str, Any], operation: str) -> int:
    workers = int(CONFIG["harness"]["workers"])
    base = int(scenario["upload_transactions"] if operation == "upload" else scenario["preload_rows"])
    # Match the IPFS experiment's overshoot margin: ceil(base/workers) + 5
    return workers * (math.ceil(base / workers) + 5)


def ensure_fixtures(record_type: str, target_bytes: int, count: int) -> None:
    run([
        sys.executable,
        "tools/generate_assets.py",
        "--record-type", record_type,
        "--target-bytes", str(target_bytes),
        "--count", str(count),
    ])


def ensure_stack() -> None:
    run(["docker", "compose", "up", "-d", "postgres", "seaweed-master", "seaweed-volume", "seaweed-filer", "seaweed-s3", "bench"])


def reset_state(target: str = "all") -> None:
    docker_exec("python3", "tools/reset_state.py", target)


def preload_for_read(record_type: str, target_bytes: int, scenario: dict[str, Any], run_id: str, raw_dir: Path) -> None:
    """Populate S3 + DB so the read harness has rows to fetch."""
    preload_count = int(scenario["preload_rows"])
    detail = (Path("results") / "raw" / run_id / "preload_details.csv").as_posix()
    summary = (Path("results") / "raw" / run_id / "preload_summary.json").as_posix()
    docker_exec(
        "python3", "tools/workload/harness.py",
        "--operation", "upload",
        "--mode", "preload",
        "--record-type", record_type,
        "--target-bytes", str(target_bytes),
        "--tx-count", str(preload_count),
        "--run-id", f"{run_id}-preload",
        "--detail-csv", detail,
        "--summary-json", summary,
    )


def measure(operation: str, record_type: str, target_bytes: int, scenario: dict[str, Any], run_id: str, raw_dir: Path) -> None:
    tx_count = int(scenario["upload_transactions"] if operation == "upload" else scenario["read_transactions"])
    detail = (Path("results") / "raw" / run_id / "operation_details.csv").as_posix()
    summary = (Path("results") / "raw" / run_id / "harness_summary.json").as_posix()
    docker_exec(
        "python3", "tools/workload/harness.py",
        "--operation", operation,
        "--mode", "measure",
        "--record-type", record_type,
        "--target-bytes", str(target_bytes),
        "--tx-count", str(tx_count),
        "--run-id", run_id,
        "--detail-csv", detail,
        "--summary-json", summary,
    )


def parse(operation: str, record_type: str, target_bytes: int, run_id: str, raw_dir: Path, parsed_dir: Path) -> None:
    detail = raw_dir / "operation_details.csv"
    summary = raw_dir / "harness_summary.json"
    metrics_json = parsed_dir / "metrics.json"
    results_csv = ROOT / "results" / "results.csv"
    run([
        sys.executable, "tools/parse_results.py",
        "--detail-csv", str(detail),
        "--summary-json", str(summary),
        "--record-type", record_type,
        "--target-bytes", str(target_bytes),
        "--operation", operation,
        "--run-id", run_id,
        "--output-json", str(metrics_json),
        "--output-csv", str(results_csv),
    ])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--record-type", required=True, choices=list(CONFIG["record_types"].keys()))
    parser.add_argument("--target-bytes", required=True, type=int, choices=target_choices())
    parser.add_argument("--operation", required=True, choices=["upload", "read"])
    parser.add_argument("--repeat", type=int, default=1)
    args = parser.parse_args()

    scenario = find_scenario(args.target_bytes)

    # Generate enough fixtures for whichever phase needs the most
    fixture_count = max(
        fixture_count_for(scenario, "upload"),
        fixture_count_for(scenario, "read"),
    )
    ensure_fixtures(args.record_type, args.target_bytes, fixture_count)
    ensure_stack()

    for repetition in range(1, args.repeat + 1):
        run_ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        run_id = f"{args.operation}_{args.record_type}_{args.target_bytes}b_r{repetition}_{run_ts}"
        raw_dir = RESULTS_RAW / run_id
        parsed_dir = RESULTS_PARSED / run_id
        raw_dir.mkdir(parents=True, exist_ok=True)
        parsed_dir.mkdir(parents=True, exist_ok=True)

        # Always start from a clean state
        reset_state("all")

        if args.operation == "read":
            preload_for_read(args.record_type, args.target_bytes, scenario, run_id, raw_dir)

        measure(args.operation, args.record_type, args.target_bytes, scenario, run_id, raw_dir)
        parse(args.operation, args.record_type, args.target_bytes, run_id, raw_dir, parsed_dir)
        print(f"[OK] completed {run_id}")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        print(exc.stdout or "", file=sys.stdout)
        print(exc.stderr or "", file=sys.stderr)
        sys.exit(exc.returncode or 1)
