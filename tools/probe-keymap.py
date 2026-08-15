#!/usr/bin/env python3
"""Probe the 0xC5 row map. Prints a REGIONS table if the map is stable."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib import spectrum  # noqa: E402


def read_row(device, row):
    device.set_feature(spectrum.request(spectrum.OP_KEY_PAGE, bytes([row])))
    time.sleep(0.15)
    return device.get_feature()


def parse_row(response):
    out = []
    off = 6
    for _ in range(20):
        code = response[off + 1] | (response[off + 2] << 8)
        if code:
            out.append(code)
        off += 3
    return out


def main():
    with spectrum.HidIo() as io:
        device = spectrum.Device(io)
        dims = device.query(spectrum.OP_KEY_COUNT, bytes([0x07]))
        rows, cols = dims[5], dims[6]
        print(f"matrix: {rows} rows x {cols} cols")
        stable = {}
        for row in range(rows):
            first = parse_row(read_row(device, row))
            second = parse_row(read_row(device, row))
            agrees = first == second
            print(f"row {row}: {len(first):>2} keys  stable={agrees}  "
                  + " ".join(f"{c:04x}" for c in first))
            if agrees:
                stable[row] = first
        print(f"\nstable rows: {sorted(stable)} of {rows}")
        if len(stable) == rows:
            print("RESULT: reliable map — use row-based regions")
        else:
            print("RESULT: unreliable — use the keycode-band fallback")


if __name__ == "__main__":
    main()
