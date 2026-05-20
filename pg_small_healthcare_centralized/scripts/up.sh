#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
ROOT_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd)
cd "$ROOT_DIR"

if [[ -f .env ]]; then
  export $(grep -v '^#' .env | xargs -r)
fi

docker compose up -d postgres bench
