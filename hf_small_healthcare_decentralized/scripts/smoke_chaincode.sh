#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$SCRIPT_DIR/env.sh"
cd "$ROOT_DIR"

export SMOKE_RECORD_ID="${SMOKE_RECORD_ID:-encounter:smoke:$(date +%s)}"
export RECORD="$(python3 -c 'import json, os; print(json.dumps({"record_id": os.environ["SMOKE_RECORD_ID"], "patient_id": 1000001, "provider_id": 1, "encounter_type": "E", "department_code": "D", "admission_time": "2026-01-01T00:00:00Z", "discharge_time": "2026-01-01T00:05:00Z", "status": "C", "diagnosis_code": "I10", "triage_note": "abc", "care_plan_note": "def", "discharge_note": "ghi", "notes_primary": "jkl", "notes_secondary": "mno"}, separators=(",", ":")))')"
CREATE_ARGS=$(python3 -c 'import json, os; print(json.dumps({"Args": ["CreateEncounter", os.environ["RECORD"]]}))')
QUERY_ARGS=$(python3 -c 'import json, os; print(json.dumps({"Args": ["ReadEncounter", os.environ["SMOKE_RECORD_ID"]]}))')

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
