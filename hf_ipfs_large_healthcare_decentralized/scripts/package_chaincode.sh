#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$SCRIPT_DIR/env.sh"
cd "$ROOT_DIR"

PKG_DIR=chaincode/build/package
rm -rf chaincode/build
mkdir -p "$PKG_DIR"

cat > "$PKG_DIR/metadata.json" <<JSON
{"type":"ccaas","label":"${CHAINCODE_LABEL}"}
JSON

cat > "$PKG_DIR/connection.json" <<JSON
{"address":"healthcare-files-chaincode:9999","dial_timeout":"10s","tls_required":false}
JSON

tar -C "$PKG_DIR" -czf "$PKG_DIR/code.tar.gz" connection.json
tar -C "$PKG_DIR" -czf "chaincode/build/${CHAINCODE_LABEL}.tar.gz" metadata.json code.tar.gz

echo "[OK] packaged chaincode-as-a-service package at chaincode/build/${CHAINCODE_LABEL}.tar.gz"
