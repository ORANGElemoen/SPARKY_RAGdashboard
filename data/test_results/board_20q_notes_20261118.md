# Board session 1, 2026-11-18 12:10-12:27 (20 questions, 25 asks with re-asks)

Setup: Sparky on the laptop hotspot ORANGETUF (192.168.137.1), Wi-Fi -49 to -62 dBm; server on GPU (qwen3.5:4b
100% GPU), retrieval cut-off 0.35. Serial log: serial_board_20q_20261118_1205.log (the board was restarted once at
12:06 by the recorder opening the port; the first attempt at Q1 at 12:05 is not counted).

Machine summary (capture_serial.py --summarise):
- REQ-N-01: release to first word median 4.9 s, fastest 3.4 s, slowest 21.0 s (third zebra ask, cause unknown:
  server log has no timestamps; 0 stalls in that answer, so the whole wait was before the first word)
- REQ-F-02: 25 of 25 answers complete (every sentence and byte played)
- Stalls: 11 stalls in 10 of 25 answers, 45.1 s in total over 614 s of speech (7.3%), longest 8.96 s
- Lowest free memory 62,096 bytes (C4)

Tester's notes (intelligible / face):
| Question | Intelligible | Face |
|---|---|---|
| Why do plants need sunlight? | Yes | Yes |
| How fast does my heart beat? | Yes | Yes |
| What does a caterpillar turn into? | Yes, but there was lag/stutter | Yes |
| Which planet is closest to the Sun? | Yes | Yes |
| Why is the Moon sometimes round? | Yes | Yes |
| Why is it hot in summer? | Yes | Yes |
| What is half of ten? | Misheard three times ("half of pain", "half of tin") | Yes |
| How many corners does a triangle have? | Yes | Yes |
| What is a lever? | Yes | Yes |
| What is the strongest shape? | Yes, but some lag | Yes |
| What does a switch do? | Yes | Yes |
| What is a solar panel? | Yes | Yes |
| Why can't we hear sounds in space? | Yes, lag in the answer | Yes |
| Why does a big drum sound low? | Yes, lag, more lag | Yes |
| Why do zebras have stripes? | Misheard twice ("zippers", "sea bros"), understood on the third ask | Yes |
| How do bees make honey? | Misheard once ("Why do bees", "these micany"), right on the third ask | Yes |
| What is the biggest animal? | Yes, some lag | Yes |
| How do magnets work? | Yes | Yes |
| Why does ice melt? | Yes | Yes |
| What makes a rainbow? | Yes, some lag | Yes |

Speech recognition on the board (M-08): meaning kept in 18 of 25 transcripts (72%); misheard: half of pain, half of
tin, half of tin (x3), zippers, sea bros, "Why do bees" (for How), "these micany". "Alphonse does my heart beat" and
"Why could be hear sounds in space" still got a correct answer.
Faces (REQ-F-07): correct in 25 of 25. Playback intelligible in 25 of 25, no lost sentences (REQ-F-03).
