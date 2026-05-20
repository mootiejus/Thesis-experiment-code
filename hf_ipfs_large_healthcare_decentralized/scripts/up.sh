#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$SCRIPT_DIR/env.sh"
cd "$ROOT_DIR"

bash "$SCRIPT_DIR/generate_artifacts.sh"

# Make absolutely sure no kubo container is currently running with the
# bind mounts open; otherwise the wipe below would race with a live writer.
# This is a no-op when the network is already down.
docker compose stop -t 30 ipfs0.org1 ipfs1.org2 >/dev/null 2>&1 || true
docker compose rm -fsv ipfs0.org1 ipfs1.org2 >/dev/null 2>&1 || true

# Wipe the kubo data bind mounts unconditionally. Each `make up` is a clean
# start in this benchmark harness; preserving state across runs is not a
# supported workflow. Without this, a previous run that exited mid-shutdown
# (graceful timeout exceeded -> Docker SIGKILL) can leave fs-repo files +
# stale repo.lock on disk, which causes the next kubo start to log
# "Found IPFS fs-repo" and "lock /data/ipfs/repo.lock: someone else has
# the lock". Wiping unconditionally makes up.sh idempotent against any
# leftover state from prior runs.
rm -rf generated/ipfs/org1/data generated/ipfs/org2/data
mkdir -p generated/ipfs/org1/data generated/ipfs/org1/export \
         generated/ipfs/org2/data generated/ipfs/org2/export

if [[ ! -f config/ipfs/swarm.key ]]; then
  bash config/ipfs/generate_swarm_key.sh
fi
docker compose up -d orderer.example.com orderer2.example.com orderer3.example.com peer0.org1.example.com peer0.org2.example.com ipfs0.org1 ipfs1.org2 caliper
bash "$SCRIPT_DIR/bootstrap_ipfs.sh"

echo "[OK] Fabric base network and private IPFS containers started"
