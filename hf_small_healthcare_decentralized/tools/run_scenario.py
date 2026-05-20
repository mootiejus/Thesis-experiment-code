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
ASCII = "ascii"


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
    return [int(scenario["target_payload_bytes"]) for scenario in CONFIG["scenarios"] if int(scenario["target_payload_bytes"]) <= 1048576]


def find_scenario(target_bytes: int) -> dict[str, Any]:
    for scenario in CONFIG["scenarios"]:
        if int(scenario["target_payload_bytes"]) == target_bytes:
            return scenario
    raise KeyError(f"Unknown target payload size: {target_bytes}")


def ensure_assets() -> None:
    run([sys.executable, "tools/generate_assets.py"])


def ensure_node_modules() -> None:
    gateway_binding = ROOT / "node_modules" / "@hyperledger" / "fabric-gateway"
    if not (ROOT / "node_modules").exists() or not gateway_binding.exists():
        docker_exec("rm", "-rf", "node_modules", user="root")
        docker_exec("npm", "ci", user=current_uid_gid())


def reset_fabric_network() -> None:
    run(["bash", "scripts/reset_network.sh"])


def tail_text(path: Path, limit: int = 4000) -> str:
    if not path.exists():
        return ""
    text = path.read_text(encoding="utf-8", errors="replace")
    return text[-limit:]


def make_filler(prefix: str, length: int) -> str:
    if length <= 0:
        return ""
    chunk = prefix.upper() + "|"
    out: list[str] = []
    total = 0
    index = 0
    while total < length:
        piece = f"{chunk}{index:08d}|"
        out.append(piece)
        total += len(piece.encode(ASCII))
        index += 1
    return "".join(out).encode(ASCII)[:length].decode(ASCII)


def distribute(total: int, weights: list[int]) -> list[int]:
    safe_total = max(0, total)
    weight_sum = sum(weights)
    values = [safe_total * weight // weight_sum for weight in weights]
    remainder = safe_total - sum(values)
    index = 0
    while remainder > 0:
        values[index % len(values)] += 1
        remainder -= 1
        index += 1
    return values


def text_bytes(values: list[str]) -> int:
    return sum(len(value.encode(ASCII)) for value in values)


def build_record(record_type: str, target_bytes: int, row_index: int, key_prefix: str) -> dict[str, Any]:
    record_id = f"{record_type}:{key_prefix}:{row_index}"
    if record_type == "encounter":
        fixed = {
            "encounter_type": "E",
            "department_code": "D",
            "status": "C",
            "diagnosis_code": "I10",
        }
        triage_len, care_len, discharge_len, primary_len, secondary_len = distribute(
            target_bytes - text_bytes(list(fixed.values())),
            [15, 12, 10, 55, 8],
        )
        return {
            "record_id": record_id,
            "patient_id": 1000000 + row_index,
            "provider_id": (row_index % 50) + 1,
            **fixed,
            "admission_time": f"2026-01-01T00:00:{row_index % 60:02d}Z",
            "discharge_time": f"2026-01-01T00:05:{row_index % 60:02d}Z",
            "triage_note": make_filler(f"ECT{row_index}", triage_len),
            "care_plan_note": make_filler(f"ECC{row_index}", care_len),
            "discharge_note": make_filler(f"ECD{row_index}", discharge_len),
            "notes_primary": make_filler(f"ECP{row_index}", primary_len),
            "notes_secondary": make_filler(f"ECS{row_index}", secondary_len),
        }
    if record_type == "lab":
        fixed = {
            "test_code": "T1",
            "sample_type": "B",
            "unit": "U",
            "reference_range": "R",
            "abnormal_flag": "N",
        }
        lengths = distribute(target_bytes - text_bytes(list(fixed.values())), [1, 1, 1, 1, 1, 1, 1, 1])
        return {
            "record_id": record_id,
            "patient_id": 2000000 + row_index,
            "provider_id": (row_index % 50) + 1,
            **fixed,
            "collected_at": f"2026-01-01T01:00:{row_index % 60:02d}Z",
            "reported_at": f"2026-01-01T01:05:{row_index % 60:02d}Z",
            "result_value": round((row_index % 200) / 3.0 + 20.0, 2),
            "specimen_note": make_filler(f"LSP{row_index}", lengths[0]),
            "clinical_note": make_filler(f"LCL{row_index}", lengths[1]),
            "interpretation_note": make_filler(f"LIN{row_index}", lengths[2]),
            "quality_note": make_filler(f"LQU{row_index}", lengths[3]),
            "reference_note": make_filler(f"LRE{row_index}", lengths[4]),
            "followup_note": make_filler(f"LFO{row_index}", lengths[5]),
            "comments_a": make_filler(f"LCA{row_index}", lengths[6]),
            "comments_b": make_filler(f"LCB{row_index}", lengths[7]),
        }
    fixed = {
        "study_uid": f"1.2.3.{(row_index % 10) + 1}",
        "modality": "M",
        "body_part": "H",
        "accession_number": f"A{row_index % 10}",
        "institution_name": "H1",
        "storage_reference": f"S{row_index % 10}",
        "integrity_hash": f"{row_index:08x}{row_index:08x}",
    }
    description_len, metadata_len = distribute(target_bytes - text_bytes(list(fixed.values())), [12, 88])
    return {
        "record_id": record_id,
        "patient_id": 3000000 + row_index,
        "provider_id": (row_index % 50) + 1,
        **fixed,
        "study_date": f"2026-01-01T02:00:{row_index % 60:02d}Z",
        "series_count": 12,
        "instance_count": 480,
        "description_short": make_filler(f"IMD{row_index}", description_len),
        "extended_metadata_large": make_filler(f"IMM{row_index}", metadata_len),
    }


def serialized_record_bytes(record_type: str, target_bytes: int) -> int:
    record = build_record(record_type, target_bytes, 1, "size-check")
    # Match JSON.stringify's compact separators closely enough for serialized-size metadata.
    return len(json.dumps(record, separators=(",", ":")).encode("utf-8"))


def run_specific_benchmark(operation: str, record_type: str, target_bytes: int, run_id: str, raw_dir: Path) -> Path:
    template = ROOT / "generated" / "caliper" / f"{operation}_{record_type}_{target_bytes}.yaml"
    text = template.read_text(encoding="utf-8")
    latency_path = str((Path("results") / "raw" / run_id / "latencies.csv")).replace("\\", "/")
    text = text.replace(
        f"results/raw/runtime/{operation}_{record_type}_{target_bytes}_latencies.csv",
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

    ensure_assets()

    record_cfg = CONFIG["record_types"][args.record_type]
    chaincode_function = record_cfg["create_function"] if args.operation == "upload" else record_cfg["read_function"]
    serialized_bytes = serialized_record_bytes(args.record_type, args.target_bytes)

    for repetition in range(1, args.repeat + 1):
        run_ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        run_id = f"{args.operation}_{args.record_type}_{args.target_bytes}b_r{repetition}_{run_ts}"
        raw_dir = RESULTS_RAW / run_id
        parsed_dir = RESULTS_PARSED / run_id
        raw_dir.mkdir(parents=True, exist_ok=True)
        parsed_dir.mkdir(parents=True, exist_ok=True)

        reset_fabric_network()
        ensure_node_modules()
        bench_config = run_specific_benchmark(args.operation, args.record_type, args.target_bytes, run_id, raw_dir)
        summary_file = raw_dir / "caliper_stdout.txt"
        stderr_file = raw_dir / "caliper_stderr.txt"
        report_file = raw_dir / "caliper_report.html"
        latency_log = raw_dir / "latencies.csv"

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
                "--latency-log",
                str(latency_log),
            ]
        )
        print(f"[OK] completed {run_id}")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        print(exc.stdout or "", file=sys.stdout)
        print(exc.stderr or "", file=sys.stderr)
        raise
