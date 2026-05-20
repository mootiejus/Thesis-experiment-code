#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$SCRIPT_DIR/env.sh"
cd "$ROOT_DIR"

export SMOKE_RECORD_ID="${SMOKE_RECORD_ID:-encounter:smoke:$(date +%s)}"
export SMOKE_CID="${SMOKE_CID:-bafybeigdyrzt5sfp7udm7hu76mid7a4n6fh26yxhn6qxk5qzq2qll5w5oe}"
export SMOKE_SHA="${SMOKE_SHA:-0000000000000000000000000000000000000000000000000000000000000000}"
CREATE_ARGS=$(python3 -c 'import json, os; print(json.dumps({"Args": ["PutFileRecord", os.environ["SMOKE_RECORD_ID"], "encounter", os.environ["SMOKE_CID"], os.environ["SMOKE_SHA"], "1048576"]}))')
QUERY_ARGS=$(python3 -c 'import json, os; print(json.dumps({"Args": ["GetFileRecord", os.environ["SMOKE_RECORD_ID"]]}))')

peer_exec_org1 peer chaincode invoke \
  -o "$ORDERER_ADDRESS" \
  --tls \
  --cafile "$ORDERER_TLS_CA" \
  -C "$CHANNEL_NAME" \
  -n "$CHAINCODE_NAME" \
  --peerAddresses peer0.org1.example.com:7051 \
  --tlsRootCertFiles "$ORG1_PEER_TLS_ROOTCERT" \
  --peerAddresses peer0.org2.example.com:9051 \
  --tlsRootCertFiles "$ORG2_PEER_TLS_ROOTCERT" \
  --waitForEvent \
  --waitForEventTimeout 30s \
  -c "$CREATE_ARGS"
peer_exec_org1 peer chaincode query -C "$CHANNEL_NAME" -n "$CHAINCODE_NAME" -c "$QUERY_ARGS"
