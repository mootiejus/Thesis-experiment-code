#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$SCRIPT_DIR/env.sh"
cd "$ROOT_DIR"

docker run --rm \
  -u "$(id -u):$(id -g)" \
  -v "$ROOT_DIR/chaincode/go:/src" \
  -w /src \
  -e GOCACHE=/src/.cache/go-build \
  -e GOMODCACHE=/src/.cache/go-mod \
  golang:1.25-bookworm \
  go mod tidy

test -s chaincode/go/go.sum
chmod -R u+w chaincode/go/.cache 2>/dev/null || true
rm -rf chaincode/go/.cache
echo "[OK] generated chaincode/go/go.sum"
