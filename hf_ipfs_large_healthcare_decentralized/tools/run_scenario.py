#!/usr/bin/env python3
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


def docker_exec(
    *args: str,
    capture: bool = False,
    user: str | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    command = ["docker", "compose", "exec", "-T"]
    if user:
        command.extend(["--user", user])
    command.extend(["caliper", *args])
    return run(command, capture=capture, check=check)


def docker_exec_to_files(
    *args: str,
    stdout_path: Path,
    stderr_path: Path,
    user: str | None = None,
) -> subprocess.CompletedProcess[str]:
    command = ["docker", "compose", "exec", "-T"]
    if user:
        command.extend(["--user", user])
    command.extend(["caliper", *args])
    with stdout_path.open("w", encoding="utf-8") as stdout_handle:
        with stderr_path.open("w", encoding="utf-8") as stderr_handle:
            return subprocess.run(
                command,
                cwd=ROOT,
                check=False,
                text=True,
                stdout=stdout_handle,
                stderr=stderr_handle,
            )


def current_uid_gid() -> str | None:
    if hasattr(os, "getuid") and hasattr(os, "getgid"):
        return f"{os.getuid()}:{os.getgid()}"
    return None


def target_choices() -> list[int]:
    return [int(scenario["target_payload_bytes"]) for scenario in CONFIG["scenarios"]]


def find_scenario(target_bytes: int) -> dict[str, Any]:
    for scenario in CONFIG["scenarios"]:
        if int(scenario["target_payload_bytes"]) == target_bytes:
            return scenario
    raise KeyError(f"Unknown target payload size: {target_bytes}")


def ensure_assets(record_type: str, target_bytes: int, count: int) -> None:
    run(
        [
            sys.executable,
            "tools/generate_assets.py",
            "--record-type",
            record_type,
            "--target-bytes",
            str(target_bytes),
            "--count",
            str(count),
        ]
    )


def cleanup_assets(record_type: str, target_bytes: int, count: int) -> None:
    record_cfg = CONFIG["record_types"][record_type]
    fixture_dir = ROOT / "generated" / "fixtures" / record_type / str(target_bytes)
    file_ext = record_cfg["file_ext"]
    for index in range(1, count + 1):
        fixture_path = fixture_dir / f"{index:06d}.{file_ext}"
        fixture_path.unlink(missing_ok=True)


NODE_MODULES_MARKER = ".node_modules_installed"


def ensure_node_modules() -> None:
    """Install node_modules in a way that is resilient to interrupted installs.

    Checking for one specific package (the previous behaviour) treats a
    half-finished `npm ci` as "good enough" and produces confusing missing-
    module errors at run time. Instead we drop a marker file only after
    `npm ci` finishes and force a reinstall when the marker is missing or
    the package-lock has changed since the last successful install.
    """
    marker = ROOT / NODE_MODULES_MARKER
    lock = ROOT / "package-lock.json"
    package_json = ROOT / "package.json"
    if (
        (ROOT / "node_modules").exists()
        and marker.exists()
        and lock.exists()
        and marker.stat().st_mtime >= lock.stat().st_mtime
        and marker.stat().st_mtime >= package_json.stat().st_mtime
    ):
        return
    docker_exec("rm", "-rf", "node_modules", user="root")
    docker_exec("npm", "ci", user=current_uid_gid())
    marker.touch()


def reset_network() -> None:
    run(["bash", "scripts/reset_network.sh"])


def tail_text(path: Path, limit: int = 4000) -> str:
    if not path.exists():
        return ""
    text = path.read_text(encoding="utf-8", errors="replace")
    return text[-limit:]


def serialized_metadata_bytes(record_type: str, target_bytes: int) -> int:
    record = {
        "record_id": f"{record_type}:size-check:1",
        "type": record_type,
        "cid": "bafybeigdyrzt5sfp7udm7hu76mid7a4n6fh26yxhn6qxk5qzq2qll5w5oe",
        "sha256": "0" * 64,
        "size_bytes": target_bytes,
        "owner_msp": "Org1MSP",
        "timestamp": 1704067201,
    }
    return len(json.dumps(record, separators=(",", ":")).encode("utf-8"))


def run_specific_benchmark(operation: str, record_type: str, target_bytes: int, run_id: str, raw_dir: Path) -> Path:
    template = ROOT / "generated" / "caliper" / f"{operation}_{record_type}_{target_bytes}.yaml"
    text = template.read_text(encoding="utf-8")
    latency_path = str((Path("results") / "raw" / run_id / "operation_details.csv")).replace("\\", "/")
    text = text.replace(
        f"results/raw/runtime/{operation}_{record_type}_{target_bytes}_details.csv",
        latency_path,
    )
    out_path = raw_dir / "caliper_benchmark.yaml"
    out_path.write_text(text, encoding="utf-8")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--record-type", required=True, choices=list(CONFIG["record_types"].keys()))
    parser.add_argument("--target-bytes", required=True, type=int, choices=target_choices())
    parser.add_argument("--operation", required=True, choices=["upload", "read"])
    parser.add_argument("--repeat", type=int, default=1)
    args = parser.parse_args()

    scenario = find_scenario(args.target_bytes)
    base_count = int(scenario["upload_transactions"] if args.operation == "upload" else scenario["preload_rows"])

    # The fixtures.js operationIndex formula is
    #   workerIndex + (sequence-1) * totalWorkers + 1
    # so the highest index any worker ever requests is
    #   workers * max_sequence_per_worker.
    #
    # Under fixed-load, the manager's "stop submitting" signal is not atomic
    # with respect to per-worker submission. By the time Caliper realises
    # txNumber has been reached, each worker may have already grabbed one
    # more transaction off its queue, pushing its sequence count to
    #   ceil(txNumber / workers) + 1.
    # Empirically observed at txNumber=100, workers=10: workers reach
    # sequence 11 (max index 110) before the round terminates.
    #
    # Generate several extra sequence-worths of fixtures to absorb that
    # overshoot. Empirically the overshoot has been observed to be 1-2
    # sequences per worker; we use a margin of 5 to keep the run
    # comfortably above the boundary even if scheduling jitter pushes it
    # higher. The workload also skips gracefully on missing fixtures
    # (see caliper/workloads/upload.js -> overshoot_skip), so this margin
    # is belt-and-braces with that defence rather than the only safeguard.
    workers = int(CONFIG["fabric"]["caliper_workers"])
    fixture_count = workers * (math.ceil(base_count / workers) + 5)
    if fixture_count != base_count:
        print(
            f"[INFO] generating {fixture_count} fixtures (base count {base_count}, "
            f"workers={workers}) -- includes a per-worker overshoot margin to "
            f"absorb the fixed-load stop-signal race",
            file=sys.stderr,
        )

    record_cfg = CONFIG["record_types"][args.record_type]
    chaincode_function = record_cfg["create_function"] if args.operation == "upload" else record_cfg["read_function"]
    serialized_bytes = serialized_metadata_bytes(args.record_type, args.target_bytes)

    for repetition in range(1, args.repeat + 1):
        run_ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        run_id = f"{args.operation}_{args.record_type}_{args.target_bytes}b_r{repetition}_{run_ts}"
        raw_dir = RESULTS_RAW / run_id
        parsed_dir = RESULTS_PARSED / run_id
        raw_dir.mkdir(parents=True, exist_ok=True)
        parsed_dir.mkdir(parents=True, exist_ok=True)

        ensure_assets(args.record_type, args.target_bytes, fixture_count)
        reset_network()
        ensure_node_modules()
        bench_config = run_specific_benchmark(args.operation, args.record_type, args.target_bytes, run_id, raw_dir)
        summary_file = raw_dir / "caliper_stdout.txt"
        stderr_file = raw_dir / "caliper_stderr.txt"
        report_file = raw_dir / "caliper_report.html"
        detail_log = raw_dir / "operation_details.csv"

        proc = docker_exec_to_files(
            "npx",
            "caliper",
            "launch",
            "manager",
            "--caliper-workspace",
            "/workspace",
            "--caliper-benchconfig",
            f"/workspace/{bench_config.relative_to(ROOT).as_posix()}",
            "--caliper-networkconfig",
            "/workspace/caliper/network.yaml",
            "--caliper-flow-only-test",
            "--caliper-report-path",
            f"/workspace/{report_file.relative_to(ROOT).as_posix()}",
            stdout_path=summary_file,
            stderr_path=stderr_file,
        )
        if proc.returncode != 0:
            print(f"[ERROR] Caliper exited with status {proc.returncode}", file=sys.stderr)
            print(f"[ERROR] stdout: {summary_file}", file=sys.stderr)
            print(f"[ERROR] stderr: {stderr_file}", file=sys.stderr)
            stderr_tail = tail_text(stderr_file)
            stdout_tail = tail_text(summary_file)
            if stderr_tail:
                print("[ERROR] caliper_stderr.txt tail:", file=sys.stderr)
                print(stderr_tail, file=sys.stderr)
            if stdout_tail:
                print("[ERROR] caliper_stdout.txt tail:", file=sys.stderr)
                print(stdout_tail, file=sys.stderr)
            raise subprocess.CalledProcessError(proc.returncode, proc.args)

        run(
            [
                sys.executable,
                "tools/parse_caliper.py",
                "--summary-file",
                str(summary_file),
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
                "--serialized-record-bytes",
                str(serialized_bytes),
                "--chaincode-function",
                chaincode_function,
                "--detail-log",
                str(detail_log),
            ]
        )
        print(f"[OK] completed {run_id}")
        cleanup_assets(args.record_type, args.target_bytes, fixture_count)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        print(exc.stdout or "", file=sys.stdout)
        print(exc.stderr or "", file=sys.stderr)
        raise
