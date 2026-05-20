#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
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


def run(cmd: list[str], *, capture: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=ROOT,
        check=True,
        text=True,
        capture_output=capture,
    )


def docker_exec(*args: str, capture: bool = False) -> subprocess.CompletedProcess[str]:
    cmd = ["docker", "compose", "exec", "-T", "bench", *args]
    return run(cmd, capture=capture)


def find_scenario(target_bytes: int) -> dict[str, Any]:
    for scenario in CONFIG["scenarios"]:
        if int(scenario["target_payload_bytes"]) == target_bytes:
            return scenario
    raise KeyError(f"Unknown target payload size: {target_bytes}")


def target_choices() -> list[int]:
    return [int(scenario["target_payload_bytes"]) for scenario in CONFIG["scenarios"]]


def ensure_assets() -> None:
    run([sys.executable, "tools/generate_assets.py"])


def ensure_stack() -> None:
    run(["docker", "compose", "up", "-d", "postgres", "bench"])
    for _ in range(60):
        proc = subprocess.run(
            [
                "docker",
                "compose",
                "exec",
                "-T",
                "bench",
                "pg_isready",
                "-h",
                "postgres",
                "-p",
                "5432",
                "-U",
                os.getenv("POSTGRES_USER", "bench"),
                "-d",
                os.getenv("POSTGRES_DB", "healthbench"),
            ],
            cwd=ROOT,
            text=True,
            capture_output=True,
        )
        if proc.returncode == 0:
            return
    raise RuntimeError("PostgreSQL did not become ready in time")


def reset_db() -> None:
    docker_exec(
        "psql",
        "-v",
        "ON_ERROR_STOP=1",
        "-c",
        "TRUNCATE TABLE hc_bench.encounter_metadata RESTART IDENTITY;",
        "-c",
        "TRUNCATE TABLE hc_bench.lab_result_metadata RESTART IDENTITY;",
        "-c",
        "TRUNCATE TABLE hc_bench.imaging_study_header RESTART IDENTITY;",
    )


def load_fixture(record_type: str, target_bytes: int) -> None:
    fixture = f"/workspace/generated/fixtures/{record_type}_{target_bytes}.sql"
    docker_exec("psql", "-v", "ON_ERROR_STOP=1", "-f", fixture)


def build_pgbench_command(
    record_type: str,
    target_bytes: int,
    operation: str,
    repetition: int,
    log_prefix: Path,
) -> list[str]:
    scenario = find_scenario(target_bytes)
    bench_cfg = CONFIG["pgbench"]
    tx_count_key = "upload_transactions" if operation == "upload" else "read_transactions"
    tx_count = str(int(scenario[tx_count_key]))
    protocol = os.getenv("PGBENCH_PROTOCOL", bench_cfg["protocol"])
    base_seed = int(os.getenv("BASE_RANDOM_SEED", str(CONFIG["base_random_seed"])))
    seed = str(base_seed + repetition)
    script_path = f"/workspace/generated/pgbench/{operation}_{record_type}_{target_bytes}.sql"
    return [
        "pgbench",
        "--random-seed=" + seed,
        "-h",
        "postgres",
        "-p",
        "5432",
        "-U",
        os.getenv("POSTGRES_USER", "bench"),
        "-d",
        os.getenv("POSTGRES_DB", "healthbench"),
        "-n",
        "-c",
        str(bench_cfg["clients"]),
        "-j",
        str(bench_cfg["jobs"]),
        "-M",
        protocol,
        "-f",
        script_path,
        "-t",
        tx_count,
        "-l",
        "--log-prefix=" + str(Path("/workspace") / log_prefix.relative_to(ROOT)),
    ]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--record-type", required=True, choices=list(CONFIG["record_types"].keys()))
    parser.add_argument("--target-bytes", required=True, type=int, choices=target_choices())
    parser.add_argument("--operation", required=True, choices=["upload", "read"])
    parser.add_argument("--repeat", type=int, default=1)
    args = parser.parse_args()

    ensure_assets()
    ensure_stack()

    for repetition in range(1, args.repeat + 1):
        run_ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        run_id = f"{args.operation}_{args.record_type}_{args.target_bytes}b_r{repetition}_{run_ts}"
        raw_dir = RESULTS_RAW / run_id
        parsed_dir = RESULTS_PARSED / run_id
        raw_dir.mkdir(parents=True, exist_ok=True)
        parsed_dir.mkdir(parents=True, exist_ok=True)
        summary_file = raw_dir / "pgbench_summary.txt"
        log_prefix = raw_dir / "pgbench_log"

        reset_db()
        if args.operation == "read":
            load_fixture(args.record_type, args.target_bytes)

        cmd = build_pgbench_command(args.record_type, args.target_bytes, args.operation, repetition, log_prefix)
        proc = docker_exec(*cmd, capture=True)
        summary_file.write_text(proc.stdout, encoding="utf-8")
        if proc.stderr:
            (raw_dir / "pgbench_stderr.txt").write_text(proc.stderr, encoding="utf-8")

        parse_cmd = [
            sys.executable,
            "tools/parse_pgbench.py",
            "--summary-file",
            str(summary_file),
            "--log-prefix",
            str(log_prefix),
            "--record-type",
            args.record_type,
            "--target-bytes",
            str(args.target_bytes),
            "--operation",
            args.operation,
            "--run-id",
            run_id,
            "--output-json",
            str(parsed_dir / "metrics.json"),
            "--output-csv",
            str(ROOT / "results" / "results.csv"),
        ]
        run(parse_cmd)
        print(f"[OK] completed {run_id}")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        print(exc.stdout or "", file=sys.stdout)
        print(exc.stderr or "", file=sys.stderr)
        raise
