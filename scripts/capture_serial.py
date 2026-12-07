#!/usr/bin/env python3
"""
Record Sparky's serial log during a test session on the board, then summarise each question.

The firmware prints, after every answer (firmware/sparky/ask.cpp):
  [ask] heard: "..."
  [ask] played N sentences, S s of speech, K stalls (M ms), Wi-Fi R dBm
  [ask] first word of the answer L s after letting go; a/b sentences, x/y bytes: COMPLETE | CUT OFF
  [ask] memory free F, lowest ever G bytes

From these it reports REQ-N-01 (median time from button release to the first word), REQ-F-02 (answers
received complete), stalls during playback, Wi-Fi signal and the lowest free memory (C4).

    python scripts/capture_serial.py [--port COM3] [--name session1]    # Ctrl+C to stop and summarise
    python scripts/capture_serial.py --summarise data/test_results/serial_session1.log
"""
import argparse
import re
import statistics
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "test_results"

HEARD = re.compile(r'\[ask\] heard: "?(.*?)"?$')
PLAYED = re.compile(r"\[ask\] played (\d+) sentences, ([\d.]+) s of speech, (\d+) stalls \((\d+) ms\), Wi-Fi (-?\d+) dBm")
FIRST = re.compile(r"\[ask\] first word of the answer (-?[\d.]+) s after letting go; (\d+)/(\d+) sentences, "
                   r"(\d+)/(\d+) bytes: (COMPLETE|CUT OFF)")
MEMORY = re.compile(r"\[ask\] memory free (\d+), lowest ever (\d+) bytes")


def summarise(lines):
    qs, cur = [], {}
    for line in lines:
        text = line.split("] ", 1)[1] if line.startswith("[20") else line   # drop our timestamp
        if m := HEARD.search(text):
            cur = {"heard": m.group(1)}
        elif m := PLAYED.search(text):
            cur.update(sentences=int(m.group(1)), speech_s=float(m.group(2)), stalls=int(m.group(3)),
                       stall_ms=int(m.group(4)), rssi=int(m.group(5)))
        elif m := FIRST.search(text):
            cur.update(latency_s=float(m.group(1)), complete=m.group(6) == "COMPLETE",
                       frames=f"{m.group(2)}/{m.group(3)}", bytes=f"{m.group(4)}/{m.group(5)}")
        elif m := MEMORY.search(text):
            cur.update(free=int(m.group(1)), lowest=int(m.group(2)))
            qs.append(cur)
            cur = {}
    for i, q in enumerate(qs, 1):
        print(f"Q{i:02d} {q.get('latency_s', '?'):>5} s  {q.get('frames', '?'):>5} sentences  "
              f"{'complete' if q.get('complete') else 'CUT OFF':8}  stalls {q.get('stalls', '?')}  "
              f"{q.get('rssi', '?')} dBm  {q.get('heard', '')[:60]}")
    lat = [q["latency_s"] for q in qs if q.get("latency_s", -1) >= 0]
    if lat:
        print(f"\n{len(qs)} answers. Response time (release to first word): median {statistics.median(lat):.1f} s, "
              f"fastest {min(lat):.1f} s, slowest {max(lat):.1f} s  (REQ-N-01: median <= 5.0 s)")
        done = sum(bool(q.get("complete")) for q in qs)
        print(f"Complete answers: {done} of {len(qs)} = {100 * done / len(qs):.0f}%  (REQ-F-02: >= 95%)")
        print(f"Answers with a playback stall: {sum(q.get('stalls', 0) > 0 for q in qs)}; "
              f"Wi-Fi {min(q.get('rssi', 0) for q in qs)} to {max(q.get('rssi', 0) for q in qs)} dBm; "
              f"lowest free memory {min(q.get('lowest', 0) for q in qs)} bytes")
    return qs


def capture(port, name, path=None):
    import time
    import serial
    OUT.mkdir(parents=True, exist_ok=True)
    path = Path(path) if path else OUT / f"serial_{name}_{datetime.now():%Y%m%d_%H%M}.log"
    lines = []
    print(f"Recording {port} to {path}. Ask your questions on the board; press Ctrl+C when done.", flush=True)

    def note(f, text):
        line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] " + text
        lines.append(line)
        f.write(line + "\n")
        f.flush()
        if "[ask]" in line or "#" in text[:2]:
            print(line, flush=True)

    with open(path, "a", encoding="utf-8") as f:
        try:
            while True:
                try:                                   # the USB link can drop (board reset, re-plug)
                    s = serial.Serial()                # set the lines before opening, or opening
                    s.port, s.baudrate, s.timeout = port, 115200, 1
                    s.dtr, s.rts = False, False        # the port pulses EN and restarts the board
                    s.open()
                    with s:
                        while True:
                            raw = s.readline()
                            if raw:
                                note(f, raw.decode("utf-8", "replace").rstrip())
                except serial.SerialException as e:
                    note(f, f"# serial link lost ({e.__class__.__name__}); reconnecting")
                    time.sleep(1)
        except KeyboardInterrupt:
            pass
    print()
    summarise(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="COM3")
    ap.add_argument("--name", default="session")
    ap.add_argument("--summarise", help="summarise an existing log instead of recording")
    ap.add_argument("--append", help="keep adding to this existing log file")
    a = ap.parse_args()
    if a.summarise:
        summarise(Path(a.summarise).read_text(encoding="utf-8").splitlines())
    else:
        capture(a.port, a.name, a.append)


if __name__ == "__main__":
    sys.exit(main())
