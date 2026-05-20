# Agent Instructions

This repository is the decentralized Hyperledger Fabric counterpart to the PostgreSQL healthcare benchmark.

## Current Scope

- Work only on the Fabric + Caliper decentralized benchmark unless explicitly instructed otherwise.
- Keep the design comparable to the PostgreSQL baseline.
- Use Hyperledger Fabric with LevelDB world state.
- Use Hyperledger Caliper as the benchmark engine.
- Do not add S3, MinIO, IPFS, Ethereum, private data collections, CouchDB, or large off-chain files in this phase.
- Keep the maximum target payload size at `1048576` bytes unless the methodology is explicitly changed.

## Benchmark Methodology

- Preserve the three healthcare-like record profiles:
  - `encounter`: hybrid
  - `lab`: distributed
  - `imaging`: concentrated
- One upload equals one chaincode submit transaction.
- One read equals one chaincode evaluate query.
- Store each record as one typed JSON-marshaled value in Fabric world state.
- JSON is only the Fabric serialization format for typed records, not a generic unstructured payload-table design.
- Keep Caliper configured for fixed client concurrency: `workers=10`, `transactionLoad=1`.
- Keep Fabric orderer `MaxMessageCount=20` unless the methodology is explicitly changed.
- Do not add additional concurrency levels unless explicitly requested.

## Tooling

- Use Go chaincode.
- Use Caliper Node.js workload modules.
- Prefer changing the generator/config instead of editing generated benchmark YAML manually.
- Generated outputs under `generated/` and `results/` are runtime artifacts.

## Resource Controls

- Preserve fixed Docker resource limits unless explicitly asked to change them.
- The HF-small resource envelope for thesis runs is `5.50` CPUs and `9g` memory across orderers, peers, chaincode, and Caliper.
- Caliper must use `CALIPER_CPUS=2.00`, `CALIPER_MEM_LIMIT=4g`, and `CALIPER_MEMSWAP_LIMIT=4g`; peer, orderer, and chaincode limits remain unchanged.

## Validation

When changing code, validate as much as practical:

- run Go formatting/build checks for chaincode
- run Node syntax checks for Caliper workloads
- run Python syntax checks for tooling
- run asset generation when config or generator logic changes
- run `docker compose config` if Compose files change
- clearly report if Fabric runtime validation could not be completed
