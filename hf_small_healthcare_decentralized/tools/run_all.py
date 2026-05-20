#!/usr/bin/env python3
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

    for record_type in CONFIG["record_types"].keys():
        for scenario in CONFIG["scenarios"]:
            target_bytes = int(scenario["target_payload_bytes"])
            if target_bytes > 1048576:
                continue
            for operation in ("upload", "read"):
                subprocess.run(
                    [
                        sys.executable,
                        "tools/run_scenario.py",
                        "--record-type",
                        record_type,
                        "--target-bytes",
                        str(target_bytes),
                        "--operation",
                        operation,
                        "--repeat",
                        str(args.repeat),
                    ],
                    cwd=ROOT,
                    check=True,
                )


if __name__ == "__main__":
    main()

