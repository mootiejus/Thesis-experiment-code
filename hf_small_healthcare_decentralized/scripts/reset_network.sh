#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$SCRIPT_DIR/env.sh"
cd "$ROOT_DIR"

docker compose down -v --remove-orphans
rm -rf organizations channel-artifacts chaincode/build .env
bash "$SCRIPT_DIR/up.sh"
bash "$SCRIPT_DIR/create_channel.sh"
bash "$SCRIPT_DIR/deploy_chaincode.sh"

echo "[OK] reset Fabric network, channel, and chaincode"

