#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$SCRIPT_DIR/env.sh"
cd "$ROOT_DIR"

bash "$SCRIPT_DIR/clean.sh"
rm -rf results

echo "[OK] fully cleaned Fabric benchmark runtime artifacts and results"
