"""10-worker asyncio harness for the centralized large-file experiment.

Mirrors Caliper's fixed-load shape (workers x transactionLoad). Each of the
N workers keeps one operation in flight at all times; the next op starts the
moment the previous one finishes. Total ops are bounded by `--tx-count`.

Op-index assignment matches Caliper's `operationIndex` formula
`worker_index + (sequence - 1) * total_workers + 1` and is deterministic:
each worker is pre-allocated `ceil(tx_count / workers)` sequences and stops
when its computed op_index would exceed `tx_count`. This guarantees the
op_indexes 1..tx_count are claimed exactly once, with no race-induced gaps in
the preload set and no overshoot beyond tx_count. The `overshoot_skip` row
remains as a safety check for missing upload fixtures, but with the
deterministic schedule it should not fire under normal operation.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import math
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import asyncpg
import boto3
from botocore.client import Config as BotoConfig

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from workload.read_op import read_op  # noqa: E402
from workload.upload_op import upload_op  # noqa: E402

CONFIG = json.loads((ROOT / "config" / "scenarios.json").read_text(encoding="utf-8"))

DETAIL_FIELDS = [
    "success",
    "record_id",
    "operation_index",
    "metadata_tx_ms",
    "object_io_ms",
    "hash_ms",
    "hash_verify_ms",
    "first_byte_ms",
    "end_to_end_ms",
    "upload_total_ms",
    "fixture_path",
    "fixture_profile",
    "file_ext",
    "actual_fixture_bytes",
    "s3_bucket",
    "s3_key",
    "s3_object_bytes",
    "hash_match",
    "failure_stage",
    "sha256",
    "error_message",
]


def make_record_id(operation: str, record_type: str, target_bytes: int, op_index: int) -> str:
    return f"{operation}-{record_type}-{target_bytes}-{op_index:08d}"


def make_s3_key(record_type: str, target_bytes: int, op_index: int, file_ext: str) -> str:
    return f"{record_type}/{target_bytes}/{op_index:08d}.{file_ext}"


def fixture_path_for(record_type: str, target_bytes: int, op_index: int, file_ext: str) -> Path:
    return ROOT / "generated" / "fixtures" / record_type / str(target_bytes) / f"{op_index:06d}.{file_ext}"


def make_s3_client(endpoint: str, access_key: str, secret_key: str, region: str):
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name=region,
        config=BotoConfig(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            retries={"max_attempts": 1, "mode": "standard"},
            connect_timeout=30,
            read_timeout=900,
        ),
    )


def ensure_bucket(s3_client, bucket: str) -> None:
    try:
        s3_client.head_bucket(Bucket=bucket)
    except Exception:
        s3_client.create_bucket(Bucket=bucket)


async def run_workers(
    *,
    operation: str,
    record_type: str,
    target_bytes: int,
    file_ext: str,
    fixture_profile: str,
    bucket: str,
    owner_msp: str,
    pool: asyncpg.Pool,
    s3_client,
    workers: int,
    tx_count: int,
    record_id_prefix: str,
    detail_writer: "csv.DictWriter[str]",
    detail_handle,
    detail_lock: asyncio.Lock,
) -> dict[str, Any]:
    """Spawn `workers` coroutines and return aggregate stats."""

    successes = 0
    failures = 0
    overshoot_skips = 0
    started_at = time.perf_counter()

    # Pre-allocate ops per worker, matching Caliper's deterministic distribution.
    # Worker w runs sequences 1..ops_per_worker and computes op_index =
    # w + (sequence - 1) * workers + 1, breaking when op_index > tx_count.
    # This guarantees op_indexes 1..tx_count are each claimed exactly once with
    # no race-induced gaps or overshoot. The earlier global-counter design left
    # workers free to claim more than their share, which produced both gaps in
    # 1..tx_count (records never preloaded) and overshoots > tx_count (records
    # outside the preload range), both surfacing as db_select_missing on reads.
    ops_per_worker = math.ceil(tx_count / workers)

    async def emit_row(row: dict[str, Any]) -> None:
        async with detail_lock:
            detail_writer.writerow({field: row.get(field, "") for field in DETAIL_FIELDS})
            detail_handle.flush()

    async def worker_loop(worker_index: int) -> None:
        nonlocal successes, failures, overshoot_skips
        for sequence in range(1, ops_per_worker + 1):
            op_index = worker_index + (sequence - 1) * workers + 1
            if op_index > tx_count:
                return
            record_id = (
                f"{record_id_prefix}-{op_index:08d}"
                if operation == "upload"
                else make_record_id("upload", record_type, target_bytes, op_index)
            )
            fixture_path = fixture_path_for(record_type, target_bytes, op_index, file_ext)
            s3_key = make_s3_key(record_type, target_bytes, op_index, file_ext)

            if operation in ("upload", "preload"):
                if not fixture_path.exists():
                    overshoot_skips += 1
                    await emit_row({
                        "success": 0,
                        "record_id": record_id,
                        "operation_index": op_index,
                        "fixture_path": str(fixture_path),
                        "fixture_profile": fixture_profile,
                        "file_ext": file_ext,
                        "failure_stage": "overshoot_skip",
                    })
                    continue
                row = await upload_op(
                    pool=pool,
                    s3_client=s3_client,
                    bucket=bucket,
                    owner_msp=owner_msp,
                    record_id=record_id,
                    record_type=record_type,
                    fixture_path=fixture_path,
                    s3_key=s3_key,
                )
            else:
                row = await read_op(
                    pool=pool,
                    s3_client=s3_client,
                    record_id=record_id,
                )

            row["operation_index"] = op_index
            row["fixture_profile"] = fixture_profile
            row["file_ext"] = file_ext
            if row.get("success") == 1:
                successes += 1
            else:
                failures += 1
            await emit_row(row)

    await asyncio.gather(*(worker_loop(i) for i in range(workers)))

    elapsed = time.perf_counter() - started_at
    return {
        "attempted_transactions": successes + failures + overshoot_skips,
        "processed_transactions": successes,
        "failed_transactions": failures,
        "overshoot_skip_rows": overshoot_skips,
        "elapsed_seconds": elapsed,
        "throughput_ops_per_sec": (successes / elapsed) if elapsed > 0 else 0.0,
    }


async def amain(args: argparse.Namespace) -> None:
    record_cfg = CONFIG["record_types"][args.record_type]
    file_ext = record_cfg["file_ext"]
    fixture_profile = record_cfg["profile"]

    obj_cfg = CONFIG["object_storage"]
    bucket = os.getenv("S3_BUCKET", obj_cfg["bucket"])
    region = os.getenv("S3_REGION", obj_cfg["region"])
    endpoint = os.getenv("S3_ENDPOINT", obj_cfg["endpoint"])
    access_key = os.getenv("S3_ACCESS_KEY", "admin")
    secret_key = os.getenv("S3_SECRET_KEY", "admin-secret")
    owner_msp = obj_cfg.get("owner_msp", "Org1MSP")

    s3_client = make_s3_client(endpoint, access_key, secret_key, region)
    ensure_bucket(s3_client, bucket)

    pool = await asyncpg.create_pool(
        host=os.getenv("PGHOST", "postgres"),
        port=int(os.getenv("PGPORT", "5432")),
        user=os.getenv("PGUSER", "bench"),
        password=os.getenv("PGPASSWORD", "benchpass"),
        database=os.getenv("PGDATABASE", "healthbench"),
        min_size=min(2, args.workers),
        max_size=args.workers,
        command_timeout=int(CONFIG["harness"]["request_timeout_seconds"]),
    )

    detail_path = Path(args.detail_csv)
    detail_path.parent.mkdir(parents=True, exist_ok=True)
    detail_lock = asyncio.Lock()
    with detail_path.open("w", newline="", encoding="utf-8") as detail_handle:
        writer = csv.DictWriter(detail_handle, fieldnames=DETAIL_FIELDS)
        writer.writeheader()

        record_id_prefix = (
            f"{args.operation}-{args.record_type}-{args.target_bytes}"
            if args.operation == "upload"
            else "preload-discard"
        )
        if args.mode == "preload":
            # Preload populates state under stable record_ids that read ops can find.
            record_id_prefix = f"upload-{args.record_type}-{args.target_bytes}"

        try:
            summary = await run_workers(
                operation=args.operation if args.mode == "measure" else "preload" if args.mode == "preload" else args.operation,
                record_type=args.record_type,
                target_bytes=args.target_bytes,
                file_ext=file_ext,
                fixture_profile=fixture_profile,
                bucket=bucket,
                owner_msp=owner_msp,
                pool=pool,
                s3_client=s3_client,
                workers=args.workers,
                tx_count=args.tx_count,
                record_id_prefix=record_id_prefix,
                detail_writer=writer,
                detail_handle=detail_handle,
                detail_lock=detail_lock,
            )
        finally:
            await pool.close()

    summary_payload = {
        "run_id": args.run_id,
        "operation": args.operation,
        "mode": args.mode,
        "record_type": args.record_type,
        "target_payload_bytes": args.target_bytes,
        "workers": args.workers,
        "tx_count_target": args.tx_count,
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        **summary,
    }
    summary_path = Path(args.summary_json)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary_payload, indent=2), encoding="utf-8")
    print(json.dumps(summary_payload, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--operation", required=True, choices=["upload", "read"])
    parser.add_argument("--mode", default="measure", choices=["measure", "preload"])
    parser.add_argument("--record-type", required=True, choices=list(CONFIG["record_types"].keys()))
    parser.add_argument("--target-bytes", required=True, type=int)
    parser.add_argument("--workers", type=int, default=int(CONFIG["harness"]["workers"]))
    parser.add_argument("--tx-count", required=True, type=int)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--detail-csv", required=True)
    parser.add_argument("--summary-json", required=True)
    args = parser.parse_args()

    if args.target_bytes not in [int(s["target_payload_bytes"]) for s in CONFIG["scenarios"]]:
        raise SystemExit(f"target-bytes {args.target_bytes} is not in config/scenarios.json")

    # Math sanity: with workers=10 and tx_count=N, the highest op_index any
    # worker requests is ceil(N / workers) * workers. Make sure the fixture
    # count requirement matches so the runner can ensure assets exist.
    max_index = math.ceil(args.tx_count / args.workers) * args.workers
    if max_index <= 0:
        raise SystemExit("tx-count must be positive")

    asyncio.run(amain(args))


if __name__ == "__main__":
    main()
