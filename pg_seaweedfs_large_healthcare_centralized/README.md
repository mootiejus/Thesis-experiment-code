# Centralized large-file healthcare benchmark (PostgreSQL + SeaweedFS)

This package implements the **centralized large-file** quadrant of the bachelor thesis benchmark.

- **system under test:** PostgreSQL 18.3 (metadata) + SeaweedFS (file bytes), single-node, single-tenant
- **storage model:** files in object storage, link + metadata in PostgreSQL — the production-realistic flow
- **operations only:** `upload` (SHA-256 → S3 PUT → DB INSERT) and `read` (DB SELECT → S3 GET → SHA-256 verify)
- **concurrency:** 10 asyncio workers, `transactionLoad = 1` (matches the IPFS experiment)
- **metrics:** success rate, throughput, latency minimum/maximum/median/average

## Cross-experiment alignment

This folder mirrors `hf_ipfs_large_healthcare_decentralized/` so the two large-file experiments are directly comparable:

- **identical** file sizes: 512 KiB, 1 MiB, 4 MiB, 16 MiB, 64 MiB, 256 MiB, 1 GiB
- **identical** profiles and fixture bytes (same generator, same seed)
- **identical** worker count and load shape (10 workers, 1 tx/worker/sec)
- **identical** transaction floor (≥ 25 tx per scenario; both sides at 25 for sizes ≥ 16 MiB)
- **identical** read-side integrity check (streaming SHA-256 verify against the value stored in metadata)
- **identical** per-operation CSV columns (with `s3_bucket`, `s3_key`, `s3_object_bytes` replacing the IPFS-specific CID columns)

### Parity decisions worth knowing

The harness deliberately mirrors the IPFS Caliper client's behavior to avoid silently advantaging the centralized side:

- **Single-stream uploads.** boto3 is configured with `max_concurrency=1, use_threads=False, multipart_threshold=5 GiB`. Every scenario file (max 1 GiB) goes via a single PUT on a single connection, matching Caliper's single HTTP POST to Kubo. Without this, boto3's default `max_concurrency=4` would give the centralized side 4× client-side parallelism per upload.
- **No client retries.** boto3 `max_attempts=1`. The IPFS Caliper workload has no retry layer, so a transient Kubo failure surfaces as a failed transaction; matching `max_attempts=1` keeps the centralized side from masking the same kind of failure under exponential backoff.
- **asyncpg connection pool = `workers`.** The pool's `max_size` equals the worker count, so the methodology's "10 in-flight" rule is honored at the database level too.
- **SeaweedFS healthchecks use `127.0.0.1`.** The Alpine-based Kubo image resolves `localhost` to `::1` first; SeaweedFS daemons bind IPv4-only when started with `-ip=<hostname>`. The literal IPv4 loopback avoids a `Connection refused` healthcheck failure that would otherwise block dependent services from coming up.

### Documented asymmetries (do not "fix")

- **Caliper has `cpus: 6.0`; this side's `bench` has `cpus: 1.0`.** Caliper (Node.js) saturates at ~90% of one CPU during 1 MiB upload runs — its overhead is heavier than the asyncio harness. Equalizing would make Caliper the bottleneck. Treat as a client-runtime characteristic, not a workload advantage.
- **Kubo runs with `GOMAXPROCS=1`** (single-threaded) at `cpus: 1.0`; SeaweedFS S3 runs multi-threaded at `cpus: 2.25`. The decentralized envelope spends 3.5 CPU on Fabric (orderers + peers + chaincode) and only 2.0 on storage; the centralized envelope spends 1.0 on Postgres and 4.5 on SeaweedFS. Same total (5.5 CPU on storage + metadata, plus client). The split reflects the architectural cost of consensus, not a tuning advantage.
- **PostgreSQL planner tuning** (`random_page_cost=1.1`, `effective_io_concurrency=200`) assumes SSD-backed storage, which is true for both sides' Docker volumes. The workload is single-row PK insert/select; the planner has no alternative plans to choose between, so the knobs barely matter empirically. Fabric's LevelDB has no analogous setting; this is documented as a hardware-truth choice, not unfair tuning.

## Resource limits

The default Docker stack allocates `18 CPU` and `14 GB` total across six services. CPU was raised from the original `6.5 CPU` envelope after observing sustained saturation on `seaweed-volume`, `seaweed-s3`, and `bench` during 16 MiB+ scenarios; memory was kept identical because anonymous-memory usage stayed well under each container's limit (the rest of `docker stats` was reclaimable page cache).

| Service          | CPU  | cpuset | Memory  | Notes                                  |
|------------------|------|--------|---------|----------------------------------------|
| `postgres`       | 1.00 | 0      | 3 GB    | PostgreSQL 18.3, metadata only         |
| `seaweed-master` | 0.25 | 1      | 256 MB  | cluster coordinator                    |
| `seaweed-volume` | 3.00 | 2-4    | 4 GB    | blob storage                           |
| `seaweed-filer`  | 0.50 | 5      | 512 MB  | required by S3 gateway                 |
| `seaweed-s3`     | 6.50 | 6-12   | 2304 MB | S3-compatible API on port 8333         |
| `bench`          | 6.75 | 13-19  | 4 GB    | asyncio harness                        |
| **Total**        | 18.0 |        | 14 GB   |                                        |

Cores 0–19 are allocated; cores 20–21 stay free for the host OS on a 22-CPU machine. The IPFS+HF counterpart at `hf_ipfs_large_healthcare_decentralized/` is still on the original 6.5 CPU envelope; it must be raised to `18 CPU / 14 GB` before thesis comparison runs so both sides operate at the same resource ceiling. Override via environment variables (`POSTGRES_CPUS`, `SEAWEED_VOLUME_MEM_LIMIT`, etc.) only for pilot runs. Thesis runs use the defaults.

### A note on memory accounting

`docker stats` reports a container's memory as `cgroup memory.current`, which **includes the Linux page cache**. For the `bench` and `postgres` containers, the headline number is dominated by file cache from streaming fixture I/O — the actual process anonymous memory (`memory.stat: anon`) is sub-MB on bench and < 100 MB on postgres. Page cache is reclaimable; it grows to fill the cgroup limit and shrinks under pressure. For thesis comparisons, prefer `memory.stat: anon` (working set) over `memory.current` (working set + cache) — the latter is a function of the cgroup limit, not workload demand.

## Schema

```sql
CREATE TABLE hc_bench.file_records (
    record_id     TEXT PRIMARY KEY,
    record_type   TEXT NOT NULL,           -- encounter | lab | imaging
    s3_bucket     TEXT NOT NULL,
    s3_key        TEXT NOT NULL,
    sha256        CHAR(64) NOT NULL,
    size_bytes    BIGINT NOT NULL,
    owner_msp     TEXT NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX file_records_type_idx ON hc_bench.file_records(record_type);
```

The columns mirror the chaincode `FileRecord` struct in the IPFS experiment — `s3_key` plays the role of `CID`, everything else lines up by name.

## Object-storage credentials

A single static S3 identity is committed to `config/seaweedfs/s3.config` for reproducibility:

```
access key:  admin
secret key:  admin-secret
endpoint:    http://seaweed-s3:8333    (inside the compose network)
             http://localhost:8333     (from the host)
bucket:      healthcare
```

The bucket is created once on first run by the harness.

## Runbook

### 1. Generate fixtures

```bash
make generate
```

Writes deterministic PDF, DICOM, and MP4 fixtures under `generated/fixtures/<profile>/<size>/` and a `generated/scenario_metadata.json` index. Identical bytes to the IPFS experiment for the same `(profile, size, index)`.

### 2. Bring the stack up

```bash
docker compose down -v
make up
make wait
```

`make wait` polls `pg_isready` and the SeaweedFS S3 gateway until both report ready.

### 3. Run a single scenario

```bash
make run-one TYPE=lab TARGET_BYTES=524288 OPERATION=upload
make run-one TYPE=lab TARGET_BYTES=524288 OPERATION=read
```

For read scenarios, the runner first invokes the harness in `--preload` mode to populate S3 + DB.

### 4. Run the full matrix

```bash
make run-all REPEAT=1
```

Iterates 3 profiles × 7 sizes × {upload, read}.

### 5. Locate results

- raw per-op detail: `results/raw/<run_id>/operation_details.csv`
- raw harness summary: `results/raw/<run_id>/harness_summary.json`
- parsed per-run metrics: `results/parsed/<run_id>/metrics.json`
- cumulative CSV: `results/results.csv`

### 6. Reset between runs

```bash
make reset
```

`TRUNCATE`s `hc_bench.file_records` and clears the `healthcare` bucket on SeaweedFS.

### 7. Tear the stack down

```bash
make down
```

Use `docker compose down -v` to also delete the PostgreSQL volume and SeaweedFS data.

## How metrics are produced

Per-operation timings are written to `operation_details.csv` straight from the harness:

| Field              | Definition                                             |
|--------------------|--------------------------------------------------------|
| `hash_ms`          | streaming SHA-256 over the local fixture (upload only) |
| `object_io_ms`     | wall time of the S3 PUT or GET                         |
| `first_byte_ms`    | time from S3 GET start to the first response byte      |
| `metadata_tx_ms`   | wall time of the INSERT or SELECT                      |
| `hash_verify_ms`   | streaming SHA-256 over the downloaded bytes (read)     |
| `end_to_end_ms`    | full operation time                                    |
| `hash_match`       | `true` / `false` — read-side integrity check           |
| `failure_stage`    | `none`, `s3_put`, `db_insert`, `s3_get`, `db_select`, `hash_mismatch` |

The runner aggregates these into `results.csv` using the same column set as the PostgreSQL small experiment so existing aggregation tooling continues to work unchanged.

## Validation notes

Local validation covers:

- Python syntax (`python3 -m py_compile tools/**/*.py`)
- shell syntax (`bash -n scripts/*.sh`)
- compose validity (`docker compose config`)
- byte-exact fixture parity with the IPFS experiment (same generator, same seed)

Docker runtime validation depends on Docker being available on the host.
