#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ $# -lt 2 ]]; then
    echo "Usage: $0 <record-type> <target-bytes>" >&2
    exit 2
fi

RECORD_TYPE="$1"
TARGET_BYTES="$2"
RUN_ID="manual-preload-${RECORD_TYPE}-${TARGET_BYTES}-$(date -u +%Y%m%dT%H%M%SZ)"
DETAIL="results/raw/${RUN_ID}/preload_details.csv"
SUMMARY="results/raw/${RUN_ID}/preload_summary.json"

PRELOAD_COUNT=$(python3 -c "import json; data=json.load(open('config/scenarios.json'));
print(next(int(s['preload_rows']) for s in data['scenarios'] if int(s['target_payload_bytes'])==int('${TARGET_BYTES}')))")

mkdir -p "results/raw/${RUN_ID}"

docker compose exec -T bench python3 tools/workload/harness.py \
    --operation upload \
    --mode preload \
    --record-type "${RECORD_TYPE}" \
    --target-bytes "${TARGET_BYTES}" \
    --tx-count "${PRELOAD_COUNT}" \
    --run-id "${RUN_ID}" \
    --detail-csv "${DETAIL}" \
    --summary-json "${SUMMARY}"
