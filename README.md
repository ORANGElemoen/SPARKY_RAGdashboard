# SPARKY: a talking robot that guides hands-on science without the internet

<img src="docs/images/sparky.jpg" alt="Sparky, a small black 3D-printed robot with a blue LED-matrix face and a blue button on its head" width="260" align="right">

Sparky is a voice-driven science tutor for primary-school children, built for classrooms with
little or no internet. A child presses the button on Sparky's head and asks a question out loud.
A laptop nearby turns the speech into text, finds the answer in Sparky's own fact sheets and
experiment sheets, writes a short, friendly reply, and Sparky says it back in its own voice. It
can also lead a child through a spoken lesson or a hands-on experiment, step by step, with a quiz
at the end.

Everything runs on the laptop and Sparky. No cloud service, no subscription, and no internet is
needed: the laptop makes its own Wi-Fi hotspot and Sparky connects to it.

Final-year project, EERI474, North-West University, 2026 (R.S. du Plessis).
The full report is in [docs/report/](docs/report/).

<br clear="right">

## What you need

| | |
|---|---|
| **A Windows laptop** | Windows 10 or 11, 16 GB RAM, about 20 GB free disk. A graphics card helps but isn't needed. |
| **Sparky** | The robot: an ESP32 board, microphone, amplifier and speaker, LED-matrix face, button. Parts list: [docs/sparky_shopping_list.pdf](docs/sparky_shopping_list.pdf) |
| **A USB cable and charger** | To power Sparky, and to put the program on it |
| **The backup zip** | Sparky's voice, its voice lines and faces, and a ready-made database. It isn't on GitHub because the repository is public; the project's owner hands it over separately. Sparky also works without it (see [step 3](#3-restore-the-backup-zip)). |

## Getting started

Allow about an hour the first time, mostly downloads. After that, starting Sparky is one
double-click.

### 1. Install the programs (once)

Open **PowerShell** and run:

```powershell
winget install --id Git.Git --exact
winget install --id Python.Python.3.14 --exact
winget install --id Ollama.Ollama --exact
winget install --id Gyan.FFmpeg --exact
winget install --id ArduinoSA.CLI --exact      # only needed to put the program on Sparky
```

Close PowerShell and open it again, so it finds the new programs.

### 2. Get the code and its packages (once)

```powershell
cd $HOME
git clone https://github.com/ORANGElemoen/SPARKY_RAGdashboard.git
cd SPARKY_RAGdashboard
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r deployment\requirements\voice_requirements.txt
ollama pull qwen3.5:4b
```

The last line downloads the AI model (about 3 GB).

### 3. Restore the backup zip

With the server stopped, unzip the backup zip into the `SPARKY_RAGdashboard` folder, keeping its
folder paths, so that `data\rag_database.db` ends up in place.

**No backup zip?** Sparky still works. Start the server (step 4), open
**http://127.0.0.1:8001/admin/documents/management** and upload the PDFs from
[docs/fact-sheets/](docs/fact-sheets/) and [docs/experiments/](docs/experiments/), then run
`.\.venv\Scripts\python.exe scripts\seed_experiments.py`. Download a stock voice with
`.\.venv\Scripts\python.exe -m piper.download_voices en_US-hfc_female-medium --download-dir data\piper_voices`.
Sparky's own voice, voice lines and faces only come from the zip.

### 4. Start Sparky's server

Double-click **`scripts\start_sparky_server.bat`**. Right-click it and choose
*Send to > Desktop (create shortcut)* to get a desktop icon; name it **Sparky**.

It switches on the laptop's hotspot, starts the AI, and opens two windows: the server log, and a
control window that shows what is running. The first start takes a few minutes while the speech
models download, so connect to the internet once.

**Check it:** open **http://127.0.0.1:8001/admin/quick-start/view**. Each check turns green
when it works. If the server address is `127.0.0.1`, the hotspot didn't start: see
[Troubleshooting](#troubleshooting).

### 5. Connect Sparky

Follow **[docs/QUICK_START.md](docs/QUICK_START.md)** (about 10 minutes). In short: register
Sparky on the Devices page to get its key, join the **Sparky Setup** Wi-Fi from your phone
(password `sparky123`), and type in the laptop's hotspot name, password and the key.

A Sparky that has never been programmed needs its program first: see
[firmware/sparky/README.md](firmware/sparky/README.md).

### 6. Ask a question

Press Sparky's button, wait for the listening face, and ask: *"Why is the sky blue?"*
Then try: *"Sparky, is there an experiment we could do?"*

> **Important, for now:** Sparky's own microphone stopped working in November 2026. Until it is
> replaced, the laptop's microphone hears the question instead: press Sparky's button as usual and
> speak towards the laptop. See [docs/HANDOVER.md](docs/HANDOVER.md#sparkys-microphone-is-broken).

## The pages on the laptop

All on **http://127.0.0.1:8001** while the server runs:

| Page | What it is for |
|---|---|
| `/admin` | The dashboard: AI model, language, links to everything below |
| `/admin/quick-start/view` | Setting up a Sparky, with live checks |
| `/admin/devices/view` | Register a Sparky and get its key |
| `/admin/lessons/view` | The teacher's lessons: write or AI-draft a spoken lesson, see how a lesson went |
| `/admin/experiments/view` | The hands-on experiments Sparky can guide |
| `/admin/studio/view` | Sparky Studio: its faces and voice lines |
| `/admin/documents/management` | The fact sheets and experiment sheets Sparky answers from |
| `/admin/interaction-log/view` | Every question asked and what Sparky said |
| `/ui` | Ask by typing or with the laptop's microphone, without the robot |

These pages have no login, so only open the server to the internet through the ngrok route
(see [docs/HANDOVER.md](docs/HANDOVER.md#remote-access-ngrok)).

## How it works

```
Child presses the button and asks         Sparky (ESP32) records and sends the audio over Wi-Fi
              │
              ▼
Speech to text                            faster-whisper (base, on the laptop's CPU)
              │
              ▼
Find the right sheet                      sentence-transformers search over the fact and experiment sheets
              │
              ▼
Write a short, friendly answer            Qwen 3.5 (4B) through Ollama; general knowledge if no sheet fits
              │
              ▼
Text to speech                            Piper, with Sparky's own trained voice
              │
              ▼
Sparky speaks, sentence by sentence       streamed back so it starts talking in a few seconds
```

Lessons and experiments run on top of this: the laptop keeps track of where each child is, and
Sparky reads the next step, checks the answer, and handles "say that again", "stop" and questions
asked half-way through.

## Where things are

| Folder | What is in it |
|---|---|
| `core/` | The server (FastAPI): routes in `routers/`, the tutor in `services/simple_rag_service.py`, lessons in `services/lesson_service.py` |
| `config/` | The AI model list, and everything Sparky says, per language, in `languages/*.yaml` |
| `firmware/sparky/` | Sparky's program (Arduino, ESP32). Test sketches in `firmware/tools/` |
| `hardware/` | The circuit (`circuit/`, KiCad) and the 3D-printed body (`cad/`, STL files ready to print) |
| `docs/` | Guides, the build and wiring guides, the fact sheets and experiment sheets, the report |
| `scripts/` | The start script, backup, tests of the microphone and board, evaluation scripts |
| `tests/` | Automated tests: `.\.venv\Scripts\python.exe -m pytest -q` |

## Guides

| | |
|---|---|
| **[docs/HANDOVER.md](docs/HANDOVER.md)** | **Start here if you are taking over the project:** what works, what doesn't, what is kept outside GitHub |
| [docs/QUICK_START.md](docs/QUICK_START.md) | Connecting a Sparky, for a teacher |
| [docs/NEW_MACHINE.md](docs/NEW_MACHINE.md) | Moving Sparky to another laptop, with or without Docker |
| [firmware/sparky/README.md](firmware/sparky/README.md) | Putting the program on Sparky |
| [docs/sparky_build_guide.pdf](docs/sparky_build_guide.pdf), [docs/sparky_wiring_guide.pdf](docs/sparky_wiring_guide.pdf) | Building a Sparky |
| [docs/PROTOCOL.md](docs/PROTOCOL.md) | How Sparky and the laptop talk to each other |
| [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md) | The server's API |
| [docs/PROJECT_HANDOFF.md](docs/PROJECT_HANDOFF.md), [CLAUDE.md](CLAUDE.md) | Developer notes: design decisions and bugs fixed along the way |

## Troubleshooting

| Problem | Fix |
|---|---|
| The hotspot doesn't switch on, or the quick-start page says the server is on `127.0.0.1` | Disconnect the laptop from any phone hotspot or other Wi-Fi (leave Wi-Fi on), close the server window, and start Sparky again. If it still fails: *Settings > Network & internet > Mobile hotspot*, set *Band* to 2.4 GHz. |
| Sparky shows its Wi-Fi face and never connects | The laptop's hotspot is off, or Sparky has the wrong address or key: hold the button while plugging it in, and set it up again. |
| Every answer is general knowledge, or speech recognition fails | Windows *Smart App Control* may be blocking the AI libraries: *Windows Security > App & browser control > Smart App Control*. See [docs/HANDOVER.md](docs/HANDOVER.md#known-problems). |
| Sparky can't answer at all | Ollama isn't running, or the model isn't pulled: run `ollama list` and check `qwen3.5:4b` is there. |
| More | [docs/HANDOVER.md](docs/HANDOVER.md#known-problems) |

## License

MIT, see [LICENSE](LICENSE). Contributions: [CONTRIBUTING.md](CONTRIBUTING.md). Security model and
reporting a problem: [SECURITY.md](SECURITY.md).
