#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$SCRIPT_DIR/env.sh"
cd "$ROOT_DIR"

mkdir -p organizations channel-artifacts

if [[ ! -d organizations/peerOrganizations ]]; then
  fabric_tool cryptogen generate --config=./config/fabric/crypto-config.yaml --output=organizations
fi

if [[ ! -f channel-artifacts/genesis.block ]]; then
  fabric_tool configtxgen -profile HealthcareGenesis -channelID system-channel -outputBlock ./channel-artifacts/genesis.block
fi

if [[ ! -f channel-artifacts/${CHANNEL_NAME}.tx ]]; then
  fabric_tool configtxgen -profile HealthcareChannel -outputCreateChannelTx "./channel-artifacts/${CHANNEL_NAME}.tx" -channelID "$CHANNEL_NAME"
fi

if [[ ! -f channel-artifacts/Org1MSPanchors.tx ]]; then
  fabric_tool configtxgen -profile HealthcareChannel -outputAnchorPeersUpdate ./channel-artifacts/Org1MSPanchors.tx -channelID "$CHANNEL_NAME" -asOrg Org1MSP
fi

if [[ ! -f channel-artifacts/Org2MSPanchors.tx ]]; then
  fabric_tool configtxgen -profile HealthcareChannel -outputAnchorPeersUpdate ./channel-artifacts/Org2MSPanchors.tx -channelID "$CHANNEL_NAME" -asOrg Org2MSP
fi

mkdir -p organizations/peerOrganizations/org1.example.com/peers/peer0.org1.example.com/admin-msp
mkdir -p organizations/peerOrganizations/org2.example.com/peers/peer0.org2.example.com/admin-msp
cp -R organizations/peerOrganizations/org1.example.com/users/Admin@org1.example.com/msp/* organizations/peerOrganizations/org1.example.com/peers/peer0.org1.example.com/admin-msp/
cp -R organizations/peerOrganizations/org2.example.com/users/Admin@org2.example.com/msp/* organizations/peerOrganizations/org2.example.com/peers/peer0.org2.example.com/admin-msp/

# cryptogen names each EC private key after its SKI hash (e.g. <hex>_sk).
# caliper-fabric 0.7.x reads private keys at the exact path declared in
# network.yaml and we want a stable filename (priv_sk) we can hardcode there.
# Copy (don't rename) so Fabric's BCCSP keystore lookup, which scans for the
# original <ski>_sk file, still works.
while IFS= read -r ks; do
  for f in "$ks"/*_sk; do
    [[ -e "$f" ]] || continue
    [[ "$(basename "$f")" == "priv_sk" ]] && continue
    cp -f "$f" "$ks/priv_sk"
  done
done < <(find organizations -type d -name keystore)

echo "[OK] generated Fabric crypto and channel artifacts"

