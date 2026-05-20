#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$SCRIPT_DIR/env.sh"
cd "$ROOT_DIR"

docker compose down -v --remove-orphans
rm -rf organizations channel-artifacts chaincode/build generated
rm -f .env config/ipfs/swarm.key

echo "[OK] cleaned Fabric benchmark runtime artifacts"
echo "[OK] preserved benchmark results under results/"
