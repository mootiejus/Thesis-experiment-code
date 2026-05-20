#!/usr/bin/env python3
"""Deterministic fixture generator for the centralized large-file experiment.

The PDF, DICOM, and MP4 builders match the IPFS experiment byte-for-byte under
the same `(record_type, target_bytes, index)` triple, so fixtures are directly
comparable across the centralized/decentralized large pair.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "scenarios.json"
GENERATED_METADATA = ROOT / "generated" / "scenario_metadata.json"
FIXTURES_ROOT = ROOT / "generated" / "fixtures"


def deterministic_bytes(seed: int, length: int, chunk_size: int = 1024 * 1024):
    rng = random.Random(seed)
    remaining = length
    while remaining > 0:
        size = min(chunk_size, remaining)
        yield rng.randbytes(size)
        remaining -= size


def write_padded(path: Path, prefix: bytes, target_bytes: int, seed: int) -> None:
    if len(prefix) > target_bytes:
        raise ValueError(f"prefix is larger than target size for {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        handle.write(prefix)
        for chunk in deterministic_bytes(seed, target_bytes - len(prefix)):
            handle.write(chunk)


def pdf_fixture(path: Path, target_bytes: int, seed: int) -> None:
    body = (
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >> endobj\n"
        b"4 0 obj << /Length 83 >> stream\n"
        b"BT /F1 12 Tf 72 720 Td (Synthetic healthcare lab report fixture) Tj ET\n"
        b"endstream endobj\n"
        b"xref\n0 5\n0000000000 65535 f \n"
        b"trailer << /Root 1 0 R /Size 5 >>\nstartxref\n0\n%%EOF\n"
    )
    padding_prefix = body + b"\n% deterministic-padding\n"
    write_padded(path, padding_prefix, target_bytes, seed)


def dicom_element(group: int, element: int, vr: bytes, value: bytes) -> bytes:
    if len(value) % 2 == 1:
        value += b" "
    if vr in {b"OB", b"OW", b"OF", b"SQ", b"UT", b"UN"}:
        return struct.pack("<HH2sHI", group, element, vr, 0, len(value)) + value
    return struct.pack("<HH2sH", group, element, vr, len(value)) + value


def dicom_fixture(path: Path, target_bytes: int, seed: int) -> None:
    preamble = b"\x00" * 128 + b"DICM"
    elements = [
        dicom_element(0x0002, 0x0001, b"OB", b"\x00\x01"),
        dicom_element(0x0002, 0x0010, b"UI", b"1.2.840.10008.1.2.1"),
        dicom_element(0x0008, 0x0060, b"CS", b"OT"),
        dicom_element(0x0010, 0x0010, b"PN", b"SYNTHETIC^PATIENT"),
        dicom_element(0x0010, 0x0020, b"LO", f"SYN{seed:08d}".encode("ascii")),
        dicom_element(0x0028, 0x0010, b"US", struct.pack("<H", 512)),
        dicom_element(0x0028, 0x0011, b"US", struct.pack("<H", 512)),
        dicom_element(0x0028, 0x0100, b"US", struct.pack("<H", 8)),
        dicom_element(0x0028, 0x0101, b"US", struct.pack("<H", 8)),
    ]
    header = preamble + b"".join(elements)
    pixel_tag = struct.pack("<HH2sHI", 0x7FE0, 0x0010, b"OB", 0, 0)
    if len(header) + len(pixel_tag) > target_bytes:
        raise ValueError(f"DICOM header is larger than target size for {path}")
    pixel_len = target_bytes - len(header) - len(pixel_tag)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        handle.write(header)
        handle.write(struct.pack("<HH2sHI", 0x7FE0, 0x0010, b"OB", 0, pixel_len))
        for chunk in deterministic_bytes(seed, pixel_len):
            handle.write(chunk)


def ffmpeg_mp4(path: Path, target_bytes: int, seed: int) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError(
            "ffmpeg with libx264 support is required to generate playable encounter MP4 fixtures"
        )

    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir) / "base.mp4"
        cmd = [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x180:rate=15:duration=2",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-preset",
            "veryfast",
            "-crf",
            "28",
            "-metadata",
            f"comment=synthetic-encounter-seed-{seed}",
            "-metadata",
            "creation_time=2024-01-01T00:00:00Z",
            "-movflags",
            "+faststart",
            str(tmp_path),
        ]
        proc = subprocess.run(cmd, text=True, capture_output=True, check=False)
        if proc.returncode != 0:
            detail = proc.stderr.strip() or "no stderr output"
            raise RuntimeError(f"ffmpeg failed to generate playable H.264 MP4 fixture for {path}: {detail}")
        base = tmp_path.read_bytes()

    padding_len = target_bytes - len(base)
    if padding_len < 0:
        raise ValueError(f"ffmpeg MP4 base file is larger than target size for {path}")
    # The ffmpeg base file is byte-identical for every index (the per-index
    # seed only flows into a metadata "comment" tag whose total size is the
    # same across indices). Per-index uniqueness depends entirely on the
    # seed-driven random bytes written into the trailing MP4 `free` box.
    MIN_UNIQUE_PADDING_BYTES = 1024
    with path.open("wb") as handle:
        handle.write(base)
        if padding_len > 0:
            if padding_len < 8 + MIN_UNIQUE_PADDING_BYTES:
                raise ValueError(
                    f"target size leaves only {max(0, padding_len - 8)} bytes of unique "
                    f"padding for {path}; need at least {MIN_UNIQUE_PADDING_BYTES} for "
                    f"reliable per-index uniqueness (target_bytes={target_bytes}, "
                    f"base={len(base)})"
                )
            handle.write(struct.pack(">I4s", padding_len, b"free"))
            for chunk in deterministic_bytes(seed, padding_len - 8):
                handle.write(chunk)


def is_playable_h264_mp4(path: Path) -> bool:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return False
    cmd = [
        ffprobe,
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=codec_name",
        "-of",
        "csv=p=0",
        str(path),
    ]
    try:
        proc = subprocess.run(cmd, text=True, capture_output=True, check=False, timeout=30)
    except subprocess.TimeoutExpired:
        return False
    return proc.returncode == 0 and proc.stdout.strip().lower() == "h264"


def fixture_path(record_type: str, target_bytes: int, index: int, file_ext: str) -> Path:
    return FIXTURES_ROOT / record_type / str(target_bytes) / f"{index:06d}.{file_ext}"


def fixture_seed(base_seed: int, record_type: str, target_bytes: int, index: int) -> int:
    # Identical formula to the IPFS experiment so fixture bytes are byte-exact
    # across the centralized/decentralized large pair.
    return base_seed + (target_bytes * 31) + (index * 997) + sum(ord(ch) for ch in record_type)


def generate_fixtures(config: dict[str, Any], record_type: str, target_bytes: int, count: int) -> None:
    record_cfg = config["record_types"][record_type]
    file_ext = record_cfg["file_ext"]
    base_seed = int(config["base_random_seed"])
    for index in range(1, count + 1):
        seed = fixture_seed(base_seed, record_type, target_bytes, index)
        path = fixture_path(record_type, target_bytes, index, file_ext)
        if path.exists() and path.stat().st_size == target_bytes:
            if record_type != "encounter" or is_playable_h264_mp4(path):
                continue
        if record_type == "lab":
            pdf_fixture(path, target_bytes, seed)
        elif record_type == "imaging":
            dicom_fixture(path, target_bytes, seed)
        elif record_type == "encounter":
            ffmpeg_mp4(path, target_bytes, seed)
        else:
            raise ValueError(f"Unknown record type: {record_type}")
    print(f"[OK] generated {count} {record_type} fixtures at {target_bytes} bytes")


def write_metadata(config: dict[str, Any]) -> None:
    GENERATED_METADATA.parent.mkdir(parents=True, exist_ok=True)
    workers = int(config["harness"]["workers"])
    metadata: list[dict[str, Any]] = []
    for scenario in config["scenarios"]:
        target_bytes = int(scenario["target_payload_bytes"])
        upload_tx = int(scenario["upload_transactions"])
        preload_rows = int(scenario["preload_rows"])
        # Match the IPFS experiment's overshoot margin: workers * (ceil(base/workers) + 5)
        upload_fixture_count = workers * (math.ceil(upload_tx / workers) + 5)
        preload_fixture_count = workers * (math.ceil(preload_rows / workers) + 5)
        scenario_entry: dict[str, Any] = {
            "target_payload_bytes": target_bytes,
            "preload_rows": preload_rows,
            "upload_transactions": upload_tx,
            "read_transactions": int(scenario["read_transactions"]),
            "upload_fixture_count": upload_fixture_count,
            "preload_fixture_count": preload_fixture_count,
            "record_types": {},
        }
        for record_type, record_cfg in config["record_types"].items():
            scenario_entry["record_types"][record_type] = {
                "profile": record_cfg["profile"],
                "file_ext": record_cfg["file_ext"],
            }
        metadata.append(scenario_entry)
    GENERATED_METADATA.write_text(json.dumps(metadata, indent=2), encoding="utf-8")


def main() -> None:
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    parser = argparse.ArgumentParser()
    parser.add_argument("--record-type", choices=list(config["record_types"].keys()))
    parser.add_argument(
        "--target-bytes",
        type=int,
        choices=[int(s["target_payload_bytes"]) for s in config["scenarios"]],
    )
    parser.add_argument("--count", type=int)
    parser.add_argument("--all-fixtures", action="store_true")
    args = parser.parse_args()

    write_metadata(config)

    if args.all_fixtures:
        workers = int(config["harness"]["workers"])
        for scenario in config["scenarios"]:
            target_bytes = int(scenario["target_payload_bytes"])
            base_count = max(int(scenario["upload_transactions"]), int(scenario["preload_rows"]))
            count = workers * (math.ceil(base_count / workers) + 5)
            for record_type in config["record_types"].keys():
                generate_fixtures(config, record_type, target_bytes, count)
    elif args.record_type or args.target_bytes or args.count:
        if not args.record_type or args.target_bytes is None or args.count is None:
            raise SystemExit("--record-type, --target-bytes, and --count must be provided together")
        generate_fixtures(config, args.record_type, args.target_bytes, args.count)

    print("[OK] generated scenario metadata")


if __name__ == "__main__":
    main()
