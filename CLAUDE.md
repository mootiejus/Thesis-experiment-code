# Agent Instructions

This repository is a bachelor thesis benchmark project. Treat all work as thesis implementation work and keep scope disciplined.

## Project Scope

The thesis compares centralized and decentralized approaches for permissioned inter-organizational healthcare data sharing.

Implemented experiment folders:

- `pg_small_healthcare_centralized/`: PostgreSQL 18.3 centralized baseline
- `hf_small_healthcare_decentralized/`: Hyperledger Fabric + Caliper decentralized counterpart
- `hf_ipfs_large_healthcare_decentralized/`: Hyperledger Fabric metadata + Kubo/IPFS decentralized large-file counterpart
- `pg_seaweedfs_large_healthcare_centralized/`: PostgreSQL metadata + SeaweedFS S3-compatible centralized large-file counterpart

Large-file experiments must remain separate from the small-record experiments. Do not add large-file, S3, MinIO, IPFS, Ethereum, or off-chain workflows to `pg_small_healthcare_centralized/` or `hf_small_healthcare_decentralized/` unless explicitly requested for those folders. Large-file experiments use SeaweedFS (centralized) and Kubo/IPFS (decentralized); MinIO is intentionally excluded because it is no longer maintained.

## Cross-Experiment Methodology

Preserve comparability between PostgreSQL and Fabric wherever system semantics allow.

Current common benchmark shape:

- small structured healthcare-like records
- three profiles: `encounter`, `lab`, `imaging`
- two operations: `upload` and `read`
- deterministic synthetic data generation
- normalized metrics: success rate, throughput, latency minimum, maximum, median, and average
- Docker resource limits with fixed envelopes: PostgreSQL small uses `5 CPU / 9 GB`, Fabric small uses `5.5 CPU / 9 GB` for thesis runs after the Caliper client bump. The two large-file experiments share a `14 GB` memory envelope and a CPU envelope of `~18 CPU` (centralized `pg_seaweedfs_large_healthcare_centralized/` at exactly `18.0`, decentralized `hf_ipfs_large_healthcare_decentralized/` at `17.5` because a 22-core host caps Caliper's reachable cpuset at 6 cores; the 0.5 CPU gap is treated as "equal enough" for the thesis comparison). The Fabric block (peers, orderers, chaincode) on the decentralized side is held at the same per-service values used in `hf_small_healthcare_decentralized/`; the added budget vs HF-small is on IPFS (data plane) and Caliper (load generator).

Current fixed client concurrency methodology:

- PostgreSQL small uses `pgbench -c 10 -j 10`
- Fabric small and Fabric+IPFS large use `workers=10`, `transactionLoad=1` via Caliper
- PostgreSQL+SeaweedFS large uses `workers=10`, `transactionLoad=1` via a Python asyncio harness (pgbench cannot drive S3)
- Fabric orderer uses `MaxMessageCount=20`

Concurrency is controlled at a fixed level of ten benchmark clients. Do not introduce additional concurrency levels unless explicitly requested.

## Experiment-Specific Rules

When working inside an experiment folder, follow that folder's `AGENTS.md` first, then this root file.

PostgreSQL-specific rules live in:

- `pg_small_healthcare_centralized/AGENTS.md`
- `pg_seaweedfs_large_healthcare_centralized/AGENTS.md`

Fabric-specific rules live in:

- `hf_small_healthcare_decentralized/AGENTS.md`
- `hf_ipfs_large_healthcare_decentralized/AGENTS.md`

## Documentation Rules

Keep documentation consolidated:

- root `README.md`: project-wide overview and methodology status
- root `AGENTS.md`: project-wide implementation rules
- experiment `README.md`: experiment-specific runbook and explanation
- experiment `AGENTS.md`: experiment-specific implementation rules

Do not reintroduce separate chat-brief files unless explicitly requested.

## Validation Expectations

For code or config changes, validate as much as practical:

- run syntax checks for modified Python, JavaScript, shell, or Go files where applicable
- regenerate assets when config or generator logic changes
- run `docker compose config` when Compose files change
- for Fabric config changes, validate `cryptogen` / `configtxgen` when Docker access is available
- clearly state any runtime validation that could not be performed

## Safety Boundaries

Do not broaden scope without explicit approval:

- no workload mixes unless requested
- no large/off-chain file architecture in small-record experiments
- no additional storage systems in the current phase
- no additional concurrency methodology changes unless explicitly requested
