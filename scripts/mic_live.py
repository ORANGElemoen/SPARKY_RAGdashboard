#!/usr/bin/env python3
"""Live, plain-words view of the microphone test program (firmware/tools/mic_test) running on Sparky.

    python scripts/mic_live.py [COM3]

Prints one line 4 times a second: NOT HEARING, or HEARING with a level bar. Close the window to stop.
Every reading is also saved, with its time, to data/test_results/mic_live.log.
"""
import re
import sys
import time

from pathlib import Path

import serial

PORT = sys.argv[1] if len(sys.argv) > 1 else "COM3"
LOG = Path(__file__).resolve().parent.parent / "data" / "test_results" / "mic_live.log"
LINE = re.compile(r"L peak\s+(\d+) avg\s+(\d+) nonzero\s+(\d+)% \| R peak\s+(\d+) avg\s+(\d+) nonzero\s+(\d+)%")


def main():
    print(f"Watching the microphone on {PORT}. Keep talking, and press one pin at a time.\n")
    while True:
        try:
            s = serial.Serial(PORT, 115200, timeout=1)
            s.dtr = s.rts = False
            break
        except serial.SerialException:
            print(f"{PORT} is busy or not there. Retrying...")
            time.sleep(2)
    log = LOG.open("a", encoding="utf-8")
    while True:
        text = s.readline().decode("utf-8", "replace")
        m = LINE.search(text)
        if not m:
            continue
        lp, la, ln, rp, ra, rn = map(int, m.groups())
        side, peak, nz = ("LEFT", lp, ln) if ln >= rn else ("RIGHT", rp, rn)
        stamp = time.strftime("%H:%M:%S")
        if "ALL ONES" in text:
            shown = f"{stamp}   NOT HEARING   (data line stuck high: SD or GND connection open)"
        elif "both slots" in text:
            shown = f"{stamp}   NOT HEARING   (garbage on both channels: a connection is half-open)"
        elif nz < 50:
            shown = f"{stamp}   NOT HEARING   (no data from the microphone)"
        else:
            shown = f"{stamp}   HEARING  ({side})   level {peak:6d}  {'#' * min(40, peak // 250)}"
        print(shown)
        log.write(f"{shown}    | {text.strip()}\n")
        log.flush()


if __name__ == "__main__":
    main()
