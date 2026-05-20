#!/usr/bin/env bash
set -euo pipefail
if [[ $# -ne 2 ]]; then
  echo "Usage: $0 <encounter|lab|imaging> <target-bytes>" >&2
  exit 1
fi
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
ROOT_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd)
cd "$ROOT_DIR"

TYPE=$1
TARGET_BYTES=$2
FIXTURE="/workspace/generated/fixtures/${TYPE}_${TARGET_BYTES}.sql"

docker compose exec -T bench psql -v ON_ERROR_STOP=1 -f "$FIXTURE"
