# PostgreSQL-only benchmark for healthcare-like structured records

This package implements the current **centralized baseline** for the bachelor thesis benchmark:

- **system under test:** PostgreSQL 18.3
- **benchmark engine:** `pgbench` with custom scripts
- **storage model:** all benchmarked records are stored natively in PostgreSQL
- **record model:** separate healthcare-like tables, no JSON payload blob
- **operations only:** one-record upload transaction and one-record read transaction
- **concurrency:** fixed to `-c 10 -j 10`
- **metrics:** success rate, throughput, latency minimum, latency maximum, latency median, latency average

## Current thesis alignment

The implementation now follows the current methodology decisions:

- explicit ascending target size list in bytes
- exact target size carried into generated metadata and parsed results
- three healthcare-like record types with deliberately different payload-distribution profiles
- no generic payload table
- no JSON blobs
- fixed client concurrency of `10`
- no workload families
- no off-chain storage
- no Hyperledger Fabric in this phase

The benchmark uses fixed client concurrency to match the Fabric experiment: `pgbench -c 10 -j 10`. Each measured `pgbench` transaction is still one atomic upload or read operation; concurrency is controlled rather than studied as a separate variable.

## Why an explicit size list is the better fit here

An explicit ordered size list is preferable to a formula-based progression for this thesis phase because it is simpler to audit, easier to reproduce exactly across revisions, and easier to cite directly in the methodology chapter. It also makes it straightforward to insert or remove one target size later without changing the rest of the sequence.

The current implementation uses this ascending list:

- `64`
- `256`
- `1024`
- `4096`
- `16384`
- `65536`
- `262144`
- `524288`
- `786432`
- `1048576`
- `1572864`
- `2097152`
- `3145728`
- `4194304`
- `6291456`
- `8388608`
- `10485760`

The upper limit is now `10 MB`.

## Directory structure

- `docker-compose.yml` - PostgreSQL 18.3 and client container
- `postgres/conf/postgresql.conf` - pinned PostgreSQL configuration
- `postgres/init/010_schema.sql` - schema for the three healthcare-like tables
- `config/scenarios.json` - explicit target-byte scenarios and transaction counts
- `tools/generate_assets.py` - deterministic generator for fixture SQL, pgbench scripts, and scenario metadata
- `tools/run_scenario.py` - runs one scenario end to end
- `tools/run_all.py` - runs the full PostgreSQL scenario matrix
- `tools/parse_pgbench.py` - extracts success rate, throughput, and latency statistics
- `generated/` - generated fixture SQL, pgbench scripts, and scenario metadata
- `results/` - raw pgbench outputs and parsed metrics

## Resource limits

The Docker Compose stack now applies fixed default container ceilings so each run is executed under the same declared resource budget.

Default limits:

- `postgres`: `3.00` CPUs, `cpuset=0-5`, `5g` memory, `5g` memory+swap ceiling, `256` PIDs
- `bench`: `2.00` CPU, `cpuset=4-5`, `4g` memory, `4g` memory+swap ceiling, `128` PIDs

Total default PostgreSQL experiment ceiling:

- `5.00` CPUs across `postgres` + `bench`
- `9g` memory across `postgres` + `bench`

This matches the current total default resource envelope of the Fabric experiment. PostgreSQL and Fabric distribute that same total budget differently because PostgreSQL has one database service plus one benchmark client, while Fabric has orderers, peers, chaincode, and Caliper.

These limits are defined directly in docker-compose.yml and can be overridden through environment variables if you need a different fixed budget for pilot runs:

- `POSTGRES_CPUS`
- `POSTGRES_CPUSET`
- `POSTGRES_MEM_LIMIT`
- `POSTGRES_MEMSWAP_LIMIT`
- `POSTGRES_PIDS_LIMIT`
- `BENCH_CPUS`
- `BENCH_CPUSET`
- `BENCH_MEM_LIMIT`
- `BENCH_MEMSWAP_LIMIT`
- `BENCH_PIDS_LIMIT`

With the current defaults, swap is effectively disabled for the containers because each `memswap_limit` equals the corresponding memory limit.

## Record-type profiles

The three record types are now intentionally differentiated by **payload distribution**, not only by name.

### `hc_bench.encounter_metadata`

Healthcare-like **hybrid** row shape.

- `record_id`
- `patient_id`
- `provider_id`
- `encounter_type`
- `department_code`
- `admission_time`
- `discharge_time`
- `status`
- `diagnosis_code`
- `triage_note`
- `care_plan_note`
- `discharge_note`
- `notes_primary`
- `notes_secondary`

Payload allocation rule:

- `notes_primary`: about 55%
- `triage_note`: about 15%
- `care_plan_note`: about 12%
- `discharge_note`: about 10%
- `notes_secondary`: about 8%

### `hc_bench.lab_result_metadata`

Healthcare-like **distributed** row shape.

- `record_id`
- `patient_id`
- `provider_id`
- `test_code`
- `sample_type`
- `collected_at`
- `reported_at`
- `result_value`
- `unit`
- `reference_range`
- `abnormal_flag`
- `specimen_note`
- `clinical_note`
- `interpretation_note`
- `quality_note`
- `reference_note`
- `followup_note`
- `comments_a`
- `comments_b`

Payload allocation rule:

- payload is spread evenly across the eight variable text columns
- no single text field dominates

### `hc_bench.imaging_study_header`

Healthcare-like **concentrated** row shape.

- `record_id`
- `patient_id`
- `provider_id`
- `study_uid`
- `modality`
- `body_part`
- `study_date`
- `series_count`
- `instance_count`
- `accession_number`
- `institution_name`
- `storage_reference`
- `integrity_hash`
- `description_short`
- `extended_metadata_large`

Payload allocation rule:

- `extended_metadata_large`: about 88%
- `description_short`: about 12%

## How size control works

The schema shape stays fixed for all scenarios. Record size is varied through variable-length text columns only.

The generator accepts an exact target size in bytes and deterministically creates a row for each record type that matches that target **in terms of total UTF-8 bytes across the record's textual columns**. This keeps sizing explicit and reproducible without introducing JSON blobs or per-scenario schema changes.

Generated scenario metadata is written to:

- `generated/scenario_metadata.json`

Parsed benchmark outputs also store the exact `target_payload_bytes` for every run.

The metadata now also records each record type's profile and the exact variable-text byte split used for that scenario.

## PostgreSQL 18 Docker volume fix

PostgreSQL 18 Docker images should mount a single volume at:

- `/var/lib/postgresql`

They should **not** mount the data directory directly at:

- `/var/lib/postgresql/data`

This project uses a dedicated volume named `pgdata_pg18` mounted at `/var/lib/postgresql`.

If you previously started the stack with the old layout or with the old schema, clear the persisted volume before bringing the updated stack up:

```bash
docker compose down -v
```

That is required both for the PostgreSQL 18 volume fix and for the updated benchmark table definitions.

## How metrics are produced

### Success rate

Derived from `pgbench` processed and failed transaction counts.

### Throughput

Derived from `pgbench` TPS and stored as `throughput_ops_per_sec`.

### Latency minimum, maximum, and median

Derived from the `pgbench -l` transaction log.

### Latency average

Taken from the `pgbench` summary output and also cross-recorded with a log-derived average for traceability.

## Transaction semantics

Each measured `pgbench` transaction corresponds to exactly one application operation.

### Upload

Each upload script contains:

- `BEGIN;`
- one `INSERT`
- `END;`

### Read

Each read script contains:

- `BEGIN;`
- one `SELECT ... WHERE record_id = :record_id`
- `END;`

No workload mixes and no extra SQL statements are included inside the measured transaction.

## Runbook

### 1. Setup

```bash
cd pg_small_healthcare_centralized
make generate
docker compose down -v
make up
make wait
```

If you want to use a different but still fixed resource budget for the entire experiment, export the variables before bringing the stack up. Example:

```bash
export POSTGRES_CPUS=3.00
export POSTGRES_CPUSET=0-5
export POSTGRES_MEM_LIMIT=5g
export POSTGRES_MEMSWAP_LIMIT=5g
export BENCH_CPUS=1.00
export BENCH_CPUSET=6-7
export BENCH_MEM_LIMIT=1g
export BENCH_MEMSWAP_LIMIT=1g
make up
```

### 2. Data generation

```bash
make generate
```

This creates:

- `generated/fixtures/*.sql`
- `generated/pgbench/*.sql`
- `generated/scenario_metadata.json`

### 3. Schema initialization

The schema initializes automatically from `postgres/init/010_schema.sql` when PostgreSQL starts with an empty volume.

To force a clean reinitialization:

```bash
docker compose down -v
make up
make wait
```

### 4. Run one upload scenario

Example: hybrid encounter upload at 1024 bytes

```bash
make run-one TYPE=encounter TARGET_BYTES=1024 OPERATION=upload
```

### 5. Run one read scenario

Example: distributed lab read at 4096 bytes

```bash
make run-one TYPE=lab TARGET_BYTES=4096 OPERATION=read
```

### 6. Run one large scenario

Example: concentrated imaging upload at 10 MB

```bash
make run-one TYPE=imaging TARGET_BYTES=10485760 OPERATION=upload
```

### 7. Run the full scenario matrix

```bash
make run-all REPEAT=1
```

This iterates through:

- all three record types
- every explicit target byte size in `config/scenarios.json`
- both operations: `upload` and `read`

### 8. Locate results

- raw pgbench output: `results/raw/<run_id>/`
- parsed per-run metrics: `results/parsed/<run_id>/metrics.json`
- cumulative CSV: `results/results.csv`

### 9. Optional helper commands

Reset all benchmark tables:

```bash
make reset
```

Load a deterministic read fixture manually:

```bash
make load TYPE=imaging TARGET_BYTES=65536
```

Tear the stack down:

```bash
make down
```

## Validation notes

The code is structured so local validation can cover:

- Python syntax
- deterministic generation of gradual target-size scenarios
- parsing of success rate, throughput, minimum latency, maximum latency, median latency, and average latency

Docker runtime validation depends on Docker availability in the current environment.
