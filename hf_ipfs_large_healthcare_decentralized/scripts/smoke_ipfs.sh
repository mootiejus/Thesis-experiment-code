#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$SCRIPT_DIR/env.sh"
cd "$ROOT_DIR"

bash "$SCRIPT_DIR/bootstrap_ipfs.sh"

BOOT0=$(docker compose exec -T ipfs0.org1 ipfs bootstrap list | wc -l | tr -d ' ')
BOOT1=$(docker compose exec -T ipfs1.org2 ipfs bootstrap list | wc -l | tr -d ' ')
# Each kubo node must know about at least one bootstrap peer (the other org's
# node added during peering). Allow more in case the methodology grows beyond
# two nodes; only flag when the list is empty, which means peering failed.
if (( BOOT0 < 1 )) || (( BOOT1 < 1 )); then
  echo "[ERROR] expected at least one private bootstrap peer per IPFS node (got ipfs0=${BOOT0}, ipfs1=${BOOT1})" >&2
  exit 1
fi

printf "ipfs-large-smoke\n" > generated/ipfs/org1/export/smoke.txt
CID=$(docker compose exec -T ipfs0.org1 ipfs add --cid-version=1 --chunker=size-262144 --pin=true -q /export/smoke.txt | tail -n 1 | tr -d '\r')
OUT=$(docker compose exec -T ipfs1.org2 ipfs cat "$CID" | tr -d '\r')
if [[ "$OUT" != "ipfs-large-smoke" ]]; then
  echo "[ERROR] Org2 IPFS cat did not retrieve Org1 content" >&2
  exit 1
fi

echo "[OK] private IPFS smoke test passed for CID ${CID}"
