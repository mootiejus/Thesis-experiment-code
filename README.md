# Thesis Benchmark Project

This repository contains the bachelor thesis benchmark comparing centralized and decentralized approaches for permissioned inter-organizational healthcare data sharing.

The current work is split across four implemented experiments — two small-structured-record experiments and two large-file experiments:

- `pg_small_healthcare_centralized/`: centralized PostgreSQL 18.3 baseline using `pgbench`
- `hf_small_healthcare_decentralized/`: decentralized Hyperledger Fabric + Caliper counterpart
- `hf_ipfs_large_healthcare_decentralized/`: decentralized large-file benchmark using Hyperledger Fabric for metadata and Kubo/IPFS for file bytes
- `pg_seaweedfs_large_healthcare_centralized/`: centralized large-file benchmark using PostgreSQL for metadata and SeaweedFS for file bytes

Large-file experiments are treated as separate architectures because low-gigabyte files require external byte storage, metadata references, hashing, and network/disk throughput analysis.

## Current Methodology

The small-record benchmark phase uses structured healthcare-like records. The healthcare domain is used to justify permissioned inter-organizational sharing; deep clinical semantics are out of scope.

Both implemented experiments preserve:

- three record profiles: `encounter`, `lab`, and `imaging`
- two atomic operations: `upload` and `read`
- deterministic synthetic data generation
- normalized metrics: success rate, throughput, latency minimum, maximum, median, and average
- fixed Docker resource controls

Current important difference:

- PostgreSQL uses fixed client concurrency: `pgbench -c 10 -j 10`
- Fabric uses fixed client concurrency: `workers=10`, `transactionLoad=1`

The concurrency setting is controlled rather than studied as an independent variable. Each measured operation remains atomic, but each system is allowed ten independent benchmark clients to avoid measuring purely sequential round-trip behavior.

## Implemented Experiments

### PostgreSQL Centralized Baseline

Path: `pg_small_healthcare_centralized/`

Current state:

- PostgreSQL 18.3
- `pgbench` with custom scripts
- separate healthcare-like tables
- no JSON payload blobs
- small structured records up to `10 MB`
- Docker resource envelope: `5 CPU / 9 GB` total across database and benchmark client
- current concurrency: `pgbench -c 10 -j 10`

Use that folder's `README.md` and `AGENTS.md` for implementation-specific commands and rules.

### Hyperledger Fabric Decentralized Counterpart

Path: `hf_small_healthcare_decentralized/`

Current state:

- Hyperledger Fabric local Docker Compose network
- two organizations
- one peer per organization
- three Raft orderers
- one channel: `healthcarechannel`
- Go chaincode-as-a-service
- LevelDB world state
- TLS-enabled peer/orderer communication
- Hyperledger Caliper `0.7.1`
- small structured records capped at `1 MB`
- Docker resource envelope for thesis runs: `5.5 CPU / 9 GB` total across Fabric services and Caliper
- current load model: `workers=10`, `transactionLoad=1`

Use that folder's `README.md` and `AGENTS.md` for implementation-specific commands and rules.

### Hyperledger Fabric + IPFS Large-File Decentralized Counterpart

Path: `hf_ipfs_large_healthcare_decentralized/`

Current state:

- Hyperledger Fabric metadata ledger matching the small Fabric topology
- two organizations, one peer per organization, three Raft orderers
- one channel: `healthcarefileschannel`
- one chaincode: `healthcare-files`
- LevelDB world state
- two Kubo/IPFS daemons in a private swarm, one per org
- file bytes stored in IPFS, metadata/CID/hash/size stored in Fabric
- large-file size ladder from `512 KiB` to `1 GiB`
- current load model: `workers=10`, `transactionLoad=1`

Use that folder's `README.md` and `AGENTS.md` for implementation-specific commands and rules.

### PostgreSQL + SeaweedFS Large-File Centralized Counterpart

Path: `pg_seaweedfs_large_healthcare_centralized/`

Current state:

- PostgreSQL 18.3 stores file metadata and the S3 key
- SeaweedFS stores file bytes via its S3-compatible gateway (single-node, replication=000)
- four SeaweedFS services: master, volume, filer, S3 gateway
- one bucket: `healthcare`
- file bytes are uploaded over the S3 API; metadata + SHA-256 + size + S3 key are inserted into PostgreSQL
- large-file size ladder identical to the IPFS experiment: `512 KiB` to `1 GiB`
- benchmark driver is a Python asyncio harness (pgbench cannot drive S3)
- current load model: `workers=10`, `transactionLoad=1`
- Docker resource envelope: `6.5 CPU / 14 GB` total

Use that folder's `README.md` and `AGENTS.md` for implementation-specific commands and rules.

## Large-File Work

Large-file experiments are kept separate from the small-record projects.

Implemented decentralized direction:

- `hf_ipfs_large_healthcare_decentralized/` stores metadata, CIDs, hashes, provenance, and size in Fabric.
- Kubo/IPFS stores the file bytes in a private two-org swarm.
- timings distinguish Fabric metadata transaction time, IPFS add/cat time, hash/verification time, and end-to-end workflow time.

Implemented centralized direction:

- `pg_seaweedfs_large_healthcare_centralized/` stores metadata, S3 keys, hashes, provenance, and size in PostgreSQL.
- SeaweedFS stores the file bytes behind its S3-compatible gateway.
- timings distinguish DB transaction time, S3 PUT/GET wall time, time-to-first-byte (read), hash/verification time, and end-to-end workflow time.
- file sizes, fixture bytes, profiles, worker count, and load shape are identical to the IPFS experiment for direct apples-to-apples comparison.


## Documentation Layout

The intended consolidated documentation structure is:

- root `README.md`: project-wide overview and current methodology status
- root `AGENTS.md`: project-wide implementation rules
- each experiment folder `README.md`: runbook and experiment-specific details
- each experiment folder `AGENTS.md`: implementation-agent rules for that experiment
