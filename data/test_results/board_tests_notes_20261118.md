# Board session 2, 2026-11-18 from 12:29 (serial log: serial_board_tests_*.log)

## REQ-N-04 / V-N-04: local server unreachable (12:30-12:31)
Server stopped; the tester asked "What colour is the sky?" 5 times.
- 5 of 5: listening and thinking faces, then the error face and the spoken line "Oops, I can't answer right now.
  Please ask again soon." Never silent.
- Log: with the laptop server down the board tried its backup internet route (ngrok); ngrok was not running, so it
  answered 404 "endpoint offline", and then the error line played. Release to error: about 3 to 10 s.
- Recovery: server restarted 12:32. The first ask after that still went to the backup route and got the error
  line; the board switched back to http://192.168.137.1:8001 by itself at 12:33:06, and the next ask was answered
  normally (first word 4.0 s after release, 4/4 sentences complete, 0 stalls). No restart of the board needed.
- Lowest free memory seen during the backup route's secure connection: 34,464 bytes.
Verdict: pass (error face and spoken message every time; recovers automatically, within about a minute).

## REQ-N-05 / V-N-05 + M-14: first-time setup with docs/QUICK_START.md only (about 12:40-12:53)
Tester: the student (no other person was available), following the guide from step 1: start script, Register
device, five quick presses to open setup, phone joins "Sparky Setup", form filled in, first question asked.
Time: 12 min 42 s (limit 15 min). Tester's comment: all steps were clear. Verdict: pass, with the caveat that the
tester designed the system, so this is a best case for a real first-time teacher.
(The serial recorder lost the board when it restarted into setup, so this run is not in the log.)

## REQ-F-06 / V-F-06: network kept across a power cycle
After setup, Sparky was unplugged, left for about 10 s and plugged back in. It said its Wi-Fi-connected line and
answered the next question straight away, with no setup. Verdict: pass.

## REQ-F-01 / V-F-01: recording starts within 0.5 s of the press (inspection of firmware)
loop() polls the button continuously -> askQuestion(): listening face, 120 ms "bloop" chirp, open the recording
file, then micRecord() discards the first 64 ms while the microphone settles and records from there.
Press to first kept sample is therefore about 0.2 s. The microphone is only started inside micRecord(), so nothing
is recorded before the press. Demonstrated in session 1: every one of 25 questions was recorded.
Verdict: pass (about 0.2 s).

## M-05: push-to-talk button
The test as planned (100 rapid presses = 100 events) cannot be run as written: quick taps are commands
(3 = sleep, 5 = setup) and the firmware does not log single presses. Evidence instead: session 1, 25 of 25
press-and-hold questions each gave exactly one recording (none missed, none doubled), and the five-tap setup
sequence worked first time in the setup run above. Verdict: pass on this evidence; M-05 to be reworded.

## Mic fault and rebuild (13:14-15:44)
After the meter was first put in, every recording came back empty (heard: ""). The user rebuilt the whole
circuit; the fault was in the microphone's pins. After the fix: heard "Sparky, why is the sky blue?" exactly,
4/4 sentences complete, 0 stalls, first word 4.1 s, -48 dBm. Speaker, faces, accent LED, button, the 3-press sleep
and 1-press wake, Wi-Fi and server all re-checked OK.

## REQ-N-02 / V-N-02: power (multimeter, DC 10 A range, in series between ESP32 VIN and the 5 V rail)
What this measures: the 5 V rail loads only (amplifier + LED matrix). The ESP32 module, its regulator and USB chip,
plus the mic and accent LED on 3V3, draw from USB before the VIN pin, so they are NOT in this reading.
| State | Rail current |
|---|---|
| Idle | 0.029 A |
| Listening | 0.036 A |
| Thinking | 0.028 A |
| Talking | 0.035-0.060 A (jumping) |
Time-weighted with session 1 (1018 s: talking 614 s, thinking ~122 s = 25 x 4.9 s, listening ~62 s = 25 x 2.5 s,
idle the rest; talking taken as the 0.0475 A midpoint): rail average 0.0405 A = 0.20 W at 5 V.
ESP32 side from the ESP32-WROOM-32 datasheet (Wi-Fi active, about 0.10-0.25 A through the linear regulator):
0.5-1.25 W. Estimated total 0.70-1.45 W average; worst case (talking peak + Wi-Fi transmit peak) 1.55 W.
Verdict: pass (<= 2.0 W), partly estimated: rail measured, ESP32 module from the datasheet, because the USB supply
could not be opened without cutting a cable.

## Enclosed + M-15 bag carry (17:15-17:31; board on a charger, so evidence is the server's interaction_log)
Some jumper wires worked loose while fitting the board into the v6 enclosure (the cause of the earlier crackle and
power loss); reseated, wiggle test clean. Enclosed check 17:29: heard "Why do plants need some light?" (meaning
kept), answered, clear sound, faces and LED OK. Bag carry, then 17:31: heard "How do magnets work?" exactly,
answered, clear sound, faces and LED OK, no rattle. Note: only ~1.5 min between the two logged asks, so the carry was
short. Verdict M-15: pass (short carry). Risk for the report: breadboard jumper wires loosen when handled ->
soldered (Vero) board is the fix (future work).
