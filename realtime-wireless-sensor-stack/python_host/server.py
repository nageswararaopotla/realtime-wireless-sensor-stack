"""
server.py — Python telemetry host
Receives raw frames over TCP, verifies CRC-16, decodes ADC payload,
logs to CSV, and publishes to dashboard queue.

Usage:
    python server.py [--port 5000] [--log results.csv]
"""

import asyncio
import struct
import csv
import time
import argparse
from frame_parser import FrameParser, FrameCmd, ParseResult

HOST = "0.0.0.0"
PORT = 5000

# ── Statistics ─────────────────────────────────────────────────────────
stats = {
    "rx_total":     0,
    "rx_ok":        0,
    "rx_crc_err":   0,
    "rx_len_err":   0,
    "latency_ms":   [],
    "start_time":   time.time(),
}

# ── CSV logger ──────────────────────────────────────────────────────────
csv_file   = None
csv_writer = None

def init_csv(path: str):
    global csv_file, csv_writer
    csv_file   = open(path, "w", newline="")
    csv_writer = csv.writer(csv_file)
    csv_writer.writerow(["wall_time_s", "seq", "stm32_ts_ms",
                          "host_rx_ms", "latency_ms",
                          *[f"ch{i}" for i in range(8)]])

def log_row(seq, stm32_ts_ms, host_rx_ms, latency_ms, channels):
    if csv_writer:
        csv_writer.writerow([
            f"{time.time() - stats['start_time']:.3f}",
            seq, stm32_ts_ms, host_rx_ms, f"{latency_ms:.2f}",
            *channels
        ])
        csv_file.flush()

# ── Frame decode ────────────────────────────────────────────────────────
def decode_adc_payload(data: bytes):
    """Unpack: uint32 timestamp_ms + uint16[8] channels"""
    if len(data) < 4 + 16:
        return None, None
    ts_ms    = struct.unpack_from("<I", data, 0)[0]
    channels = list(struct.unpack_from("<8H", data, 4))
    return ts_ms, channels

# ── Connection handler ──────────────────────────────────────────────────
async def handle_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    addr = writer.get_extra_info("peername")
    print(f"[SERVER] ESP32 connected from {addr}")

    parser = FrameParser()

    try:
        while True:
            chunk = await reader.read(256)
            if not chunk:
                break

            host_rx_ms = time.monotonic() * 1000

            for byte in chunk:
                result, frame = parser.feed(byte)
                stats["rx_total"] += 1

                if result == ParseResult.COMPLETE:
                    stats["rx_ok"] += 1

                    if frame.cmd == FrameCmd.ADC_DATA:
                        stm32_ts_ms, channels = decode_adc_payload(bytes(frame.data))
                        if channels:
                            latency_ms = host_rx_ms - stm32_ts_ms  # rough
                            stats["latency_ms"].append(latency_ms)
                            log_row(frame.seq, stm32_ts_ms, host_rx_ms,
                                    latency_ms, channels)
                            print(f"  SEQ={frame.seq:5d}  TS={stm32_ts_ms}ms  "
                                  f"CH0={channels[0]:4d}  lat={latency_ms:.1f}ms")

                elif result == ParseResult.ERROR_CRC:
                    stats["rx_crc_err"] += 1
                    print(f"[WARN] CRC error (total: {stats['rx_crc_err']})")

                elif result == ParseResult.ERROR_LEN:
                    stats["rx_len_err"] += 1

    except asyncio.CancelledError:
        pass
    finally:
        writer.close()
        print(f"[SERVER] {addr} disconnected")
        _print_stats()

def _print_stats():
    lats = stats["latency_ms"]
    print("\n── Session Statistics ────────────────────────────────")
    print(f"  Total bytes fed : {stats['rx_total']}")
    print(f"  Frames OK       : {stats['rx_ok']}")
    print(f"  CRC errors      : {stats['rx_crc_err']}")
    if lats:
        print(f"  Latency min/avg/max : "
              f"{min(lats):.1f} / {sum(lats)/len(lats):.1f} / {max(lats):.1f} ms")
    delivery = stats["rx_ok"] / max(stats["rx_ok"] + stats["rx_crc_err"], 1) * 100
    print(f"  Packet delivery : {delivery:.2f}%")
    print("──────────────────────────────────────────────────────\n")

# ── Entry ───────────────────────────────────────────────────────────────
async def main(port, log_path):
    if log_path:
        init_csv(log_path)

    server = await asyncio.start_server(handle_client, HOST, port)
    print(f"[SERVER] Listening on {HOST}:{port}")
    async with server:
        await server.serve_forever()

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--log",  default="results.csv")
    args = ap.parse_args()
    asyncio.run(main(args.port, args.log))
