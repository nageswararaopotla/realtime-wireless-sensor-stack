"""
dashboard.py — Real-time telemetry dashboard
Tails results.csv produced by server.py and plots live:
  - ADC channel waveforms (8 channels)
  - Rolling latency trace
  - Packet delivery rate (rolling 100-frame window)

Usage:
    python dashboard.py [--log results.csv]
"""

import csv
import time
import argparse
import collections
import matplotlib.pyplot as plt
import matplotlib.animation as animation

WINDOW = 200   # samples shown on screen

# ── Data buffers ─────────────────────────────────────────────────────────
times    = collections.deque(maxlen=WINDOW)
channels = [collections.deque(maxlen=WINDOW) for _ in range(8)]
latency  = collections.deque(maxlen=WINDOW)

def tail_csv(path: str, last_pos: list):
    rows = []
    try:
        with open(path) as f:
            f.seek(last_pos[0])
            reader = csv.DictReader(f)
            for row in reader:
                rows.append(row)
            last_pos[0] = f.tell()
    except FileNotFoundError:
        pass
    return rows

def make_dashboard(log_path: str):
    fig, axes = plt.subplots(3, 1, figsize=(12, 8))
    fig.suptitle("Real-Time Sensor Telemetry Dashboard", fontsize=14, fontweight="bold")

    ax_adc, ax_lat, ax_pdr = axes
    ax_adc.set_title("ADC Channels (raw 12-bit)")
    ax_adc.set_ylim(0, 4096)
    ax_adc.set_ylabel("ADC value")

    ax_lat.set_title("End-to-End Latency")
    ax_lat.set_ylabel("ms")
    ax_lat.set_ylim(0, 50)

    ax_pdr.set_title("Packet Delivery Rate (100-frame rolling)")
    ax_pdr.set_ylabel("%")
    ax_pdr.set_ylim(95, 100.5)

    colors = plt.cm.tab10.colors
    ch_lines  = [ax_adc.plot([], [], color=colors[i], label=f"CH{i}", lw=0.8)[0]
                 for i in range(8)]
    lat_line, = ax_lat.plot([], [], color="tomato", lw=1)
    pdr_line, = ax_pdr.plot([], [], color="steelblue", lw=1)
    ax_adc.legend(loc="upper right", ncol=4, fontsize=7)

    last_pos  = [0]
    pdr_buf   = collections.deque(maxlen=100)  # 1=ok frame

    def update(_frame):
        rows = tail_csv(log_path, last_pos)
        for row in rows:
            try:
                times.append(float(row["wall_time_s"]))
                for i in range(8):
                    channels[i].append(int(row[f"ch{i}"]))
                latency.append(float(row["latency_ms"]))
                pdr_buf.append(1)
            except (KeyError, ValueError):
                pdr_buf.append(0)

        xs = list(times)
        for i, line in enumerate(ch_lines):
            line.set_data(xs, list(channels[i]))
        lat_line.set_data(xs, list(latency))

        # PDR rolling
        if len(xs) >= 2:
            pdr_vals = []
            buf = list(pdr_buf)
            for j in range(len(xs)):
                w = buf[max(0, j-99):j+1]
                pdr_vals.append(sum(w) / max(len(w), 1) * 100)
            pdr_line.set_data(xs, pdr_vals)

        for ax in axes:
            ax.relim()
            ax.autoscale_view(scaley=False)

        return ch_lines + [lat_line, pdr_line]

    ani = animation.FuncAnimation(fig, update, interval=500, blit=False)
    plt.tight_layout()
    plt.show()

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", default="results.csv")
    args = ap.parse_args()
    make_dashboard(args.log)
