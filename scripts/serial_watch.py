#!/usr/bin/env python3
"""Show Sparky's serial output live and save it, e.g. for the hardware self-test (firmware/tools/self_test).

    python scripts/serial_watch.py [COM3] [logname]      -> data/test_results/<logname>.log (default serial_watch)
Close the window to stop.
"""
import sys
import time
from pathlib import Path

import serial

PORT = sys.argv[1] if len(sys.argv) > 1 else "COM3"
LOG = Path(__file__).resolve().parent.parent / "data" / "test_results" / (
    (sys.argv[2] if len(sys.argv) > 2 else "serial_watch") + ".log")


def main():
    while True:
        try:
            s = serial.Serial(PORT, 115200, timeout=1)
            s.dtr = s.rts = False
            break
        except serial.SerialException:
            print(f"{PORT} is busy or not there. Retrying...")
            time.sleep(2)
    print(f"Watching {PORT}. Saved to {LOG}\n")
    with LOG.open("a", encoding="utf-8") as log:
        while True:
            line = s.readline().decode("utf-8", "replace").rstrip()
            if line:
                print(line)
                log.write(f"{time.strftime('%H:%M:%S')}  {line}\n")
                log.flush()


if __name__ == "__main__":
    main()
