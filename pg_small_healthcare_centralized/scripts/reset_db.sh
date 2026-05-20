#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
ROOT_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd)
cd "$ROOT_DIR"

docker compose exec -T bench psql -v ON_ERROR_STOP=1 <<'SQL'
TRUNCATE TABLE hc_bench.encounter_metadata RESTART IDENTITY;
TRUNCATE TABLE hc_bench.lab_result_metadata RESTART IDENTITY;
TRUNCATE TABLE hc_bench.imaging_study_header RESTART IDENTITY;
SQL
