"""Read op: DB SELECT → S3 GET (streaming) → SHA-256 verify."""
from __future__ import annotations

import asyncio
import hashlib
import time
from typing import Any

import asyncpg

CHUNK_SIZE = 1024 * 1024  # 1 MiB


def _s3_stream_hash(s3_client, bucket: str, key: str) -> tuple[str, int, float]:
    """Stream the object through SHA-256. Returns (hex, bytes, first_byte_ms)."""
    response = s3_client.get_object(Bucket=bucket, Key=key)
    body = response["Body"]
    digest = hashlib.sha256()
    total = 0
    first_byte_seen_at: float | None = None
    started = time.perf_counter()
    try:
        while True:
            chunk = body.read(CHUNK_SIZE)
            if first_byte_seen_at is None and chunk:
                first_byte_seen_at = time.perf_counter()
            if not chunk:
                break
            digest.update(chunk)
            total += len(chunk)
    finally:
        body.close()
    first_byte_ms = ((first_byte_seen_at or time.perf_counter()) - started) * 1000.0
    return digest.hexdigest(), total, first_byte_ms


async def read_op(
    *,
    pool: asyncpg.Pool,
    s3_client,
    record_id: str,
) -> dict[str, Any]:
    op_started = time.perf_counter()
    result: dict[str, Any] = {
        "success": 0,
        "record_id": record_id,
        "fixture_path": "",
        "s3_bucket": "",
        "s3_key": "",
        "hash_match": "",
        "failure_stage": "",
        "sha256": "",
        "actual_fixture_bytes": "",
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
        db_started = time.perf_counter()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT record_type, s3_bucket, s3_key, sha256, size_bytes
                FROM hc_bench.file_records
                WHERE record_id = $1
                """,
                record_id,
            )
        result["metadata_tx_ms"] = (time.perf_counter() - db_started) * 1000.0
        if row is None:
            result["failure_stage"] = "db_select_missing"
            result["end_to_end_ms"] = (time.perf_counter() - op_started) * 1000.0
            return result
        bucket = row["s3_bucket"]
        key = row["s3_key"]
        expected_sha = row["sha256"].strip()
        expected_bytes = int(row["size_bytes"])
        result["s3_bucket"] = bucket
        result["s3_key"] = key
        result["sha256"] = expected_sha
        result["actual_fixture_bytes"] = expected_bytes
    except Exception as exc:  # noqa: BLE001
        result["failure_stage"] = "db_select"
        result["end_to_end_ms"] = (time.perf_counter() - op_started) * 1000.0
        result["error_message"] = str(exc)
        return result

    try:
        s3_started = time.perf_counter()
        sha_hex, total_bytes, first_byte_ms = await asyncio.to_thread(
            _s3_stream_hash, s3_client, bucket, key
        )
        result["object_io_ms"] = (time.perf_counter() - s3_started) * 1000.0
        result["first_byte_ms"] = first_byte_ms
        result["s3_object_bytes"] = total_bytes
    except Exception as exc:  # noqa: BLE001
        result["failure_stage"] = "s3_get"
        result["end_to_end_ms"] = (time.perf_counter() - op_started) * 1000.0
        result["error_message"] = str(exc)
        return result

    # The S3 stream-hash above does the verify in a single pass; recording
    # hash_verify_ms separately as zero would understate the real work, so we
    # account it as the share of object_io_ms after the first byte. This
    # matches the IPFS read path's bookkeeping where streaming and verify
    # overlap and are reported via first_byte_ms / object_io_ms / end_to_end_ms.
    result["hash_verify_ms"] = max(0.0, float(result["object_io_ms"]) - first_byte_ms)
    result["hash_match"] = "true" if sha_hex == expected_sha else "false"
    if sha_hex != expected_sha:
        result["failure_stage"] = "hash_mismatch"
        result["end_to_end_ms"] = (time.perf_counter() - op_started) * 1000.0
        return result

    result["end_to_end_ms"] = (time.perf_counter() - op_started) * 1000.0
    result["success"] = 1
    result["failure_stage"] = "none"
    return result
