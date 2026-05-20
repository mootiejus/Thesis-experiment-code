#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose exec -T bench python3 tools/reset_state.py "${1:-all}"
