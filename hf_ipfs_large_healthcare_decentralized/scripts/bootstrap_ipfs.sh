#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$SCRIPT_DIR/env.sh"
cd "$ROOT_DIR"

wait_for_ipfs() {
  local service=$1
  local max_attempts="${IPFS_READY_MAX_ATTEMPTS:-60}"
  local retry_seconds="${IPFS_READY_RETRY_SECONDS:-2}"
  local attempt=1

  # `ipfs swarm peers` requires the daemon to be running ("online mode"),
  # so it fails if the daemon process is dead -- e.g. exited mid-start with
  # `lock /data/ipfs/repo.lock: someone else has the lock`. Using `ipfs id`
  # here was incorrect: kubo's CLI falls back to reading the local config
  # when no daemon is reachable, so `ipfs id` would succeed even on a
  # crashed container, letting bootstrap proceed to `swarm connect` which
  # then errors with "this action must be run in online mode".
  while (( attempt <= max_attempts )); do
    if docker compose exec -T "$service" ipfs swarm peers >/dev/null 2>&1; then
      return 0
    fi
    echo "[WARN] waiting for ${service} IPFS daemon (${attempt}/${max_attempts})" >&2
    sleep "$retry_seconds"
    attempt=$((attempt + 1))
  done

  echo "[ERROR] ${service} IPFS daemon did not become ready" >&2
  return 1
}

ipfs_exec() {
  local service=$1
  shift
  docker compose exec -T "$service" ipfs "$@"
}

# All gater-affecting config (Bootstrap, AutoConf.Enabled, Swarm.AddrFilters,
# GCPeriod, Addresses.{API,Gateway}) is applied by /container-init.d/01-private-swarm.sh
# (config/ipfs/init.sh) on every kubo container start, before `ipfs daemon` is
# exec'd. The daemon therefore comes up with the correct gater on the first
# start, so no host-side rewrite + restart is needed here. Avoiding that
# mid-bootstrap restart eliminates the repo.lock race that occurred on
# Docker Desktop / WSL2 bind mounts when the new daemon process raced the
# previous one's flock release on /data/ipfs/repo.lock.
wait_for_ipfs ipfs0.org1
wait_for_ipfs ipfs1.org2

IPFS0_ID=$(ipfs_exec ipfs0.org1 id -f="<id>")
IPFS1_ID=$(ipfs_exec ipfs1.org2 id -f="<id>")
IPFS0_ADDR="/dns4/ipfs0.org1/tcp/4001/p2p/${IPFS0_ID}"
IPFS1_ADDR="/dns4/ipfs1.org2/tcp/4001/p2p/${IPFS1_ID}"
IPFS0_PEERING_ADDR="/dns4/ipfs0.org1/tcp/4001"
IPFS1_PEERING_ADDR="/dns4/ipfs1.org2/tcp/4001"

ipfs_exec ipfs0.org1 bootstrap add "$IPFS1_ADDR" >/dev/null
ipfs_exec ipfs1.org2 bootstrap add "$IPFS0_ADDR" >/dev/null

ipfs_exec ipfs0.org1 config --json Peering.Peers "[{\"ID\":\"${IPFS1_ID}\",\"Addrs\":[\"${IPFS1_PEERING_ADDR}\"]}]" >/dev/null
ipfs_exec ipfs1.org2 config --json Peering.Peers "[{\"ID\":\"${IPFS0_ID}\",\"Addrs\":[\"${IPFS0_PEERING_ADDR}\"]}]" >/dev/null

ipfs_exec ipfs0.org1 swarm connect "$IPFS1_ADDR" >/dev/null
ipfs_exec ipfs1.org2 swarm connect "$IPFS0_ADDR" >/dev/null

echo "[OK] configured private IPFS bootstrap and peering"
