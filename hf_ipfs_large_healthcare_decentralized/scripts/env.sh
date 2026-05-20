#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
export FABRIC_CFG_PATH="$ROOT_DIR/config/fabric"
export CHANNEL_NAME="${CHANNEL_NAME:-healthcarefileschannel}"
export CHAINCODE_NAME="${CHAINCODE_NAME:-healthcare-files}"
export CHAINCODE_LABEL="${CHAINCODE_LABEL:-healthcare-files_1.0}"
export CHAINCODE_SEQUENCE="${CHAINCODE_SEQUENCE:-1}"
export CHAINCODE_VERSION="${CHAINCODE_VERSION:-1.0}"
export ORDERER_ADDRESS="${ORDERER_ADDRESS:-orderer.example.com:7050}"
export ORDERER_TLS_CA="${ORDERER_TLS_CA:-/workspace/organizations/ordererOrganizations/example.com/orderers/orderer.example.com/tls/ca.crt}"
export ORG1_PEER_TLS_ROOTCERT="${ORG1_PEER_TLS_ROOTCERT:-/workspace/organizations/peerOrganizations/org1.example.com/peers/peer0.org1.example.com/tls/ca.crt}"
export ORG2_PEER_TLS_ROOTCERT="${ORG2_PEER_TLS_ROOTCERT:-/workspace/organizations/peerOrganizations/org2.example.com/peers/peer0.org2.example.com/tls/ca.crt}"

fabric_tool() {
  local tool=$1
  shift
  if command -v "$tool" >/dev/null 2>&1; then
    "$tool" "$@"
  else
    docker run --rm \
      -u "$(id -u):$(id -g)" \
      -v "$ROOT_DIR:/workspace" \
      -w /workspace \
      -e FABRIC_CFG_PATH=/workspace/config/fabric \
      "${FABRIC_TOOLS_IMAGE:-hyperledger/fabric-tools:2.5}" \
      "$tool" "$@"
  fi
}

set_org1() {
  export CORE_PEER_LOCALMSPID=Org1MSP
  export CORE_PEER_MSPCONFIGPATH=/workspace/organizations/peerOrganizations/org1.example.com/users/Admin@org1.example.com/msp
  export CORE_PEER_ADDRESS=peer0.org1.example.com:7051
  export CORE_PEER_TLS_ENABLED=true
  export CORE_PEER_TLS_ROOTCERT_FILE=/workspace/organizations/peerOrganizations/org1.example.com/peers/peer0.org1.example.com/tls/ca.crt
}

set_org2() {
  export CORE_PEER_LOCALMSPID=Org2MSP
  export CORE_PEER_MSPCONFIGPATH=/workspace/organizations/peerOrganizations/org2.example.com/users/Admin@org2.example.com/msp
  export CORE_PEER_ADDRESS=peer0.org2.example.com:9051
  export CORE_PEER_TLS_ENABLED=true
  export CORE_PEER_TLS_ROOTCERT_FILE=/workspace/organizations/peerOrganizations/org2.example.com/peers/peer0.org2.example.com/tls/ca.crt
}

peer_exec_org1() {
  docker compose exec -T \
    -e CORE_PEER_LOCALMSPID=Org1MSP \
    -e CORE_PEER_MSPCONFIGPATH=/etc/hyperledger/fabric/admin-msp \
    -e CORE_PEER_ADDRESS=peer0.org1.example.com:7051 \
    -e CORE_PEER_TLS_ENABLED=true \
    -e CORE_PEER_TLS_ROOTCERT_FILE=/etc/hyperledger/fabric/tls/ca.crt \
    peer0.org1.example.com "$@"
}

peer_exec_org2() {
  docker compose exec -T \
    -e CORE_PEER_LOCALMSPID=Org2MSP \
    -e CORE_PEER_MSPCONFIGPATH=/etc/hyperledger/fabric/admin-msp \
    -e CORE_PEER_ADDRESS=peer0.org2.example.com:9051 \
    -e CORE_PEER_TLS_ENABLED=true \
    -e CORE_PEER_TLS_ROOTCERT_FILE=/etc/hyperledger/fabric/tls/ca.crt \
    peer0.org2.example.com "$@"
}
