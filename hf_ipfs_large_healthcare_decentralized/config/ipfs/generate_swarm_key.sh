#!/usr/bin/env bash
set -euo pipefail

OUT_PATH="${1:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/swarm.key}"
KEY_HEX=$(head -c 32 /dev/urandom | od -An -v -t x1 | tr -d ' \n')

if [[ ${#KEY_HEX} -ne 64 ]]; then
  echo "[ERROR] failed to generate 32 random bytes for swarm.key" >&2
  exit 1
fi

{
  printf '/key/swarm/psk/1.0.0/\n'
  printf '/base16/\n'
  printf '%s\n' "$KEY_HEX"
} > "$OUT_PATH"

chmod 0600 "$OUT_PATH"
echo "[OK] wrote private IPFS swarm key to $OUT_PATH"
