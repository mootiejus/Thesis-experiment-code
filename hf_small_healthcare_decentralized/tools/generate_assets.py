#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "scenarios.json"
GENERATED_CALIPER = ROOT / "generated" / "caliper"
GENERATED_METADATA = ROOT / "generated" / "scenario_metadata.json"

MAX_FABRIC_BYTES = 1048576


def scenario_suffix(target_bytes: int) -> str:
    return str(target_bytes)


def benchmark_yaml(config: dict[str, Any], record_type: str, scenario: dict[str, Any], operation: str) -> str:
    fabric_cfg = config["fabric"]
    record_cfg = config["record_types"][record_type]
    target_bytes = int(scenario["target_payload_bytes"])
    tx_count = int(scenario["upload_transactions"] if operation == "upload" else scenario["read_transactions"])
    preload_rows = int(scenario["preload_rows"])
    workload = "upload.js" if operation == "upload" else "read.js"
    key_prefix = f"{operation}-{record_type}-{target_bytes}"
    return f"""test:
  name: healthcare-{operation}-{record_type}-{target_bytes}
  description: Fabric {operation} benchmark for {record_type} at {target_bytes} bytes
  workers:
    number: {int(fabric_cfg["caliper_workers"])}
  rounds:
    - label: {operation}_{record_type}_{target_bytes}
      txNumber: {tx_count}
      rateControl:
        type: fixed-load
        opts:
          transactionLoad: {int(fabric_cfg["transaction_load"])}
      workload:
        module: caliper/workloads/{workload}
        arguments:
          recordType: {record_type}
          targetBytes: {target_bytes}
          preloadRows: {preload_rows}
          contractId: {fabric_cfg["chaincode"]}
          invokerIdentity: User1
          invokerMspId: Org1MSP
          requestTimeoutSeconds: {int(fabric_cfg["request_timeout_seconds"])}
          createFunction: {record_cfg["create_function"]}
          readFunction: {record_cfg["read_function"]}
          keyPrefix: {key_prefix}
          latencyLogPath: results/raw/runtime/{operation}_{record_type}_{target_bytes}_latencies.csv
"""


def main() -> None:
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    GENERATED_CALIPER.mkdir(parents=True, exist_ok=True)
    for old_file in GENERATED_CALIPER.glob("*.yaml"):
        old_file.unlink()

    metadata: list[dict[str, Any]] = []
    for scenario in config["scenarios"]:
        target_bytes = int(scenario["target_payload_bytes"])
        if target_bytes > MAX_FABRIC_BYTES:
            continue
        scenario_entry: dict[str, Any] = {
            "target_payload_bytes": target_bytes,
            "preload_rows": int(scenario["preload_rows"]),
            "upload_transactions": int(scenario["upload_transactions"]),
            "read_transactions": int(scenario["read_transactions"]),
            "record_types": {},
        }
        suffix = scenario_suffix(target_bytes)
        for record_type, record_cfg in config["record_types"].items():
            files = {}
            for operation in ("upload", "read"):
                path = GENERATED_CALIPER / f"{operation}_{record_type}_{suffix}.yaml"
                path.write_text(benchmark_yaml(config, record_type, scenario, operation), encoding="utf-8")
                files[f"{operation}_benchmark"] = str(path.relative_to(ROOT)).replace("\\", "/")
            scenario_entry["record_types"][record_type] = {
                "profile": record_cfg["profile"],
                "create_function": record_cfg["create_function"],
                "read_function": record_cfg["read_function"],
                "files": files,
            }
        metadata.append(scenario_entry)

    GENERATED_METADATA.parent.mkdir(parents=True, exist_ok=True)
    GENERATED_METADATA.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print("[OK] generated Caliper benchmark configs and scenario metadata")


if __name__ == "__main__":
    main()
