#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path
from statistics import mean, median

PROCESSED_RE = re.compile(r'number of transactions actually processed:\s+(\d+)(?:/(\d+))?')
FAILED_RE = re.compile(r'number of failed transactions:\s+(\d+)')
LAT_AVG_RE = re.compile(r'latency average =\s+([0-9.]+) ms')
TPS_RE = re.compile(r'tps =\s+([0-9.]+)')


def parse_summary(text: str) -> dict:
    processed_m = PROCESSED_RE.search(text)
    failed_m = FAILED_RE.search(text)
    avg_m = LAT_AVG_RE.search(text)
    tps_m = TPS_RE.search(text)
    if not processed_m or not failed_m or not avg_m or not tps_m:
        raise ValueError('Could not parse pgbench summary output')
    processed = int(processed_m.group(1))
    intended = int(processed_m.group(2)) if processed_m.group(2) is not None else processed
    failed = int(failed_m.group(1))
    avg_ms = float(avg_m.group(1))
    tps = float(tps_m.group(1))
    attempted = max(intended, processed + failed)
    success_rate = processed / attempted if attempted else 0.0
    return {
        'attempted_transactions': attempted,
        'processed_transactions': processed,
        'failed_transactions': failed,
        'success_rate': success_rate,
        'throughput_ops_per_sec': tps,
        'latency_avg_ms_summary': avg_ms,
    }


def parse_logs(log_prefix: Path) -> dict:
    log_files = sorted(log_prefix.parent.glob(log_prefix.name + '*'))
    if not log_files:
        raise FileNotFoundError(f'No pgbench log files found for prefix: {log_prefix}')
    latencies_ms = []
    for file_path in log_files:
        for line in file_path.read_text(encoding='utf-8').splitlines():
            parts = line.split()
            if len(parts) < 3:
                continue
            time_field = parts[2]
            if not time_field.isdigit():
                continue
            latencies_ms.append(int(time_field) / 1000.0)
    if not latencies_ms:
        raise ValueError('No successful transaction latencies found in log files')
    return {
        'latency_min_ms': min(latencies_ms),
        'latency_max_ms': max(latencies_ms),
        'latency_median_ms': median(latencies_ms),
        'latency_avg_ms': mean(latencies_ms),
        'latency_samples': len(latencies_ms),
    }


def write_csv(csv_path: Path, metrics: dict) -> None:
    write_header = not csv_path.exists()
    fieldnames = list(metrics.keys())
    with csv_path.open('a', newline='', encoding='utf-8') as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        if write_header:
            writer.writeheader()
        writer.writerow(metrics)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--summary-file', required=True)
    parser.add_argument('--log-prefix', required=True)
    parser.add_argument('--record-type', required=True)
    parser.add_argument('--target-bytes', required=True, type=int)
    parser.add_argument('--operation', required=True, choices=['upload', 'read'])
    parser.add_argument('--run-id', required=True)
    parser.add_argument('--output-json', required=True)
    parser.add_argument('--output-csv', required=True)
    args = parser.parse_args()

    summary_text = Path(args.summary_file).read_text(encoding='utf-8')
    summary_metrics = parse_summary(summary_text)
    log_metrics = parse_logs(Path(args.log_prefix))
    metrics = {
        'run_id': args.run_id,
        'record_type': args.record_type,
        'target_payload_bytes': args.target_bytes,
        'operation': args.operation,
        'attempted_transactions': summary_metrics['attempted_transactions'],
        'processed_transactions': summary_metrics['processed_transactions'],
        'failed_transactions': summary_metrics['failed_transactions'],
        'success_rate': summary_metrics['success_rate'],
        'throughput_ops_per_sec': summary_metrics['throughput_ops_per_sec'],
        'latency_min_ms': log_metrics['latency_min_ms'],
        'latency_max_ms': log_metrics['latency_max_ms'],
        'latency_median_ms': log_metrics['latency_median_ms'],
        'latency_avg_ms': summary_metrics['latency_avg_ms_summary'],
        'latency_avg_ms_log': log_metrics['latency_avg_ms'],
        'latency_samples': log_metrics['latency_samples'],
    }
    output_json = Path(args.output_json)
    output_json.write_text(json.dumps(metrics, indent=2), encoding='utf-8')
    write_csv(Path(args.output_csv), metrics)
    print(json.dumps(metrics, indent=2))


if __name__ == '__main__':
    main()
