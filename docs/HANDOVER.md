# Handing over Sparky

For whoever takes Sparky over after the 2026 final-year project: the lecturer, a demonstrator, or
next year's students. It says what you are getting, what state it is in, what is kept outside
GitHub, and what will trip you up. To install and start it, follow the [README](../README.md).

Handed over December 2026 by R.S. du Plessis (GitHub: ORANGElemoen).

## State at handover

Sparky was demonstrated working end to end at the EERI474 assessment on 26 November 2026: a child's
question out loud, a spoken answer from the fact sheets in Sparky's voice, and a guided
hands-on experiment (the Floating Egg). What works:

- Sparky's Wi-Fi setup from a phone, its device key, and the laptop hotspot with no internet.
- Spoken answers, streamed so Sparky starts talking within a few seconds.
- Answers grounded in 14 fact sheets and 13 experiment sheets, with general knowledge when no sheet fits.
- Guided lessons and experiments: steps, "say that again", stop, questions asked half-way, a quiz,
  and the teacher's pages to write lessons (by hand or AI-drafted) and see how each one went.
- Sparky Studio: faces and voice lines, sent to Sparky over Wi-Fi.
- English, with German, French and Portuguese tested, and a Swahili file not yet tested (`config/languages/`).
- A remote route over the internet through ngrok, as a backup to the hotspot.
- Docker images that restore the whole set-up on another computer (tested on one laptop only).

Test results behind the report are in `data/test_results/`, and the scripts that made them are
`scripts/eval_tutor.py`, `scripts/eval_retrieval.py` and `scripts/mark_results.py`.

## What you receive

| What | Where | Notes |
|---|---|---|
| The code, firmware, circuit, 3D-print files, guides, sheets and report | This GitHub repository | Collaborator access from the owner |
| The backup zip (`sparky_handover_<date>.zip`) | Handed over on USB or a shared drive, **never on GitHub** | The ready-made database (sheets already loaded and searchable, lessons, experiments, Sparky's device key, the question log from testing), Sparky's trained voice, its voice lines and faces. Restore it as in [NEW_MACHINE.md](NEW_MACHINE.md) |
| The Sparky robot | In person | Its microphone is broken: see the next section |

Made by the owner with:

```powershell
.\.venv\Scripts\python.exe scripts\backup_sparky.py --handover
```

`--handover` leaves out the owner's own `.env` (Gemini API key) and `firmware/sparky/local_config.h`
(the owner's ngrok address). Set your own up if you need them (below).

**Not handed over**, because they belong to the owner's accounts:

- **The ngrok account and login.** Make your own free account to use the internet route (below).
- **The Gemini API key.** Optional, for comparison tests only. Sparky never needs it.
- **The Docker images** on `ghcr.io/orangelemoen`. They are private and hold the question log. Use
  the manual set-up in the README instead, or build your own images with `scripts\docker_build.bat`.
- **The voice-training files** (the Piper checkpoint and recordings). Only needed to train a new
  voice; the finished voice is in the backup zip.

## Sparky's microphone is broken

Sparky's INMP441 I2S microphone failed on 24–25 November 2026. Power, ground, both clocks and every
wire were checked, but its data output (SD) never rises above about 0.65 V, so the chip itself is
damaged. Everything else on Sparky works: screen, LED, button, amplifier and speaker
(`firmware/tools/self_test/` checks each one).

**The workaround, switched on now:** the laptop's microphone stands in for Sparky's. Sparky still
decides when to listen. When its recording reaches the laptop, the server replaces it with what the
laptop's microphone heard over the same seconds (plus a 3-second margin), so a child still presses
Sparky's button and talks. The code is `core/services/relay_mic.py`. It is on while the file
`data/laptop_mic.on` exists; `scripts\start_sparky_server.bat` creates it on every start
(`USE_LAPTOP_MIC=1`), and `scripts\laptop_mic_on.bat` / `laptop_mic_off.bat` switch it while the
server runs.

**To fix it properly:**

1. Fit a new INMP441. Wiring: VDD 3.3 V, GND, L/R to GND, SCK to GPIO 32, WS to GPIO 25,
   **SD to GPIO 35** (moved from 33 during the fault-finding; the guides still show 33).
2. Plug Sparky in by USB and double-click `scripts\mic_test.bat`. It loads a test program and shows
   live whether the microphone hears you. Then `scripts\sparky_firmware.bat` puts the normal program back.
3. In `scripts\start_sparky_server.bat`, change `set "USE_LAPTOP_MIC=1"` to `0`, and run
   `scripts\laptop_mic_off.bat`.

Pin map (from `firmware/sparky/config.h`):

| Part | Pins |
|---|---|
| INMP441 microphone | SCK 32, WS 25, SD 35, L/R to GND |
| MAX98357A amplifier | BCLK 27, LRC 26, DIN 22, SD 21 |
| MAX7219 LED matrix, 4 × 8×8 | CS 5, CLK 18, DIN 23 |
| Button | 14 |
| Accent LED | 4 (low = on) |

The board is a **30-pin** ESP32 DevKit. The wiring guide and the 3D viewer draw a 38-pin board; the
GPIO numbers in them are still right.

## Known problems

- **The hotspot won't start while the laptop is on another Wi-Fi**, particularly a phone hotspot.
  Windows reports it as starting but it never gets its address (`192.168.137.1`), so the server
  falls back to `127.0.0.1`, which Sparky can't reach. Disconnect from the other Wi-Fi, leave Wi-Fi
  switched on, and start again. The quick-start page shows the address the server is on.
- **Windows Smart App Control** can block PyTorch and CTranslate2. Nothing visibly fails: every
  answer becomes general knowledge (no sources) and speech recognition stops. Check *Windows
  Security > App & browser control > Smart App Control*; the Code Integrity event log names the
  blocked files.
- **Sparky's head was glued shut** during the build, and opened again with acetone to reach the
  microphone. A future version should use screws or the snap clips in
  `hardware/cad/sparky_v6_mascot/sparky_mascot_panelfit.sc`.
- **Original PDF downloads may 404 after a restore** to a different folder, because the database
  stores each document's full path (`C:\Users\steph\SPARKY_RAGdashboard\...`). Answers still work,
  because the text is in the database. Restore to the same path, or upload the sheets again.
- **The first answer after a start is slow** (up to a minute) while the models load. Ask one
  question before a demo.
- **This started as a document-QA system** for another purpose, and some unused code from then is
  still here. `CLAUDE.md` explains which parts are live.
- **Firmware:** always build with `--fqbn esp32:esp32:esp32:PartitionScheme=no_ota`. Any other
  layout wipes Sparky's voice lines.

## Remote access (ngrok)

Only needed when the laptop can't be next to Sparky.

1. Make a free account at ngrok.com and install ngrok (`winget install --id 9MVS1J51GMK6 --source msstore`).
2. Run `scripts\setup_ngrok.bat`. It stores your token and a login for the dashboard in
   `%LOCALAPPDATA%\ngrok`, outside the repository.
3. Create `firmware/sparky/local_config.h` (it is gitignored) with your addresses, then put the
   program on Sparky again ([firmware/sparky/README.md](../firmware/sparky/README.md)):
   ```cpp
   #define SPARKY_SERVER "http://192.168.137.1:8001"            // the laptop's hotspot
   #define SPARKY_INTERNET "https://<your-name>.ngrok-free.app" // your ngrok address
   ```

The admin pages have no login of their own. Never open the server to the internet any other way.

## Children's privacy

- The question log (`/admin/interaction-log/view`) keeps every question and answer. The one in the
  backup zip holds only the project's own test questions. Clear it before a classroom deployment,
  and decide with the school how long to keep it (POPIA).
- Recordings are never kept, unless `data/voice_recordings/check/SAVE_ON` exists (a fault-finding
  aid). Leave it off with children.
- The repository is public. Never commit the backup zip, the database, `.env` or `local_config.h`;
  `.gitignore` already keeps them out.

## Ideas for next year

- Replace the microphone, and put a JST connector on it so it can be swapped without soldering.
- A battery and charging board, so Sparky isn't tied to a USB cable.
- More fact sheets and experiments for the CAPS curriculum, and isiXhosa, Sesotho and Afrikaans
  language files (`config/languages/`). Speech recognition for these languages needs testing first.
- Several Sparkys on one laptop: the server already supports multiple devices, but it hasn't been
  tested with a full class.
