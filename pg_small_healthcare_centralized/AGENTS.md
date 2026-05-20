# Agent Instructions

This repository is a bachelor thesis benchmark project. Treat all work here as thesis implementation work, not as a generic application or unrelated scraping project.

## Current Scope

- Work only on the centralized PostgreSQL baseline unless explicitly instructed otherwise.
- PostgreSQL 18.3 is the only active system under test in this phase.
- Hyperledger Fabric will be added later.
- S3, MinIO, IPFS, Ethereum, and other off-chain storage are out of scope for the current phase.
- Large/off-chain file benchmarking is out of scope for the current phase.

## Benchmark Methodology

- Benchmark structured healthcare-like records only.
- Use separate healthcare-like tables rather than one generic payload table.
- Do not use JSON payload blobs for the benchmarked record payload.
- Keep schemas stable across scenarios.
- Vary record size through typed variable-length text columns.
- Use the explicit target-size list in `config/scenarios.json`.
- Keep the three payload-distribution profiles:
  - `encounter`: hybrid
  - `lab`: distributed
  - `imaging`: concentrated

## Operations

- Benchmark only two atomic operations:
  - `upload`: one transaction inserting one record
  - `read`: one transaction reading one previously uploaded record
- One measured `pgbench` transaction must correspond to exactly one upload or one read.
- Do not add workload mixes.
- Keep fixed client concurrency at `pgbench -c 10 -j 10` unless the methodology is explicitly changed.
- Do not add additional concurrency levels unless explicitly requested.

## Tooling

- Use `pgbench` as the PostgreSQL benchmark engine.
- Python is acceptable for orchestration, deterministic data generation, and parsing.
- Generated SQL under `generated/` is runtime output; prefer editing the generator and config instead of hand-editing generated files.
- Avoid inspecting large generated SQL files unless debugging a specific generated artifact.

## Metrics

Required metrics are:

- success rate
- throughput
- latency minimum
- latency maximum
- latency median
- latency average

Metrics should be derived from `pgbench` summary output and transaction logs.

## Resource Controls

- Preserve fixed Docker resource limits unless explicitly asked to change them.
- The default PostgreSQL resource envelope is `5.00` CPUs and `9g` memory across `postgres` + `bench`, matching the current total Fabric experiment envelope.
- Preserve PostgreSQL 18 Docker volume layout:
  - mount at `/var/lib/postgresql`
  - do not mount at `/var/lib/postgresql/data`
- For WSL2 runs, describe CPU pinning as fixed WSL2-visible logical CPU affinity unless P-core/E-core mapping is explicitly verified.

## Validation

When changing code, validate as much as practical:

- run Python syntax checks for modified Python files
- run asset generation if generator, config, or schema changed
- run `docker compose config` if Docker Compose changed
- mention clearly when Docker runtime validation could not be performed

## Documentation

- Keep README/runbook aligned with implementation changes.
- Document methodology changes plainly and keep thesis scope narrow.
- Do not add Fabric, off-chain storage, concurrency, or large-file workflow documentation as if already implemented.
