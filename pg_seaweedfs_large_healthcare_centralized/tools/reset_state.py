"""TRUNCATE the metadata table and clear the SeaweedFS bucket.

Run inside the bench container (uses the in-network endpoints).
"""
from __future__ import annotations

import asyncio
import os
import sys

import asyncpg
import boto3
from botocore.client import Config as BotoConfig


async def reset_db() -> None:
    conn = await asyncpg.connect(
        host=os.getenv("PGHOST", "postgres"),
        port=int(os.getenv("PGPORT", "5432")),
        user=os.getenv("PGUSER", "bench"),
        password=os.getenv("PGPASSWORD", "benchpass"),
        database=os.getenv("PGDATABASE", "healthbench"),
    )
    try:
        await conn.execute("TRUNCATE TABLE hc_bench.file_records;")
    finally:
        await conn.close()


def reset_bucket() -> None:
    bucket = os.getenv("S3_BUCKET", "healthcare")
    client = boto3.client(
        "s3",
        endpoint_url=os.getenv("S3_ENDPOINT", "http://seaweed-s3:8333"),
        aws_access_key_id=os.getenv("S3_ACCESS_KEY", "admin"),
        aws_secret_access_key=os.getenv("S3_SECRET_KEY", "admin-secret"),
        region_name=os.getenv("S3_REGION", "us-east-1"),
        config=BotoConfig(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
        ),
    )
    try:
        client.head_bucket(Bucket=bucket)
    except Exception:
        client.create_bucket(Bucket=bucket)
        return

    paginator = client.get_paginator("list_objects_v2")
    to_delete: list[dict[str, str]] = []
    for page in paginator.paginate(Bucket=bucket):
        for obj in page.get("Contents", []) or []:
            to_delete.append({"Key": obj["Key"]})
            if len(to_delete) == 1000:
                client.delete_objects(Bucket=bucket, Delete={"Objects": to_delete})
                to_delete = []
    if to_delete:
        client.delete_objects(Bucket=bucket, Delete={"Objects": to_delete})


def main() -> None:
    target = sys.argv[1] if len(sys.argv) > 1 else "all"
    if target in ("all", "db"):
        asyncio.run(reset_db())
    if target in ("all", "bucket"):
        reset_bucket()
    print(f"[OK] reset {target}")


if __name__ == "__main__":
    main()
