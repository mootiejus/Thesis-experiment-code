#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

if ! command -v ffmpeg >/dev/null 2>&1; then
    echo "[error] ffmpeg is required on the host to generate playable encounter MP4 fixtures" >&2
    echo "[error] install ffmpeg (https://ffmpeg.org) or run generation inside the bench container:" >&2
    echo "[error]   docker compose exec bench python3 tools/generate_assets.py --all-fixtures" >&2
    exit 1
fi

python3 tools/generate_assets.py --all-fixtures
