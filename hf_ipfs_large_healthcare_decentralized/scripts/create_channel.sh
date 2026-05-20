#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$SCRIPT_DIR/env.sh"
cd "$ROOT_DIR"

create_channel_with_retry() {
  local max_attempts="${CHANNEL_CREATE_MAX_ATTEMPTS:-30}"
  local retry_seconds="${CHANNEL_CREATE_RETRY_SECONDS:-2}"
  local attempt=1

  while (( attempt <= max_attempts )); do
    if peer_exec_org1 peer channel create \
      -o "$ORDERER_ADDRESS" \
      -c "$CHANNEL_NAME" \
      -f "/workspace/channel-artifacts/${CHANNEL_NAME}.tx" \
      --tls \
      --cafile "$ORDERER_TLS_CA" \
      --outputBlock "/workspace/channel-artifacts/${CHANNEL_NAME}.block"; then
      return 0
    fi

    echo "[WARN] channel create failed; waiting for orderer readiness (${attempt}/${max_attempts})" >&2
    sleep "$retry_seconds"
    attempt=$((attempt + 1))
  done

  echo "[ERROR] channel create failed after ${max_attempts} attempts" >&2
  return 1
}

create_channel_with_retry

peer_exec_org1 peer channel join -b "/workspace/channel-artifacts/${CHANNEL_NAME}.block"
peer_exec_org2 peer channel join -b "/workspace/channel-artifacts/${CHANNEL_NAME}.block"

peer_exec_org1 peer channel update -o "$ORDERER_ADDRESS" -c "$CHANNEL_NAME" -f /workspace/channel-artifacts/Org1MSPanchors.tx --tls --cafile "$ORDERER_TLS_CA"
peer_exec_org2 peer channel update -o "$ORDERER_ADDRESS" -c "$CHANNEL_NAME" -f /workspace/channel-artifacts/Org2MSPanchors.tx --tls --cafile "$ORDERER_TLS_CA"

echo "[OK] created and joined channel ${CHANNEL_NAME}"
