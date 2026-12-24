#!/usr/bin/env python3
"""Headless CLI for Linfo sensors — no GUI, no root.

Usage:
    python3 cli.py              # one snapshot, human-readable table
    python3 cli.py --json       # one snapshot as JSON
    python3 cli.py --watch 1    # refresh every N seconds (Ctrl-C to stop)
    python3 cli.py --samples 10 # poll 10 times, then print min/max/avg
"""

import argparse
import json
import sys
import time

from sensors import Sensor


def _fmt(value):
    if isinstance(value, float):
        return f"{value:.1f}" if value % 1 else f"{value:.0f}"
    return str(value)


def print_snapshot(sensor):
    print(f"CPU: {sensor.component_names.get('CPU', 'Unknown')}")
    print(f"GPU: {sensor.component_names.get('GPU', 'Unknown')}")
    print("-" * 48)
    for key, (value, unit) in sensor.snapshot().items():
        print(f"{key:<28} {_fmt(value):>10} {unit}")


def print_summary(sensor):
    print(f"CPU: {sensor.component_names.get('CPU', 'Unknown')}")
    print(f"GPU: {sensor.component_names.get('GPU', 'Unknown')}")
    print(f"{'Metric':<28} {'Min':>9} {'Max':>9} {'Avg':>9} {'Current':>9}")
    print("-" * 68)
    for key, s in sensor.summary().items():
        print(
            f"{key:<28} {_fmt(s['min']):>9} {_fmt(s['max']):>9} "
            f"{_fmt(s['avg']):>9} {_fmt(s['current']):>9} {s['unit']}"
        )


def main(argv=None):
    parser = argparse.ArgumentParser(description="Linfo sensor CLI (no GUI)")
    parser.add_argument("--json", action="store_true", help="output JSON")
    parser.add_argument("--watch", type=float, metavar="SECONDS",
                        help="refresh continuously every SECONDS")
    parser.add_argument("--samples", type=int, metavar="N",
                        help="poll N times (1s apart), then print min/max/avg summary")
    args = parser.parse_args(argv)

    sensor = Sensor()

    try:
        if args.watch:
            while True:
                sensor.update_all()
                if args.json:
                    print(json.dumps(
                        {k: v for k, (v, _u) in sensor.snapshot().items()}))
                else:
                    print("\033[2J\033[H", end="")  # clear screen
                    print_snapshot(sensor)
                sys.stdout.flush()
                time.sleep(args.watch)
        elif args.samples:
            for i in range(args.samples):
                sensor.update_all()
                if i < args.samples - 1:
                    time.sleep(1)
            if args.json:
                print(json.dumps(sensor.summary(), indent=2))
            else:
                print_summary(sensor)
        else:
            # Two polls a beat apart so cpu_percent has a real interval.
            sensor.update_all()
            time.sleep(0.5)
            sensor.update_all()
            if args.json:
                print(json.dumps(
                    {k: v for k, (v, _u) in sensor.snapshot().items()},
                    indent=2))
            else:
                print_snapshot(sensor)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
