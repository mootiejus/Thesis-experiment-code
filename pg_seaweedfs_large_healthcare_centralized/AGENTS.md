# Agent Instructions

This folder is the **centralized large-file** quadrant of the bachelor thesis benchmark: PostgreSQL stores file metadata and the S3 key, SeaweedFS stores file bytes. It is the centralized counterpart to `hf_ipfs_large_healthcare_decentralized/`.

## Scope

Work only inside this folder. Do not pull workflows from the small experiments here, and do not push large-file workflows back into the small experiments.

Out of scope for this folder:

- MinIO (no longer maintained — explicitly excluded)
- IPFS, Ethereum, additional blockchains
- Hyperledger Fabric (lives in the decentralized large folder)
- Multi-region or replicated SeaweedFS deployments
- Workload mixes
- Concurrency levels other than 10 workers / `transactionLoad=1`
- File sizes outside the locked seven-element list

## Methodology (locked)

- **Resource envelope:** `18 CPU` and `14 GB` total across all six services. The IPFS+HF counterpart in `hf_ipfs_large_healthcare_decentralized/` is still on the older `6.5 CPU / 14 GB` envelope; **it must be raised to `18 CPU / 14 GB` before any thesis comparison run** so the two sides are at the same resource level. The expansion was driven by sustained CPU saturation on `seaweed-volume`, `seaweed-s3`, and `bench` at the previous 6.5 CPU envelope.
- **File sizes (bytes):** `524288, 1048576, 4194304, 16777216, 67108864, 268435456, 1073741824` (512 KiB → 1 GiB).
- **Profiles:** `encounter` (.mp4, ffmpeg-generated), `lab` (.pdf), `imaging` (.dcm). Generator copied verbatim from the IPFS experiment so fixtures are byte-exact across the centralized/decentralized large pair.
- **Concurrency:** `workers = 10`, `transactionLoad = 1`. Driven by an asyncio Python harness (`tools/workload/harness.py`); pgbench cannot drive S3.
- **Operations:** `upload` (SHA-256 → S3 PUT → DB INSERT) and `read` (DB SELECT → S3 GET → streaming SHA-256 verify). One logical operation = one measured transaction.
- **Transaction floor:** every scenario runs at least 25 transactions (matches the root methodology rule). `config/scenarios.json` is at exactly 25 for all sizes ≥ 16 MiB.
- **Deterministic seed:** `424242` for fixture generation; per-tx seeds are `base + repetition`.
- **Replication:** SeaweedFS master `defaultReplication=000` (single node, no replicas).
- **Auth:** one static S3 identity (`admin` / `admin-secret`) with full `Read/Write/List/Admin` actions, checked into `config/seaweedfs/s3.config`.
- **Schema:** single `hc_bench.file_records` table, mirroring the chaincode `FileRecord` struct in the IPFS experiment.

## Cross-experiment parity decisions

Apples-to-apples comparison with `hf_ipfs_large_healthcare_decentralized/` requires each side to push the same client-side concurrency, the same retry semantics, and the same connection-pool ceiling. The following choices in this folder exist specifically to match the IPFS counterpart's behavior — do not change them without a matching change on the IPFS side.

- **Single-stream uploads.** `tools/workload/upload_op.py` configures `boto3.s3.transfer.TransferConfig(multipart_threshold=5 GiB, multipart_chunksize=8 MiB, max_concurrency=1, use_threads=False)`. The high `multipart_threshold` keeps every scenario file (max 1 GiB) on the single-PUT path; if multipart ever does kick in (files > 5 GiB), parts upload sequentially on one connection. This matches Caliper's IPFS workload, where each worker issues a single HTTP POST per `ipfs add`. The previous default (`max_concurrency=4, use_threads=True`) gave the centralized side 4× client-side parallelism per upload — invalidating the "10 workers, 1 in-flight" rule.
- **No client retries.** `tools/workload/harness.py` sets `retries={"max_attempts": 1}` on the boto3 client. boto3's standard mode would retry transient S3 failures with exponential backoff up to three times; the IPFS Caliper workload has no retry layer, so a transient slowness on Kubo fails the transaction. Matching the `max_attempts=1` semantics keeps the centralized side from silently masking failures the IPFS side would surface.
- **asyncpg pool = `workers`.** `harness.py` opens the pool with `min_size=min(2, workers)` and `max_size=workers`. The earlier `max_size=max(workers + 2, 12)` could allow brief bursts > 10 backend connections, drifting from the fixed-concurrency methodology.
- **Hash timing reporting differs by side, intentionally.** This side computes the read-side SHA-256 inline with `body.read(1 MiB)` and accounts the verify time as the share of `object_io_ms` after `first_byte_ms`. The IPFS side computes the hash inside the `data` event handler and exposes `hashMs` as a separate column. Both record the work; both include it in `end_to_end_ms`. Document this in the thesis methodology section rather than refactoring either side.
- **Healthcheck loopback uses `127.0.0.1`, not `localhost`.** The seaweed-master/filer/s3 healthchecks in `docker-compose.yml` use the literal IPv4 loopback. On Alpine 3.21 (`chrislusf/seaweedfs:latest`), `localhost` resolves to `::1` first via `/etc/hosts`, but the SeaweedFS daemons started with `-ip=<hostname>` bind IPv4-only. busybox `wget` against `localhost` then connects to `::1`, gets `Connection refused`, and the healthcheck never goes healthy — blocking the dependent containers' `service_healthy` gate. Keep the literal IP.
- **Postgres planner tuning is intentional.** `postgres/conf/postgresql.conf` sets `random_page_cost=1.1` and `effective_io_concurrency=200`, which assume SSD-backed storage. The workload is single-row PK insert/select on one tiny table, so the planner's plan choice is fixed regardless and the empirical impact of these knobs is negligible. They are kept truthful (the storage really is SSD); resetting to HDD defaults would be lying to the planner. Fabric's LevelDB has no analogous storage-aware knob — flag this in the thesis methodology section as a hardware-truth choice, not a tuning advantage.

## Known cross-experiment asymmetries (not fixed, document instead)

- **Caliper CPU envelope vs `bench` CPU envelope.** The IPFS counterpart allocates `cpus: 6.0` to its Caliper container; this side allocates `cpus: 1.0` to `bench`. Caliper saturates at ~90% of one CPU during 1 MiB upload runs — node.js + Caliper bookkeeping is heavier than the asyncio harness. Equalizing would just make Caliper the bottleneck. Treat the gap as a client-runtime characteristic, not a workload advantage.
- **GOMAXPROCS=1 on Kubo.** Each Kubo daemon is `cpus: 1.0` with `GOMAXPROCS=1`. The single-thread cap matches the per-CPU quota. The decentralized envelope spends 3.5 CPU on Fabric (orderers + peers + chaincode) and 2.0 on storage; this side spends 1.0 on Postgres and 4.5 on SeaweedFS. The split reflects the architectural cost of consensus, not a tuning unfairness — same total envelope, different allocation.

## Resource budget

Defaults must add up to 18 CPU and 14 GB. Override via env vars only for pilot runs; thesis runs use the defaults.

| Service        | CPU  | cpuset | Memory  |
|----------------|------|--------|---------|
| postgres       | 1.00 | 0      | 3 GB    |
| seaweed-master | 0.25 | 1      | 256 MB  |
| seaweed-volume | 3.00 | 2-4    | 4 GB    |
| seaweed-filer  | 0.50 | 5      | 512 MB  |
| seaweed-s3     | 6.50 | 6-12   | 2304 MB |
| bench          | 6.75 | 13-19  | 4 GB    |

The previous `6.5 CPU / 14 GB` allocation left `seaweed-volume`, `seaweed-s3`, and `bench` pegged at their CPU quotas during 16 MiB+ scenarios. Memory was never the bottleneck (anonymous memory < 100 MB on every container; the rest is reclaimable Linux page cache), so only CPU was raised. The IPFS+HF counterpart will inherit the same `18 CPU / 14 GB` envelope before thesis runs.

## Tooling

- Python 3 for orchestration, generation, and the workload harness. Async via `asyncio`, S3 via `aiobotocore`, Postgres via `asyncpg`.
- `tools/generate_assets.py` is duplicated from the IPFS experiment. Do not refactor into a shared module; the per-experiment-folder discipline is intentional.
- Generated fixtures and Caliper-style scenario metadata land under `generated/`. Treat them as runtime output; edit the generator and config instead of the artifacts.

## Metrics

Required metrics, recorded per run in `results/results.csv`:

- success rate
- throughput (ops/sec)
- latency minimum, maximum, median, average (ms)

Per-operation detail rows land in `results/raw/<run_id>/operation_details.csv` with the same column set as the IPFS experiment, plus `s3_bucket`, `s3_key`, `s3_object_bytes` in place of the IPFS-specific CID columns.

## Validation

When changing code, validate as much as practical:

- `python3 -m py_compile` on modified Python files
- `bash -n` on modified shell scripts
- `docker compose config` when compose changes
- regenerate fixtures and scenario metadata when the generator or config changes
- mention clearly when Docker runtime validation could not be performed

## Documentation

- `README.md` is the experiment runbook. Keep it aligned with implementation changes.
- Do not introduce separate brief files.
- The root `README.md` and `CLAUDE.md` list this folder; update both if scope changes.
