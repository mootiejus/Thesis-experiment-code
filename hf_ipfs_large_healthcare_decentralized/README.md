# Hyperledger Fabric + IPFS Large-File Healthcare Benchmark

This experiment is the decentralized large-file counterpart to the small-record Fabric benchmark. Hyperledger Fabric stores file metadata and audit/governance state; Kubo/IPFS stores the file bytes.

The design models cross-organization healthcare sharing: Org1 uploads a file to its IPFS node and commits the CID/hash/size metadata to Fabric; Org2 reads the metadata from Fabric and retrieves the bytes through its own IPFS node.

## Architecture

- Fabric: two orgs, one peer per org, three Raft orderers, LevelDB world state.
- Channel and chaincode: `healthcarefileschannel` / `healthcare-files`.
- Chaincode functions: `PutFileRecord`, `GetFileRecord`, `FileRecordExists`.
- IPFS: `ipfs/kubo:v0.40.1`, one daemon per org: `ipfs0.org1` and `ipfs1.org2`.
- Private swarm: generated `config/ipfs/swarm.key`, public bootstraps removed, nodes bootstrapped and peered to each other before benchmarking.
- Caliper: `0.7.1`, `workers=10`, `transactionLoad=1`.
- Resource envelope: `6.5 CPU / 14 GB`. IPFS daemons default to disjoint 2-core ranges (`cpuset=16-17` for Org1, `18-19` for Org2) on hosts that expose at least 20 logical CPUs; the `cpus: 1.0` quota still caps each daemon at one CPU's worth of compute, while the range gives the kernel flexibility on Intel hybrid (P+E) layouts where some specific CPU IDs are not solo-schedulable. Override `IPFS0_CPUSET` and `IPFS1_CPUSET` to tune for your host.
- Published host ports are offset from the small Fabric experiment by default: orderers `11050/12050/13050`, peers `11051/11052`, chaincode `11999`.

### Kubo container hardening

The two `ipfs/kubo:v0.40.1` services run with two host-compatibility tweaks that diverge from the upstream image defaults:

- `user: "1000:1000"` — forces the entrypoint to run as the `ipfs` user from PID 1, skipping the root → `su-exec ipfs` drop. On Docker Desktop / WSL2 named volumes (and AWS EFS, per [kubo#10693](https://github.com/ipfs/kubo/issues/10693)) the lock file `/data/ipfs/repo.lock` was being created during the root phase and was unreadable to the dropped user, so init failed with `permission denied`. With `user:` set, init runs entirely as uid 1000 and the lock issue cannot occur.
- `/data/ipfs` is a **bind mount** under `./generated/ipfs/<org>/data` rather than a named volume, so the host filesystem ownership (uid 1000, owned by the invoking user) matches the in-container `ipfs` uid from the start. Successful runs leave the kubo repo on disk; `scripts/reset_network.sh` wipes both `data` and `export` directories before each scenario reset so each measurement starts from an empty repo.
- `IPFS_TELEMETRY=off` — disables kubo's anonymous telemetry POST. Avoids outbound HTTP from the IPFS node and removes the periodic background work that would otherwise add a small amount of network/CPU noise to measurements.

Kubo `>=0.40` enables AutoConf and ships `Bootstrap=["auto"]` by default. The init script writes explicit values (`AutoConf.Enabled=false`, `Bootstrap=[]`, `Swarm.AddrFilters=[]`) so the daemon does not try to fetch a public configuration service on a private swarm and so the `IPFS_PROFILE=server` filter list does not block our Docker bridge (`172.18.0.0/16`).

Fabric never stores file bytes and chaincode never calls IPFS. The on-chain value is a small metadata record containing ID, type, CID, SHA-256, size, owner MSP, and Fabric proposal timestamp. `PutFileRecord` validates the file type and SHA-256 shape; clients do not supply timestamps.

### Parity decisions vs the centralized counterpart

The centralized counterpart (`pg_seaweedfs_large_healthcare_centralized/`) is configured to mirror this side's client behavior, so deviations on either side break the comparison:

- **Single HTTP stream per upload.** Caliper issues one `POST /api/v0/add` per transaction; the centralized side has been pinned to single-stream S3 PUTs to match. If you switch Kubo to a multi-connection client library, raise the centralized side's boto3 `max_concurrency` in lockstep.
- **No client retries.** Caliper's IPFS HTTP client has no retry layer; the centralized side has been pinned to `boto3 max_attempts=1`. Do not add retries on either side without adding them on both.
- **Transaction floor: ≥ 25** (see the Scenarios table below).
- **`GOMAXPROCS=1` on Kubo** matches each daemon's `cpus: 1.0` quota. The decentralized envelope spends 3.5 CPU on Fabric (orderers + peers + chaincode) and 2.0 on storage; the centralized envelope spends 1.0 on Postgres and 4.5 on SeaweedFS. Same `5.5 CPU` total for storage + metadata; the split reflects the architectural cost of consensus and is not a tuning advantage.
- **Caliper has `cpus: 6.0`; the centralized `bench` has `cpus: 1.0`.** Caliper (Node.js) saturated at ~90% of one CPU during 1 MiB upload runs; equalizing would reintroduce a client-side bottleneck. Treat the gap as a client-runtime characteristic, not a workload advantage.
- **Hash timing reporting format differs by side.** This side reports a separate `hashMs` column; the centralized side accounts hash verify time as the share of `object_io_ms` after `first_byte_ms`. Both include the work in `end_to_end_ms`. Document the format difference in the thesis rather than refactoring either side.

## Workflows

Upload:

```text
Caliper worker reads fixture
SHA-256 hash in Node
POST /api/v0/add?cid-version=1&pin=true&progress=false&chunker=size-262144 to ipfs0.org1
submit Fabric PutFileRecord
```

Read:

```text
evaluate Fabric GetFileRecord as Org2
POST /api/v0/cat?arg=<cid> to ipfs1.org2
stream downloaded bytes through SHA-256 verification
```

Reads use only the CID learned from Fabric and the reader organization's own Kubo API. They do not fetch directly from Org1's HTTP endpoint and do not use shared Docker volumes as a transfer path.

Kubo uses an explicit `size-262144` chunker for benchmark adds so fixture bytes produce stable CIDs across Kubo default changes. Successful upload and read-preload fixtures are deleted after IPFS add plus Fabric commit, and `run-one` regenerates the selected scenario's fixtures inside each repeat so `REPEAT>1` remains safe.

This benchmark measures decentralized metadata/audit plus cross-org retrieval. IPFS pinning is local persistence, not automatic replicated storage durability; IPFS Cluster is intentionally out of scope.

## Scenarios

Size ladder:

```text
524288, 1048576, 4194304, 16777216, 67108864, 268435456, 1073741824
```

Per-scenario transaction counts in `config/scenarios.json`:

| Size    | preload_rows | upload_transactions | read_transactions |
|---------|--------------|---------------------|-------------------|
| 512 KiB | 100          | 100                 | 100               |
| 1 MiB   | 100          | 100                 | 100               |
| 4 MiB   | 50           | 50                  | 50                |
| 16 MiB  | 25           | 25                  | 25                |
| 64 MiB  | 25           | 25                  | 25                |
| 256 MiB | 25           | 25                  | 25                |
| 1 GiB   | 25           | 25                  | 25                |

The four largest sizes were previously at 20/10/10/10. They were raised to honor the root methodology's ≥ 25-tx floor and to match the centralized counterpart's counts. Lowering any of these without lowering the centralized side in lockstep will break apples-to-apples comparison.

Profiles:

- `encounter`: MP4 video fixture (`.mp4`)
- `lab`: PDF lab report fixture (`.pdf`)
- `imaging`: DICOM imaging fixture (`.dcm`)

Synthetic fixtures are deterministic and generated under `generated/fixtures/<type>/<size>/`. `run-one` creates the fixture count required for the selected scenario, rounded up to the next multiple of `caliper_workers` (defensive: the `operationIndex` formula in `caliper/workloads/fixtures.js` can request indices up to `workers * ceil(N/workers)` when txNumber is not a clean multiple of workers). The shipped scenarios.json values all divide evenly by 10, so the rounding is a no-op for them. Use `python3 tools/generate_assets.py --all-fixtures` only when you deliberately want the full fixture set on disk.

The encounter generator requires `ffmpeg` with `libx264` support and writes playable H.264 MP4 files. It pads the MP4 with a top-level `free` box to hit the exact target size and reuses an existing encounter fixture only when `ffprobe` confirms it contains an H.264 video stream, so older non-video placeholders are regenerated. The trailing `free` box must contain at least 1024 bytes of seed-derived random padding so each fixture index hashes to a distinct CID; the generator errors out if the target size leaves less unique padding than that, rather than silently producing colliding CIDs. `--strict-ffmpeg` remains accepted for command compatibility; strict playable-video generation is now the default.

Real medical datasets such as TCIA DICOM, EchoNet-Dynamic videos, or MIMIC-IV-Note can be used only as optional validation material because they add licensing, access, and reproducibility constraints.

## Metrics

Each run writes raw per-operation details to:

```text
results/raw/<run_id>/operation_details.csv
```

The parsed summary appends one row to:

```text
results/results.csv
```

Important timing fields:

- `hash_ms`: upload-side SHA-256 time
- `object_io_ms`: IPFS add or cat time
- `upload_commit_ms`: Fabric submit/commit time for upload
- `upload_total_ms`: full upload time, equal to hash plus IPFS add plus Fabric submit/commit
- `metadata_tx_ms`: Fabric submit/evaluate time
- `hash_verify_ms`: read-side SHA-256 verification time
- `first_byte_ms`: read-side time to first byte from Org2's IPFS cat request
- `end_to_end_ms`: full operation time

The CSV also records fixture path/profile/ext, actual fixture size, CID, downloaded byte count, hash match, failure stage, and IPFS node.

## Commands

Generate Caliper YAML and metadata only:

```bash
make generate
```

Start Fabric, IPFS, and Caliper:

```bash
make up
make create-channel
make deploy-chaincode
```

Run the IPFS smoke test:

```bash
make ipfs-smoke
```

Run one scenario:

```bash
make run-one TYPE=encounter TARGET_BYTES=1048576 OPERATION=upload
make run-one TYPE=encounter TARGET_BYTES=1048576 OPERATION=read
```

Run all scenarios:

```bash
make run-all
```

Validate static syntax and Compose:

```bash
make validate
```

## Operational notes

- **`make down` vs `make run-one`**: `scripts/down.sh` passes `-v` so kubo data volumes are wiped on a manual teardown. Without `-v`, a previously running daemon's persisted config (including any `IPFS_PROFILE=server` AddrFilters baked in before our private-swarm overrides applied) would survive into the next `make up` and prevent the bridge dial.
- **kubo restart in `bootstrap_ipfs.sh`**: a few of the kubo settings written by `apply_ipfs_config` (`Swarm.AddrFilters`, `AutoConf.Enabled`, `Bootstrap`) are read once at daemon startup to build the connection gater and routing client, so writing them on a running daemon updates the persisted config but does not touch the live process. The bootstrap script restarts both kubo containers between `apply_ipfs_config` and `swarm connect` so the gater is rebuilt from the new config before peering.
- **Cryptogen `priv_sk` rename**: cryptogen names every EC private key after its SKI hash (`<hex>_sk`). caliper-fabric 0.7.x reads private keys at the exact path declared in `caliper/network.yaml`, so `scripts/generate_artifacts.sh` copies (not renames) every `<hex>_sk` to `priv_sk` in the same directory after cryptogen runs. Fabric's BCCSP keystore lookup keeps using the original SKI-named file.
- **`ensure_node_modules` marker**: `tools/run_scenario.py` writes `.node_modules_installed` after a successful `npm ci` and reuses `node_modules` only if the marker exists *and* its mtime is at least as recent as `package-lock.json` and `package.json`. A half-finished `npm ci` will not be treated as installed on the next run.
- **Worker-0 preload time at the largest sizes**: read scenarios serially preload every record from worker 0 before any worker starts measuring (25 × 1 GiB = ~25 GiB through Org1's kubo, then 25 sequential Fabric submits). The transaction count was raised from 10 to 25 to honor the root methodology's ≥25-tx floor; the 1 GiB scenario therefore takes ~2.5× longer to preload than under the previous configuration. If Caliper times out, validate with a single-repeat 1 GiB run in isolation first.

## Documentation References

- Kubo RPC API: https://docs.ipfs.tech/reference/kubo/rpc/
- Kubo Docker/private swarm setup: https://docs.ipfs.tech/install/run-ipfs-inside-docker/
- IPFS DHT/content routing: https://docs.ipfs.tech/concepts/dht/
- IPFS Bitswap transfer: https://docs.ipfs.tech/concepts/bitswap/
- IPFS pinning semantics: https://docs.ipfs.tech/how-to/pin-files/
- Fabric Gateway submit/evaluate semantics: https://hyperledger-fabric.readthedocs.io/en/latest/gateway.html
