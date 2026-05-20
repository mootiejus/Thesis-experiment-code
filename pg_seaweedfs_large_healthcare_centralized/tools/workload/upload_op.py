"""Upload op: stream-hash → S3 PUT (multipart) → DB INSERT."""
from __future__ import annotations

import asyncio
import hashlib
import time
from pathlib import Path
from typing import Any

import asyncpg
from boto3.s3.transfer import TransferConfig

CHUNK_SIZE = 1024 * 1024  # 1 MiB streaming chunks for hashing
# Single-stream upload per worker for parity with the Fabric+IPFS side, where
# each Caliper worker issues one HTTP POST to Kubo per transaction. boto3 still
# falls back to multipart if a file exceeds S3's 5 GiB single-PUT limit, but
# all current scenarios (max 1 GiB) stay below that ceiling, so every upload
# is a single PUT on a single connection.
MULTIPART_CONFIG = TransferConfig(
    multipart_threshold=5 * 1024 * 1024 * 1024,
    multipart_chunksize=8 * 1024 * 1024,
    max_concurrency=1,
    use_threads=False,
)


def _stream_sha256(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _s3_put(s3_client, bucket: str, key: str, path: Path) -> None:
    s3_client.upload_file(
        Filename=str(path),
        Bucket=bucket,
        Key=key,
        Config=MULTIPART_CONFIG,
    )


async def upload_op(
    *,
    pool: asyncpg.Pool,
    s3_client,
    bucket: str,
    owner_msp: str,
    record_id: str,
    record_type: str,
    fixture_path: Path,
    s3_key: str,
) -> dict[str, Any]:
    """Run one upload op; returns the per-op detail dict."""
    op_started = time.perf_counter()
    result: dict[str, Any] = {
        "success": 0,
        "record_id": record_id,
        "fixture_path": str(fixture_path),
        "s3_bucket": bucket,
        "s3_key": s3_key,
        "hash_match": "",
        "failure_stage": "",
        "sha256": "",
        "actual_fixture_bytes": 0,
        "s3_object_bytes": "",
        "hash_ms": "",
        "object_io_ms": "",
        "metadata_tx_ms": "",
        "first_byte_ms": "",
        "hash_verify_ms": "",
        "upload_total_ms": "",
        "end_to_end_ms": "",
    }

    try:
        hash_started = time.perf_counter()
        sha256_hex, actual_bytes = await asyncio.to_thread(_stream_sha256, fixture_path)
        result["hash_ms"] = (time.perf_counter() - hash_started) * 1000.0
        result["sha256"] = sha256_hex
        result["actual_fixture_bytes"] = actual_bytes
    except Exception as exc:  # noqa: BLE001
        result["failure_stage"] = "hash"
        result["end_to_end_ms"] = (time.perf_counter() - op_started) * 1000.0
        result["error_message"] = str(exc)
        return result

    try:
        s3_started = time.perf_counter()
        await asyncio.to_thread(_s3_put, s3_client, bucket, s3_key, fixture_path)
        result["object_io_ms"] = (time.perf_counter() - s3_started) * 1000.0
        result["s3_object_bytes"] = actual_bytes
    except Exception as exc:  # noqa: BLE001
        result["failure_stage"] = "s3_put"
        result["end_to_end_ms"] = (time.perf_counter() - op_started) * 1000.0
        result["error_message"] = str(exc)
        return result

    try:
        db_started = time.perf_counter()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO hc_bench.file_records
                    (record_id, record_type, s3_bucket, s3_key, sha256, size_bytes, owner_msp)
                VALUES ($1, $2, $3, $4, $5, $6, $7)
                """,
                record_id,
                record_type,
                bucket,
                s3_key,
                sha256_hex,
                actual_bytes,
                owner_msp,
            )
        result["metadata_tx_ms"] = (time.perf_counter() - db_started) * 1000.0
    except Exception as exc:  # noqa: BLE001
        result["failure_stage"] = "db_insert"
        result["end_to_end_ms"] = (time.perf_counter() - op_started) * 1000.0
        result["error_message"] = str(exc)
        return result

    end_to_end = (time.perf_counter() - op_started) * 1000.0
    result["end_to_end_ms"] = end_to_end
    result["upload_total_ms"] = end_to_end
    result["success"] = 1
    result["failure_stage"] = "none"
    return result
