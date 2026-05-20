# Agent Instructions

This experiment is the decentralized large-file benchmark for the bachelor thesis. It compares a permissioned inter-organizational healthcare sharing design where Hyperledger Fabric stores metadata and IPFS stores file bytes.

## Current Scope

- Work only inside `hf_ipfs_large_healthcare_decentralized/` unless root docs explicitly need a link or scope clarification.
- Do not edit `hf_small_healthcare_decentralized/` for this phase.
- Keep the Fabric topology comparable to HF-small: two orgs, one peer per org, three Raft orderers, LevelDB world state, Caliper `0.7.1`.
- Keep the large-file architecture hybrid: Fabric metadata plus Kubo/IPFS bytes.
- Do not add IPFS Cluster, S3, MinIO, SeaweedFS, CouchDB, Ethereum, or Fabric private data collections unless explicitly requested.

## Benchmark Methodology

- Three file profiles are preserved as healthcare file types:
  - `encounter`: MP4 video fixture
  - `lab`: PDF fixture
  - `imaging`: DICOM fixture
- Encounter fixtures must be playable H.264 MP4 files generated with `ffmpeg`; use `ffprobe` to recognize reusable fixtures and do not silently substitute container-only or raw-byte placeholders.
- One upload equals: hash fixture, IPFS add to Org1, Fabric submit of metadata.
- One read equals: Fabric evaluate from Org2, IPFS cat through Org2, streamed SHA-256 verification.
- Chaincode stores only `FileRecord` metadata: ID, type, CID, SHA-256, size, owner MSP, Fabric proposal timestamp.
- Chaincode must never call IPFS or any external network service.
- `PutFileRecord` must derive timestamp from `GetTxTimestamp()` and reject unsupported types or malformed SHA-256 values.
- Keep Caliper fixed client concurrency at `workers=10`, `transactionLoad=1`.
- Every scenario must run at least 25 transactions (`preload_rows`, `upload_transactions`, `read_transactions` ≥ 25). The current `config/scenarios.json` is at exactly 25 for all sizes ≥ 16 MiB. Do not lower these without lowering the centralized counterpart in lockstep.
- Do not add a standalone metadata-only read benchmark unless explicitly requested.
- Keep private-swarm content routing enabled. Do not bypass Org2's Kubo node with direct Org1 HTTP or shared-volume file reads.

## Tooling

- Use Go chaincode.
- Use Caliper Node.js workload modules with streamed file and HTTP operations.
- Use Kubo `ipfs/kubo:v0.40.1`. The two ipfs services run with `user: "1000:1000"` and bind-mount `/data/ipfs` from `./generated/ipfs/<org>/data` so init runs entirely as the `ipfs` user from PID 1; this works around [kubo#10693](https://github.com/ipfs/kubo/issues/10693) (the root → su-exec drop leaves `repo.lock` unwritable on Docker Desktop / WSL2 named volumes). Do not revert these without an explicit reason.
- Keep IPFS add chunking explicit at `size-262144`.
- Keep `config/ipfs/swarm.key` generated and gitignored; never commit a real private-swarm key.
- Init writes `AutoConf.Enabled=false`, `Bootstrap=[]`, and `Swarm.AddrFilters=[]` to make kubo `>=0.40` work with a private swarm. These live in `config/ipfs/init.sh`, which is mounted as `/container-init.d/01-private-swarm.sh` and runs **on every container start** — before `exec ipfs daemon` — so the daemon's connection gater is built from the correct on-disk config from the very first start. `scripts/bootstrap_ipfs.sh` does **not** re-apply these settings and does **not** restart the kubo containers; it only adds bootstrap/peering/swarm-connect against the live daemons. Re-applying via the live API was previously needed to reseat `Swarm.AddrFilters` after writes, but caused a repo.lock race during the post-write restart.
- Generated fixture, IPFS, Caliper, and result outputs under `generated/` and `results/` are runtime artifacts.
- Prefer changing `tools/generate_assets.py` and `config/scenarios.json` over editing generated benchmark YAML manually.
- The default IPFS CPU sets assume a 22-core host and use disjoint 4-core ranges (`14-17` for Org1, `18-21` for Org2). The cpus quota (`4.0` per node) and cpuset core count (4) match so the full quota is reachable. Single-core pinning is intentionally avoided: it has been observed to fail on Docker Desktop / WSL2 hosts where some specific CPU IDs map to power-managed E-cores. Override `IPFS0_CPUSET` / `IPFS1_CPUSET` rather than widening the shared Fabric or Caliper CPU sets.
- `GOMAXPROCS` on each Kubo daemon matches the integer ceiling of its `cpus` quota (currently `4` for `cpus: 4.0`). This follows Kubo's own documented Docker example. Setting `GOMAXPROCS` higher than the cpus quota oversubscribes Go's scheduler against the cgroup CFS quota and produces tail-latency throttling artifacts; setting it lower wastes provisioned CPU. Update both values in lockstep.
- `tools/run_scenario.py` rounds the per-scenario fixture count up to a multiple of `caliper_workers` so the `operationIndex` formula in `caliper/workloads/fixtures.js` cannot ask for an index past the generated range when `txNumber` is not divisible by workers. `tools/generate_assets.py` applies the same rounding to `preloadRows` in the emitted Caliper YAML. Keep these in sync if either side changes.
- `scripts/generate_artifacts.sh` copies every cryptogen-produced `<hex>_sk` to `priv_sk` in the same keystore directory so `caliper/network.yaml`'s identity paths resolve, while Fabric's BCCSP keystore lookup keeps using the SKI-named file. Do not rename — keep both files.

## Resource Controls

- Preserve the planned local 17.5 CPU / 14 GB envelope unless explicitly changed. Memory is identical across all services to the original envelope:
  - peers: `1.25` CPU, `1536m` each
  - orderers: `0.25` CPU, `512m` each
  - chaincode: `0.25` CPU, `512m`
  - IPFS: `4.0` CPU, `3584m` each (`GOMAXPROCS=4`, `GOMEMLIMIT=3200MiB`)
  - Caliper: `6.0` CPU, `2048m`
- The Fabric block (peers, orderers, chaincode) is intentionally pinned to the same per-service values used in `hf_small_healthcare_decentralized/`, which ran without errors. The added CPU budget for the large-file experiment is allocated to IPFS (the data plane) and Caliper (the load generator), since those are the components that actually do bytes-on-the-wire work.
- The 22-core host constraint forces Caliper's cpuset to overlap with the orderers (`6-7`) and chaincode (`12-13`) cpusets. The hot SUT ranges (peers `0-3`, `8-11`; IPFS `14-17`, `18-21`) remain exclusive. Caliper's `cpus: 6.0` matches its 6-core cpuset (`4-7,12-13`) so the quota is actually reachable; raising `cpus` above 6 on this host would not give Caliper any more compute because the cpuset cap is hard.
- If high-size runs OOM, time out, or exhaust disk, record that as an observed system limit rather than silently changing the resource model.

## Cross-experiment parity decisions

Apples-to-apples comparison with `pg_seaweedfs_large_healthcare_centralized/` requires both sides to push the same client-side concurrency, the same retry semantics, and the same in-flight ceiling. The following choices in this folder either match the centralized counterpart's behavior or are documented asymmetries worth scrutinizing during the thesis defense.

- **Single HTTP stream per upload, by Caliper's design.** Each Caliper worker issues exactly one `POST /api/v0/add` per transaction; chunking into 256 KiB DAG blocks happens server-side inside Kubo and is opaque to the client. The centralized side has been pinned to match this (boto3 `max_concurrency=1, use_threads=False, multipart_threshold=5 GiB` so all scenario files go through a single PUT on a single connection). If you ever change Kubo to a multi-connection client library, raise the centralized side's `max_concurrency` to match — they must move together.
- **No client retries.** The Node-side Kubo HTTP client has no retry layer; transient daemon slowness fails the transaction. The centralized side has been pinned to match (`boto3 max_attempts=1`). Do not add retries on either side without adding them on both.
- **Transaction floor: ≥ 25.** All seven scenarios in `config/scenarios.json` are at 25 (sizes ≥ 16 MiB) or higher (smaller sizes were already 50/100). Earlier values (10/20 for the upper sizes) violated the root methodology's 25-tx floor and gave the two sides different dataset cardinalities.
- **`GOMAXPROCS` matches each Kubo daemon's cpus quota.** Each Kubo daemon is `cpus: 4.0` with `GOMAXPROCS=4`, mirroring Kubo's own documented Docker example (`cpus=4.0`, `GOMAXPROCS=4`, `GOMEMLIMIT=7500MiB` against `--memory=8000m`; we use `GOMEMLIMIT=3200MiB` against `mem_limit=3584m` because the 14 GiB total memory budget cannot give each Kubo node its docs-recommended 6 GiB). The earlier `cpus: 1.0` / `GOMAXPROCS=1` decision was tied to the original 6.5 CPU envelope; with the envelope grown to 17.5 CPU on this side and 18.0 on the centralized side, IPFS is sized as the data-plane analogue of SeaweedFS-volume + SeaweedFS-S3. Update `cpus`, cpuset width, and `GOMAXPROCS` in lockstep.
- **Caliper has `cpus: 6.0`; the centralized `bench` has `cpus: 6.75`.** Both load generators are sized well above their measured saturation points so neither becomes the bottleneck (Caliper saturated at ~90% of one CPU during 1 MiB upload runs). The 0.75 CPU asymmetry is forced by the 22-core host: Caliper's disjoint cpuset is 6 cores (`4-7,12-13`), so its cpus quota cannot exceed 6.0 without becoming unreachable. On a host with 27+ cores this could be widened to a fully disjoint 7-core cpuset and `cpus: 6.75` to match `bench` exactly. Treat the 0.5 CPU undershoot vs the centralized envelope as "equal enough" for the thesis comparison and document the host-size dependency.
- **Hash timing reporting differs by side, intentionally.** This side records the SHA-256 work in a separate `hashMs` column (computed inside the `data` event handler of the streamed read). The centralized side accounts the verify time as the share of `object_io_ms` after `first_byte_ms`. Both record the work; both include it in `end_to_end_ms`. Document the format difference in the thesis rather than refactoring either side.

## Validation

When changing code, validate as much as practical:

- run Python compile checks for tooling
- run Node syntax checks for Caliper workloads
- run Docker Compose config validation
- run Go build checks where Go or Docker access is available
- run `scripts/smoke_ipfs.sh` after IPFS/container changes when Docker images are available
- clearly report any runtime validation that could not be completed
