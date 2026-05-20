#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$SCRIPT_DIR/env.sh"
cd "$ROOT_DIR"

# Pass -v so kubo data volumes are removed too. Without it, a daemon that
# initialised with the kubo `server` profile retains its filter list from a
# previous run, and our private-swarm config writes (Swarm.AddrFilters,
# AutoConf.Enabled) will not actually take effect on the next start because
# they only apply at daemon initialisation time.
docker compose down -v --remove-orphans

# The kubo `/data/ipfs` directory is a bind mount onto the host (see
# docker-compose.yml). `docker compose down -v` only removes named volumes,
# so the host bind-mount survives. If the kubo daemon previously crashed or
# was killed without releasing its lock, `/data/ipfs/repo.lock` stays on
# disk and the next `make up` fails with
#   Error: lock /data/ipfs/repo.lock: someone else has the lock
# Wipe the kubo data and export directories here so the next `make up`
# starts from a clean repo on every node. (Export holds smoke-test fixtures
# only; nothing measurement-critical lives there.)
rm -rf generated/ipfs/org1/data generated/ipfs/org1/export \
       generated/ipfs/org2/data generated/ipfs/org2/export

echo "[OK] stopped containers and wiped IPFS bind mounts"

