#!/usr/bin/env python3
"""Run the full (record_type × target_bytes × operation) matrix."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "config" / "scenarios.json").read_text(encoding="utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeat", type=int, default=1)
    args = parser.parse_args()

    record_types = list(CONFIG["record_types"].keys())
    targets = [int(s["target_payload_bytes"]) for s in CONFIG["scenarios"]]
    operations = ["upload", "read"]

    failed: list[str] = []
    for record_type in record_types:
        for target_bytes in targets:
            for operation in operations:
                cmd = [
                    sys.executable, "tools/run_scenario.py",
                    "--record-type", record_type,
                    "--target-bytes", str(target_bytes),
                    "--operation", operation,
                    "--repeat", str(args.repeat),
                ]
                proc = subprocess.run(cmd, cwd=ROOT)
                if proc.returncode != 0:
                    label = f"{operation}_{record_type}_{target_bytes}"
                    failed.append(label)
                    print(f"[WARN] scenario {label} returned {proc.returncode}; continuing", file=sys.stderr)

    if failed:
        print(f"[FAIL] {len(failed)} scenarios failed:", file=sys.stderr)
        for label in failed:
            print(f"  - {label}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
