#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
ROOT_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd)
cd "$ROOT_DIR"

docker compose exec -T bench pg_isready -h postgres -p 5432 -U "${POSTGRES_USER:-bench}" -d "${POSTGRES_DB:-healthbench}" >/dev/null
