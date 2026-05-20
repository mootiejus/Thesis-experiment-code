#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$SCRIPT_DIR/env.sh"
cd "$ROOT_DIR"

# Use a longer grace period so kubo has time to flush pinned data and release
# its repo.lock cleanly. Docker's default 10-second timeout has been observed
# to SIGKILL kubo mid-shutdown on this host, leaving the bind-mounted host
# directory in an inconsistent state that the next start cannot recover.
docker compose down -v --remove-orphans --timeout 30
# Wipe the kubo data bind mounts -- they are host directories, not named
# volumes, so `docker compose down -v` does not touch them. Each measurement
# round expects a fresh repo so init.sh re-applies the private-swarm config.
# up.sh also re-wipes these unconditionally as a belt-and-braces guard
# against the bind-mount-vs-shutdown race in WSL2.
rm -rf organizations channel-artifacts chaincode/build .env \
       generated/ipfs/org1/data generated/ipfs/org2/data
bash config/ipfs/generate_swarm_key.sh
bash "$SCRIPT_DIR/up.sh"
bash "$SCRIPT_DIR/create_channel.sh"
bash "$SCRIPT_DIR/deploy_chaincode.sh"

echo "[OK] reset Fabric network, private IPFS swarm, channel, and chaincode"
