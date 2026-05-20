#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$SCRIPT_DIR/env.sh"
cd "$ROOT_DIR"

bash "$SCRIPT_DIR/package_chaincode.sh"

PACKAGE="/workspace/chaincode/build/${CHAINCODE_LABEL}.tar.gz"
peer_exec_org1 peer lifecycle chaincode install "$PACKAGE"
peer_exec_org2 peer lifecycle chaincode install "$PACKAGE"

PACKAGE_ID=$(docker compose exec -T peer0.org1.example.com peer lifecycle chaincode calculatepackageid "$PACKAGE")
if [[ -z "$PACKAGE_ID" ]]; then
  echo "Could not calculate chaincode package ID" >&2
  exit 1
fi

{
  echo "CHAINCODE_ID=${PACKAGE_ID}"
} > .env

docker compose up -d --build healthcare-files-chaincode

peer_exec_org1 peer lifecycle chaincode approveformyorg \
  -o "$ORDERER_ADDRESS" \
  --tls \
  --cafile "$ORDERER_TLS_CA" \
  --channelID "$CHANNEL_NAME" \
  --name "$CHAINCODE_NAME" \
  --version "$CHAINCODE_VERSION" \
  --package-id "$PACKAGE_ID" \
  --sequence "$CHAINCODE_SEQUENCE"

peer_exec_org2 peer lifecycle chaincode approveformyorg \
  -o "$ORDERER_ADDRESS" \
  --tls \
  --cafile "$ORDERER_TLS_CA" \
  --channelID "$CHANNEL_NAME" \
  --name "$CHAINCODE_NAME" \
  --version "$CHAINCODE_VERSION" \
  --package-id "$PACKAGE_ID" \
  --sequence "$CHAINCODE_SEQUENCE"

peer_exec_org1 peer lifecycle chaincode commit \
  -o "$ORDERER_ADDRESS" \
  --tls \
  --cafile "$ORDERER_TLS_CA" \
  --channelID "$CHANNEL_NAME" \
  --name "$CHAINCODE_NAME" \
  --version "$CHAINCODE_VERSION" \
  --sequence "$CHAINCODE_SEQUENCE" \
  --peerAddresses peer0.org1.example.com:7051 \
  --tlsRootCertFiles "$ORG1_PEER_TLS_ROOTCERT" \
  --peerAddresses peer0.org2.example.com:9051 \
  --tlsRootCertFiles "$ORG2_PEER_TLS_ROOTCERT"

echo "[OK] deployed chaincode ${CHAINCODE_NAME} with package ID ${PACKAGE_ID}"
