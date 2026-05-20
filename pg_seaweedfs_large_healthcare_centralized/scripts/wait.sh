#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

POSTGRES_USER="${POSTGRES_USER:-bench}"
POSTGRES_DB="${POSTGRES_DB:-healthbench}"

echo "[wait] postgres"
for _ in $(seq 1 60); do
    if docker compose exec -T postgres pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB" >/dev/null 2>&1; then
        echo "[wait] postgres ready"
        break
    fi
    sleep 2
done

echo "[wait] seaweed-s3"
for _ in $(seq 1 60); do
    if docker compose exec -T seaweed-s3 wget -q -O - http://localhost:8333/status >/dev/null 2>&1 \
        || docker compose exec -T seaweed-s3 wget -q -O - http://localhost:8333/ >/dev/null 2>&1; then
        echo "[wait] seaweed-s3 ready"
        break
    fi
    sleep 2
done

echo "[wait] bench"
for _ in $(seq 1 30); do
    if docker compose exec -T bench python3 -c "print('ok')" >/dev/null 2>&1; then
        echo "[wait] bench ready"
        break
    fi
    sleep 2
done

echo "[OK] stack ready"
