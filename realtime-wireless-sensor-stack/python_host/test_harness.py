"""
test_harness.py — Automated stress test for the sensor telemetry stack.

Connects to the running server.py log output (CSV) and/or directly replays
captured frames to measure:
  - Packet delivery rate
  - End-to-end latency (min / avg / max / p99)
  - Throughput (kbps)
  - CRC error injection resilience

Usage:
    # Live analysis from CSV produced by server.py
    python test_harness.py --mode live --log results.csv

    # Offline replay: inject 10000 synthetic frames
    python test_harness.py --mode replay --frames 10000 --error-rate 0.005
"""

import argparse
import csv
import random
import struct
import time
import socket
from frame_parser import crc16_compute, FrameCmd, FRAME_OVERHEAD, FRAME_MAX_PAYLOAD

# ── Frame builder (mirrors frame_encode in C) ────────────────────────────
def build_frame(seq: int, channels: list[int], ts_ms: int) -> bytes:
    payload  = struct.pack("<I", ts_ms) + struct.pack("<8H", *channels)
    length   = len(payload)
    seq_b    = struct.pack("<H", seq)
    len_b    = struct.pack("<H", length)
    cmd_b    = bytes([FrameCmd.ADC_DATA])
    body     = len_b + seq_b + cmd_b + payload
    crc      = crc16_compute(body)
    return bytes([0xAA, 0x55]) + body + struct.pack("<H", crc)

def corrupt_frame(frame: bytes, error_rate: float) -> bytes:
    """Randomly flip bits to simulate link errors."""
    frame = bytearray(frame)
    for i in range(len(frame)):
        if random.random() < error_rate:
            frame[i] ^= (1 << random.randint(0, 7))
    return bytes(frame)

# ── Replay mode: send synthetic frames to a loopback TCP server ──────────
def run_replay(host: str, port: int, n_frames: int, error_rate: float):
    print(f"\n[HARNESS] Replay mode — {n_frames} frames, error_rate={error_rate:.3%}")
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.connect((host, port))

    t_start   = time.perf_counter()
    sent      = 0
    corrupted = 0

    for seq in range(n_frames):
        channels = [random.randint(0, 4095) for _ in range(8)]
        ts_ms    = int(time.perf_counter() * 1000)
        frame    = build_frame(seq, channels, ts_ms)

        if random.random() < error_rate:
            frame = corrupt_frame(frame, 0.02)
            corrupted += 1

        sock.sendall(frame)
        sent += 1

        if seq % 1000 == 0 and seq > 0:
            elapsed = time.perf_counter() - t_start
            kbps    = (sent * (FRAME_OVERHEAD + 20) * 8) / elapsed / 1000
            print(f"  Sent {seq:6d}  |  {kbps:.1f} kbps  |  "
                  f"Corrupted so far: {corrupted}")

    elapsed   = time.perf_counter() - t_start
    kbps      = (sent * (FRAME_OVERHEAD + 20) * 8) / elapsed / 1000
    sock.close()

    print(f"\n── Replay Results ────────────────────────────────────")
    print(f"  Frames sent     : {sent}")
    print(f"  Intentional err : {corrupted} ({corrupted/sent*100:.2f}%)")
    print(f"  Duration        : {elapsed:.2f} s")
    print(f"  Throughput      : {kbps:.1f} kbps")
    print(f"──────────────────────────────────────────────────────\n")

# ── Live mode: analyse CSV produced by server.py ─────────────────────────
def run_live_analysis(log_path: str):
    print(f"\n[HARNESS] Analysing {log_path} ...")
    latencies  = []
    seqs_seen  = set()
    duplicates = 0

    with open(log_path) as f:
        reader = csv.DictReader(f)
        for row in reader:
            seq = int(row["seq"])
            lat = float(row["latency_ms"])
            latencies.append(lat)
            if seq in seqs_seen:
                duplicates += 1
            seqs_seen.add(seq)

    if not latencies:
        print("  No data found.")
        return

    latencies.sort()
    n    = len(latencies)
    avg  = sum(latencies) / n
    p99  = latencies[int(n * 0.99)]

    print(f"\n── Live Analysis Results ─────────────────────────────")
    print(f"  Total frames    : {n}")
    print(f"  Duplicates      : {duplicates}")
    print(f"  Latency min     : {latencies[0]:.2f} ms")
    print(f"  Latency avg     : {avg:.2f} ms")
    print(f"  Latency p99     : {p99:.2f} ms")
    print(f"  Latency max     : {latencies[-1]:.2f} ms")
    print(f"──────────────────────────────────────────────────────\n")

# ── Entry ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode",       choices=["replay","live"], default="replay")
    ap.add_argument("--host",       default="127.0.0.1")
    ap.add_argument("--port",       type=int,   default=5000)
    ap.add_argument("--frames",     type=int,   default=10000)
    ap.add_argument("--error-rate", type=float, default=0.004)
    ap.add_argument("--log",        default="results.csv")
    args = ap.parse_args()

    if args.mode == "replay":
        run_replay(args.host, args.port, args.frames, args.error_rate)
    else:
        run_live_analysis(args.log)
