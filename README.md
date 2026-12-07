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

![Status](https://img.shields.io/badge/Status-v1.0%20handed%20over-blue)
![Python](https://img.shields.io/badge/Python-3.10%2B%20(tested%203.14)-orange)
![ESP32](https://img.shields.io/badge/ESP32-Arduino%20core%203.3-teal)
![License](https://img.shields.io/badge/License-MIT-green)

<br clear="right">

> **Taking the project over?** Read [docs/HANDOVER.md](docs/HANDOVER.md) as well: the state at
> handover, the broken microphone and its workaround, and what is kept outside GitHub.

## Contents

1. [How it works](#how-it-works)
2. [Features](#features)
3. [What you need](#what-you-need)
4. [Getting started: the laptop](#getting-started-the-laptop)
5. [Getting started: Sparky's firmware](#getting-started-sparkys-firmware)
6. [Connecting Sparky: Wi-Fi setup](#connecting-sparky-wi-fi-setup)
7. [Using Sparky](#using-sparky)
8. [The pages on the laptop](#the-pages-on-the-laptop)
9. [Choosing the AI model, and using your own API key](#choosing-the-ai-model-and-using-your-own-api-key)
10. [Settings reference](#settings-reference)
11. [Troubleshooting](#troubleshooting)
12. [For developers](#for-developers)
13. [Guides and documents](#guides-and-documents)
14. [License](#license)

## How it works

```
 Sparky (ESP32)                                     Laptop
 ──────────────                                     ──────
 button held, microphone records   ─── Wi-Fi ───►   1. speech to text        faster-whisper
                                                    2. find the right sheet  sentence-transformers
                                                    3. write the answer      Qwen 3.5 via Ollama
 speaker plays each sentence       ◄── stream ───   4. text to speech        Piper, Sparky's voice
 LED face: listening, thinking, talking

           over the laptop's own hotspot (192.168.137.1), no internet needed
```

1. **The child asks.** Sparky records while the button is held (up to 8 s) and sends the
   recording to the laptop over Wi-Fi, with its device key.
2. **The laptop hears it.** faster-whisper turns the audio into text, on the laptop's CPU.
3. **It finds the right sheet.** The question is compared with every fact sheet and experiment
   sheet (all-MiniLM-L6-v2 embeddings, cosine similarity). If a sheet matches well enough, the
   answer is grounded in it; if not, the model answers from its general knowledge in the same
   friendly tone. **Sparky never just refuses a child.**
4. **The model writes the answer.** Qwen 3.5 (4B) through Ollama, with prompts written for a
   friendly, encouraging tutor: short sentences, everyday examples, a question back to the child.
5. **Sparky says it.** Piper speaks each sentence as soon as it is written, in Sparky's own
   trained voice, and streams it back, so Sparky starts talking in a few seconds instead of
   waiting for the whole answer.

Lessons and experiments run on top of this. The laptop remembers where each child is, and Sparky
reads the next step, checks the answer, and handles "say that again", "stop", "next" and
questions asked half-way through.

## Features

### The tutor
- **Grounded answers, never a refusal.** Answers come from the uploaded sheets when they are
  relevant, and from general knowledge otherwise. The sources show on screen but are never read aloud.
- **A child-friendly persona.** Encouraging, simple language, everyday examples. It notices what kind
  of message it got, so it doesn't say "Good question!" to an answer.
- **It remembers the conversation.** A follow-up like "why does that happen?" is understood in context.
- **27 sheets ready to use:** 14 fact sheets (biology, astronomy, maths, engineering, electricity,
  sound) and 13 hands-on experiments with everyday materials (Floating Egg, Lemon Battery, Bottle
  Water Filter and more), in [docs/fact-sheets/](docs/fact-sheets/) and [docs/experiments/](docs/experiments/).
- **Several languages.** Everything Sparky says lives in `config/languages/*.yaml`. English is the
  main one; German, French and Portuguese were tested, and there is an untested Swahili file. A new
  language is one new file, no code, selectable on the admin page.

### Guided lessons and experiments
- A child says "Sparky, is there an experiment we could do?" or asks for a lesson; Sparky offers a
  menu by subject, then leads it step by step and finishes with a short spoken quiz.
- Teachers write lessons on the Lessons page, by hand or drafted by the AI from a sheet, and see
  afterwards how each lesson went and what the child answered.

### The robot
- Push to talk on the button on its head, and a 32 × 8 LED face that shows how Sparky feels:
  listening, thinking, talking, happy, sleeping, looking for Wi-Fi.
- **Sparky Studio** on the laptop: draw faces, record or generate voice lines ("Hello!", "Hmm,
  let me think..."), and send them to Sparky over Wi-Fi. Sparky keeps them in its own flash, so
  it still greets you when the laptop is off.
- Wi-Fi setup from any phone, no app and no cable (see [below](#connecting-sparky-wi-fi-setup)).
- Remembers up to 8 Wi-Fi networks, and switches to an internet route (ngrok) when the laptop's
  hotspot isn't reachable.
- Three quick presses: sleep. Five: open the Wi-Fi setup again.

### The laptop side
- Fully offline: speech recognition, search, the AI model and the voice all run locally.
- Admin dashboard: switch models, switch language, register Sparkys, see every question asked,
  diagnostics, and a quick-start page with live checks.
- Upload more documents (PDF, DOCX, TXT, MD, CSV) and Sparky can answer from them straight away.
- Security for a public network: a device key per Sparky, CSRF tokens for the web pages, strict
  browser security headers, and a login in front of everything on the internet route.

## What you need

| | |
|---|---|
| **A Windows laptop** | Windows 10 or 11, 16 GB RAM, about 20 GB free disk. A graphics card helps but isn't needed. Its Wi-Fi must support *Mobile hotspot*. |
| **Sparky** | The robot: an ESP32 DevKit (30-pin), INMP441 microphone, MAX98357A amplifier and speaker, four MAX7219 8×8 LED matrices, a button and an LED. Parts and prices: [docs/sparky_shopping_list.pdf](docs/sparky_shopping_list.pdf). How to build one: [docs/sparky_build_guide.pdf](docs/sparky_build_guide.pdf) |
| **A USB cable and charger** | A **data** micro-USB cable (some cables only charge) to put the program on Sparky, and a 5 V, 1 A or better charger to run it |
| **A phone** | Any phone with Wi-Fi and a browser, to connect Sparky to the laptop |
| **The backup zip** | Sparky's voice, its voice lines and faces, and a ready-made database. It isn't on GitHub because the repository is public; the project's owner hands it over separately. Sparky also works without it (step 3 below). |

## Getting started: the laptop

Allow about an hour the first time, mostly downloads. After that, starting Sparky is one
double-click.

### 1. Install the programs (once)

Open **PowerShell** and run:

```powershell
winget install --id Git.Git --exact
winget install --id Python.Python.3.14 --exact     # 3.10 or newer works
winget install --id Ollama.Ollama --exact          # runs the AI model
winget install --id Gyan.FFmpeg --exact            # audio conversion for the browser voice chat
winget install --id ArduinoSA.CLI --exact          # only to put the program on Sparky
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

The last line downloads the AI model (about 3 GB). The speech-recognition and search models
download by themselves the first time the server starts, so be online for that first start.

### 3. Restore the backup zip

With the server stopped, unzip the backup zip into the `SPARKY_RAGdashboard` folder, keeping its
folder paths, so that `data\rag_database.db` ends up in place. Details:
[docs/NEW_MACHINE.md](docs/NEW_MACHINE.md).

**No backup zip?** Sparky still works, with a stock voice:
1. Download a voice:
   `.\.venv\Scripts\python.exe -m piper.download_voices en_US-hfc_female-medium --download-dir data\piper_voices`
2. Start the server (step 4), open **http://127.0.0.1:8001/admin/documents/management**, and upload
   the PDFs from [docs/fact-sheets/](docs/fact-sheets/) and [docs/experiments/](docs/experiments/).
3. Turn the experiment sheets into guided experiments:
   `.\.venv\Scripts\python.exe scripts\seed_experiments.py`
4. Register your Sparky on the Devices page (step 5 of the Wi-Fi setup below). Faces and voice
   lines can be made again in Sparky Studio.

### 4. Start Sparky's server

Double-click **`scripts\start_sparky_server.bat`**. For a desktop icon: right-click it, choose
*Send to > Desktop (create shortcut)*, and name it **Sparky**.

It does everything in order:
1. switches on the laptop's **Mobile hotspot** (this works with no internet) and waits for its
   address, `192.168.137.1`;
2. starts **Ollama** if it isn't running;
3. opens the **control window**, which shows what is running. Press **O** there to open the
   dashboard;
4. starts the **server** on the hotspot address, port 8001, in its own window with the log.

If the hotspot doesn't come up within about 20 seconds, the server starts on `127.0.0.1` instead.
That works for the browser on the laptop, but **Sparky can't reach it**: see
[Troubleshooting](#troubleshooting).

The first answer after a start is slow (up to a minute) while the models load into memory.
Ask one question before a demo.

**Check it:** open **http://127.0.0.1:8001/admin/quick-start/view**. Each check turns green when
it works: the server address, the AI model, and each registered Sparky.

You can also run the server without the script, for development: `.\.venv\Scripts\python.exe simple_api.py`
(it then listens on `0.0.0.0:8001`; set `API_HOST` to change that).

## Getting started: Sparky's firmware

Only needed for a new or repaired Sparky, or after changing the firmware. Sparky keeps its program,
Wi-Fi settings, faces and voice lines when it is switched off.

### Dependencies (once)

| What | Version used | Install |
|---|---|---|
| Arduino CLI (or the Arduino IDE 2) | 1.5 | `winget install --id ArduinoSA.CLI --exact` |
| ESP32 board support (Espressif) | 3.3.12 | `arduino-cli core install esp32:esp32` |
| WiFiManager (tzapu) | 2.0.17 | `arduino-cli lib install WiFiManager` |
| ArduinoJson (Benoit Blanchon) | 7.4.3 | `arduino-cli lib install ArduinoJson` |
| MD_MAX72XX (MajicDesigns) | 3.5.1 | `arduino-cli lib install MD_MAX72XX` |
| USB driver for the ESP32's USB chip | | Usually automatic on Windows 10/11. If no COM port appears, install the CP210x or CH340 driver, depending on the chip next to the USB socket |

LittleFS, Preferences, I2S and HTTPS (mbedTLS) come with the ESP32 board support.

### Build and flash

Plug Sparky's ESP32 into the laptop with a data USB cable, then from the `SPARKY_RAGdashboard` folder:

```powershell
arduino-cli board list                                              # find the COM port, e.g. COM5
arduino-cli compile --fqbn esp32:esp32:esp32:PartitionScheme=no_ota firmware/sparky
arduino-cli upload  --fqbn esp32:esp32:esp32:PartitionScheme=no_ota -p COM5 firmware/sparky
arduino-cli monitor -p COM5 -c baudrate=115200                      # watch what Sparky is doing
```

Or double-click **`scripts\sparky_firmware.bat`**, which finds the port, builds and uploads in one go.
In the Arduino IDE: board **ESP32 Dev Module**, *Tools > Partition Scheme >* **No OTA (2MB APP/2MB SPIFFS)**.

> **Always use the `no_ota` partition scheme.** Any other layout moves the flash area where
> Sparky keeps its voice lines and faces, and wipes them. After changing build options, add
> `--clean` to the compile command: a stale build once silently dropped HTTPS support.

If the upload stops at `Wrong boot mode detected`, hold the **BOOT** button on the ESP32 until
the upload has finished.

### The important firmware settings

All in [firmware/sparky/config.h](firmware/sparky/config.h). Change them there and flash again.

**Pins** (ESP32 DevKit, 30-pin):

| Part | Setting | GPIO |
|---|---|---|
| INMP441 microphone | `PIN_MIC_SCK`, `PIN_MIC_WS`, `PIN_MIC_SD` | 32, 25, **35** (L/R pin to GND) |
| MAX98357A amplifier | `PIN_AMP_BCLK`, `PIN_AMP_LRC`, `PIN_AMP_DIN`, `PIN_AMP_SD` | 27, 26, 22, 21 |
| MAX7219 LED matrix | `PIN_MATRIX_CS` (CLK and DIN are the VSPI pins) | 5 (CLK 18, DIN 23) |
| Button (to GND) | `PIN_BUTTON` | 14 |
| Accent LED | `PIN_LED` (3V3 → 47 Ω → LED → GPIO, low = on) | 4 |

The microphone's SD wire moved from GPIO 33 to 35 in November 2026; older guides still show 33.

**Settings you are most likely to change:**

| Setting | Default | What it does |
|---|---|---|
| `MIC_SHIFT` | 14 | Microphone loudness. Lower is louder (13 = twice as loud). Change it if Sparky mishears quiet or loud speakers |
| `MAX_QUESTION_MS` | 8000 | Longest question, in ms. The recording is kept in flash (8 s = 256 KB) |
| `MATRIX_BRIGHTNESS` | 0 | Face brightness, 0–15. Low keeps the USB current down |
| `SPARKY_FLIP_X`, `SPARKY_FLIP_Y` | 1, 0 | Flip the face if it shows mirrored or upside down |
| `SPARKY_WIFI_TX_POWER` | 11 dBm | Wi-Fi power. Full power causes current spikes that make answers stutter on weak chargers; raise it if Sparky is far from the laptop |
| `ANSWER_TIMEOUT_MS` | 65000 | How long Sparky waits for an answer before saying the server error line |
| `SLEEP_TAPS`, `SETUP_TAPS` | 3, 5 | Quick presses to sleep, or to open the Wi-Fi setup |
| `SETUP_AP_NAME`, `SETUP_AP_PASSWORD` | `Sparky Setup`, `sparky123` | Sparky's own setup network. Change the password for a real deployment (8 characters or more) |

**Settings to leave alone** unless you know why: `PCM_BUFFER_BYTES` must stay 32768 (64 KB runs
the ESP32 out of memory for HTTPS), and the partition scheme above.

**Private build settings** go in `firmware/sparky/local_config.h`, which is gitignored and optional.
They only pre-fill the Wi-Fi setup page:

```cpp
#define SPARKY_SERVER   "http://192.168.137.1:8001"              // the laptop's hotspot
#define SPARKY_INTERNET "https://<your-name>.ngrok-free.app"     // optional internet route
// #define SPARKY_DEVICE_KEY "..."   // only on your own test board, never in a shared build
```

### Test sketches

| Sketch | Run it with | What it checks |
|---|---|---|
| `firmware/tools/self_test/` | Arduino IDE or CLI | Face, LED, speaker, button and microphone, one after the other |
| `firmware/tools/mic_test/` | `scripts\mic_test.bat` | The microphone only, live: shows whether it hears you |
| `firmware/tools/sd_swing/` | Arduino IDE or CLI | Whether the microphone's data line moves at all (fault-finding) |

Put the normal program back afterwards with `scripts\sparky_firmware.bat`.

## Connecting Sparky: Wi-Fi setup

**There is no Bluetooth and no mobile app.** Sparky uses Wi-Fi only. To set it up, Sparky makes
its own small Wi-Fi network for a few minutes, and you fill in a web page on any phone. This is
the "captive portal" made by the WiFiManager library, the same way a hotel Wi-Fi login page pops up.

```
   Phone ──joins "Sparky Setup"──► Sparky's setup page (192.168.4.1)
                                     you choose: the laptop's hotspot + its password,
                                                 the server address, the device key
                                              │ saved in Sparky's flash, Sparky restarts
                                              ▼
   Sparky ──joins the laptop's hotspot──► server at http://192.168.137.1:8001
             every request carries its device key (X-Device-Key header)
```

### Step by step (about 10 minutes)

1. **Start the laptop side** with the Sparky icon (above). The laptop's hotspot name and password
   are in *Settings > Network & internet > Mobile hotspot*.
2. **Register Sparky.** Open **http://127.0.0.1:8001/admin/devices/view**, type a name (for
   example "Grade 4 – Sparky 1") and click **Register device**. Keep the page open: it shows the
   **device key** once.
3. **Open Sparky's setup.** Plug Sparky in. A new Sparky opens its setup by itself: it shows its
   Wi-Fi face and says it is looking for a network. To set up a Sparky again later, **hold the
   button while plugging it in**, or **press it 5 times quickly**.
4. **Join it from your phone.** Wi-Fi settings, join **Sparky Setup**, password **sparky123**.
   The setup page opens by itself; if not, open the browser and go to **192.168.4.1**.
5. **Fill it in.** Tap **Configure WiFi**, then:

   | Field | What to type |
   |---|---|
   | Network (SSID) and password | The **laptop's hotspot** (step 1) |
   | Local server address | `http://192.168.137.1:8001` (already filled in on most builds) |
   | Internet address | Optional: your ngrok address, for when the laptop isn't nearby. Leave blank otherwise |
   | Device key | The key from step 2 |
   | Class Code | Leave blank (reserved for later; the server doesn't use it yet) |

6. **Save.** Sparky joins the hotspot, checks the server and says hello. The Devices page and the
   quick-start page show it as connected. A teacher-friendly version of these steps is in
   [docs/QUICK_START.md](docs/QUICK_START.md), and the quick-start page walks through them with live checks.

### What Sparky does after that

- **Remembers up to 8 networks** and joins the strongest one in range, preferring one where the
  laptop's server answered. Networks that need a username or a sign-in page (eduroam) don't work;
  use one with a plain password, or a phone hotspot.
- **Chooses its route each time it connects:** the laptop's address if it answers within 1.5 s,
  otherwise the internet address (if one is set). It switches back as soon as the hotspot is reachable.
- **Syncs its "personality pack"** (faces and voice lines from Sparky Studio) at start-up and every
  5 minutes, and keeps a connection open so the server can tell it about changes straight away.
- **If Wi-Fi drops,** it shows the "looking" face after 5 s, says the Wi-Fi error line after 30 s,
  and keeps trying quietly.
- The setup page closes after 5 minutes (3 minutes when opened with 5 presses), so a child playing
  with the button can't keep Sparky offline.

How Sparky and the server talk, message by message: [docs/PROTOCOL.md](docs/PROTOCOL.md).

### The internet route (optional)

When the laptop can't be in the classroom, Sparky can reach it over the internet through
**ngrok**. The laptop runs a tunnel; Sparky connects to its `https://` address, checks its
certificate, and uses compressed audio both ways (the route carries only about 22 KB/s).

1. Make a free account at ngrok.com and install ngrok (`winget install --id 9MVS1J51GMK6 --source msstore`).
2. Run `scripts\setup_ngrok.bat`. It stores your token, and a username and password for the
   dashboard, in `%LOCALAPPDATA%\ngrok`, never in the repository.
3. Put your ngrok address in Sparky's setup page as the **Internet address**.

The control window opens the tunnel whenever the server starts. **The admin pages have no login
of their own**, so never open the server to the internet any other way: the ngrok login is what
protects them. Only Sparky's own routes skip it, and those check the device key.

## Using Sparky

- **Ask a question:** hold the button, wait for the listening face, ask, let go. Try *"Why is the
  sky blue?"*
- **Do an experiment:** *"Sparky, is there an experiment we could do?"* Sparky offers subjects,
  then experiments, then leads you through the steps.
- **During a lesson or experiment:** say *"next"*, *"say that again"*, or *"stop"*, or just ask a
  question. Sparky answers it, then carries on where you were.
- **Interrupt Sparky:** a short press while it is talking stops it.
- **Sleep:** 3 quick presses. Any press wakes it.
- **Set up Wi-Fi again:** 5 quick presses, or hold the button while plugging in.

> **Important, for now:** Sparky's own microphone stopped working in November 2026. Until it is
> replaced, the laptop's microphone hears the question instead: press Sparky's button as usual
> and speak towards the laptop. The start script switches this on (`USE_LAPTOP_MIC=1` in
> `scripts\start_sparky_server.bat`); `scripts\laptop_mic_off.bat` switches it off again. How to
> fix it properly: [docs/HANDOVER.md](docs/HANDOVER.md#sparkys-microphone-is-broken).

You can also talk to the tutor without the robot: open **http://127.0.0.1:8001/ui** and use the
**Voice Chat** tab (the laptop's microphone and speakers) or the **Text Chat** tab.

## The pages on the laptop

All on **http://127.0.0.1:8001** while the server runs:

| Page | What it is for |
|---|---|
| `/admin` | The dashboard: AI model, language, and links to everything below |
| `/admin/quick-start/view` | Setting up a Sparky, with live checks |
| `/admin/devices/view` | Register a Sparky and get its key, see when each one was last online, revoke a key |
| `/admin/lessons/view` | Lessons: write one, or have the AI draft it from a sheet; see how each lesson went |
| `/admin/experiments/view` | The hands-on experiments Sparky can guide, switched on or off |
| `/admin/studio/view` | Sparky Studio: faces, moods and voice lines, and "send to Sparky now" |
| `/admin/documents/management` | The sheets and documents Sparky answers from: upload, view, delete |
| `/admin/interaction-log/view` | Every question asked, what Sparky heard, what it answered, and how long it took |
| `/admin/diagnostics/view` | System health: the AI model, the answer cache, the Sparkys, and the laptop's CPU and memory |
| `/ui` | Ask by typing, or with the laptop's microphone, without the robot |
| `/docs` | The API, interactive (FastAPI's own page) |

## Choosing the AI model, and using your own API key

Sparky is designed to run offline, so the default is a **local model** through Ollama. An online
model can be switched on for comparison tests.

### Local models (the default, no key needed)

The models are listed in [config/llm_config.yaml](config/llm_config.yaml); `default_model` is
the one in use (`qwen3.5`, which runs `qwen3.5:4b`). To try another:

1. Download it: `ollama pull llama3.2:3b` (any model on ollama.com).
2. If it isn't in `llm_config.yaml` yet, add an entry:
   ```yaml
   llama3.2:
     name: llama3.2:3b          # exactly as `ollama list` shows it
     description: Balanced model
     max_tokens: 2048
     temperature: 0.4
     context_length: 8192
   ```
3. Choose it on the **admin dashboard** (`/admin`, *Model management*). That updates `default_model`.

Smaller models answer faster on a laptop without a graphics card; Qwen 3.5 4B was the best balance
of speed, accuracy and child-friendly answers in testing ([docs/report/](docs/report/)).

### Google Gemini (online, needs your own key)

Built in, for comparison tests. Only the **text** goes to Google (the transcribed question, the
conversation so far, and any matching sheet); speech recognition and the voice stay on the laptop.
If Gemini fails (no internet, a wrong key, out of quota) the local model answers instead, so
Sparky never goes silent.

1. Get a key at **https://aistudio.google.com/apikey**.
2. Copy `.env.example` to `.env` in the `SPARKY_RAGdashboard` folder (`.env` is gitignored, so the
   key never reaches GitHub), and set:
   ```ini
   GEMINI_API_KEY=your-key-here
   ```
   The key is read on every request, so no restart is needed.
3. On the admin dashboard, choose **gemini** (newest Flash) or **gemini-2.5** (older, faster and
   more reliable). Their entries in `llm_config.yaml` set the Google model name and which local
   model takes over (`local_model`).
4. Switch back to **qwen3.5** for offline use.

The previous owner's key is **not** handed over; use your own. With children, check the school's
rules (and POPIA) before sending their questions to an online service.

### Another provider (OpenAI, Anthropic, ...)

Not built in yet, but the code is set up for it. [core/llm_factory.py](core/llm_factory.py) picks
the client from the model entry's `provider`. To add one:

1. Write a client like [core/gemini_client.py](core/gemini_client.py), with the same methods the
   tutor uses (`generate_answer`, `generate_stream` and a `model` attribute), reading its key from
   `.env` (for example `OPENAI_API_KEY`), and falling back to the local model on any error.
2. Add a branch for its `provider` in `make_llm_client()`.
3. Add an entry in `llm_config.yaml` with `provider: <yours>`, its model `name` and a `local_model`.
4. Add the key's name to `.env.example`, with an empty value.

Sparky's prompts, memory and safety rules then apply unchanged, because they sit above the client.

## Settings reference

The server reads these from the environment or from `.env` (copy [.env.example](.env.example)).
All are optional.

| Setting | Default | What it does |
|---|---|---|
| `API_HOST`, `API_PORT` | `0.0.0.0`, `8001` | Where the server listens. The start script sets `API_HOST` to the hotspot address |
| `OLLAMA_HOST` | `http://127.0.0.1:11434` | Where Ollama runs. Another computer on the network can host the model |
| `OLLAMA_NUM_CTX` | 8192 | The model's context, in tokens |
| `GEMINI_API_KEY`, `GEMINI_TIMEOUT` | none, 8 s | The optional online model (above) |
| `WHISPER_MODEL_SIZE` | `base` | Speech recognition: `tiny` is faster, `small` hears better but is slower |
| `PIPER_VOICE`, `PIPER_VOICE_DIR` | `en_US-sparky-medium`, `data/piper_voices` | The voice. Falls back to `en_US-hfc_female-medium` if Sparky's voice is missing |
| `MAX_CONCURRENT_VOICE_REQUESTS` | 4 | How many Sparkys can be answered at once |
| `RAG_SIMILARITY_THRESHOLD` | 0.35 | How closely a sheet must match to be used. Higher means more general-knowledge answers |
| `RAG_LESSON_SHEET_THRESHOLD` | 0.30 | The same, for the lesson's own sheet during a lesson |
| `RAG_MAX_RESULTS` | 3 | How many sheet passages go into a prompt |
| `RAG_MAX_CONVERSATION_TURNS`, `RAG_CONVERSATION_GAP_MINUTES` | 10, 60 | How much of the conversation Sparky remembers, and after how long a pause it starts fresh |
| `SECRET_KEY` | a built-in default | Signs the web pages' security tokens. **Set your own long random value** in any real deployment |

The response language is chosen on the admin dashboard (it is saved in `config/language_config.yaml`).
The laptop-microphone stand-in is switched by the file `data/laptop_mic.on` (see [Using Sparky](#using-sparky)).

## Troubleshooting

### Sparky doesn't connect

| Symptom | Cause and fix |
|---|---|
| The quick-start page says the server is on `127.0.0.1`, or the hotspot won't switch on | Windows can't run the hotspot while the laptop is on another Wi-Fi, especially a phone hotspot. Close the server window, **disconnect from the other Wi-Fi** (leave Wi-Fi on), and start Sparky again. If it still fails: *Settings > Network & internet > Mobile hotspot*, switch it off and on, and set *Band* to **2.4 GHz** (the ESP32 can't use 5 GHz). |
| Sparky shows its Wi-Fi face and never connects | It can't find a network it knows. Check the laptop's hotspot is on, then hold the button while plugging in and set it up again. |
| "Sparky Setup" doesn't appear on the phone | Sparky already knows a network. Hold the button while plugging in, or press it 5 times quickly. |
| The setup page doesn't open on the phone | Open the browser and go to **192.168.4.1**. Turn off mobile data while setting up. |
| Sparky connects but says the server error line | Wrong server address or device key: check the Devices page (is the key revoked?) and the address on the quick-start page. Is the server running? |
| It works over the hotspot but not the internet route | The ngrok tunnel isn't running (check the control window), or the internet address on Sparky is wrong. |

### Sparky doesn't hear, or answers strangely

| Symptom | Cause and fix |
|---|---|
| Sparky says it didn't catch that, every time | Its microphone is broken (see [Using Sparky](#using-sparky)): make sure the laptop microphone stand-in is on, and speak towards the laptop. Check *Windows Settings > Privacy > Microphone* allows desktop apps. |
| It hears the wrong words | Speak closer and clearer. On a working Sparky microphone, change `MIC_SHIFT` in `config.h`. The interaction log shows what was heard. |
| Every answer is general knowledge (no sources), or speech recognition fails | Windows **Smart App Control** may be blocking the AI libraries (PyTorch, CTranslate2). Check *Windows Security > App & browser control > Smart App Control*; the server log says "DLL load failed". |
| Sparky can't answer at all | Ollama isn't running, or the model isn't downloaded. Run `ollama list` and check `qwen3.5:4b` is there, and that `default_model` in `config/llm_config.yaml` matches. |
| The first answer takes up to a minute | Normal after a start: the models are loading. Later answers start in a few seconds. |
| Answers stop half-way through | Check `max_tokens` for the model in `llm_config.yaml`. |
| A lesson seems stuck | Say "stop", or close it on the Lessons page. |

### Sparky's hardware

| Symptom | Cause and fix |
|---|---|
| The speaker screeches or hisses | The amplifier's pins are floating: a test sketch is running without driving them. Put the normal program back with `scripts\sparky_firmware.bat`. |
| Answers stutter, or Sparky restarts while talking | The USB supply sags. Use a better charger and cable, or lower `SPARKY_WIFI_TX_POWER`. |
| The face is mirrored or upside down | Change `SPARKY_FLIP_X` / `SPARKY_FLIP_Y` in `config.h`. |
| No COM port when flashing | Use a data cable, try another USB port, or install the CP210x / CH340 driver. |
| Voice lines are gone after flashing | The wrong partition scheme was used. Flash with `PartitionScheme=no_ota`; Sparky downloads them again from Sparky Studio. |

### The laptop side

| Symptom | Cause and fix |
|---|---|
| `pip install` fails on numpy | Your Python is too new for the pinned packages to have ready-made builds. Use Python 3.12–3.14. |
| Audio won't play in the browser voice chat | Check the browser console for a Content-Security-Policy message (`media-src`) before assuming a code bug. |
| Downloading an original PDF gives 404 after a restore | The database stores full paths. Restore to the same folder, or upload the sheets again. Answers still work. |
| The disk fills up (Docker) | See [docs/NEW_MACHINE.md](docs/NEW_MACHINE.md#with-docker). |

More: [docs/HANDOVER.md](docs/HANDOVER.md#known-problems).

## For developers

### Run the tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

About 230 tests, around a minute. `scripts\fake_sparky.py` behaves like a Sparky on the network,
for testing the server without hardware.

### Project structure

```
SPARKY_RAGdashboard/
├── simple_api.py                  # Entry point
├── core/
│   ├── main.py                    # FastAPI app: security headers, CSRF, start-up, routers
│   ├── llm_factory.py             # Which model answers: Ollama, or Gemini
│   ├── ollama_client.py           # Local model client
│   ├── gemini_client.py           # Optional online model client
│   ├── routers/
│   │   ├── voice.py               # POST /api/v1/voice/query: speech → answer → streamed speech
│   │   ├── query.py               # POST /api/v1/query: text question → answer
│   │   ├── device_pack.py         # Sparky's own routes: pack sync, status, commands
│   │   ├── lessons.py, experiments.py, studio.py, admin.py, documents.py ...
│   ├── services/
│   │   ├── simple_rag_service.py  # The tutor: search, prompt, answer, language. Start here
│   │   ├── lesson_service.py      # Spoken lessons and experiments
│   │   ├── voice_service.py       # faster-whisper and Piper
│   │   ├── relay_mic.py           # The laptop microphone stand-in
│   │   └── document_service.py    # Upload, chunking, embeddings
│   ├── repositories/              # SQLite data access
│   └── templates/                 # The admin pages
├── config/
│   ├── llm_config.yaml            # The model list and default model
│   ├── language_config.yaml       # The active language
│   └── languages/*.yaml           # Everything Sparky says, and its prompts, per language
├── firmware/
│   ├── sparky/                    # Sparky's program (see its README)
│   └── tools/                     # Self-test, microphone test, SD-line test
├── hardware/
│   ├── circuit/                   # KiCad schematic (made with SKiDL), ERC report
│   └── cad/                       # The 3D-printed body: STL files ready to print, design files
├── docs/                          # Guides, sheets, build and wiring guides, the report
├── scripts/                       # Start script, backup, tests, evaluation, firmware helpers
├── static/index.html              # The /ui page
├── deployment/requirements/       # Python packages: core and voice
├── docker-compose.yml             # Optional: Sparky and Ollama in Docker
└── tests/                         # Automated tests
```

### API

```powershell
# Ask a text question
curl.exe -X POST http://127.0.0.1:8001/api/v1/query -H "Content-Type: application/json" `
  -d '{\"query\": \"Why is the sky blue?\"}'

# Health check
curl.exe http://127.0.0.1:8001/health
```

`POST /api/v1/voice/query` takes an audio file and returns the transcript, the answer and the
spoken answer; Sparky asks for the streamed version (`Accept: application/x-tutor-voice; version=2`).
Requests that change something need an `X-CSRF-Token` header (from `GET /api/v1/csrf-token`), or a
Sparky's `X-Device-Key`. Full reference: [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md),
or `/docs` on the running server.

### Ground rules for changes

These come from bugs found the hard way; [CLAUDE.md](CLAUDE.md) explains each one.

- **Offline first.** No cloud speech, voice or model as the default.
- **Never a refusal.** The tutor answers from general knowledge when no sheet fits.
- **Words are data, not code.** Anything Sparky says goes in `config/languages/*.yaml`.
- **New browser features need the security headers checked** (`Permissions-Policy`, CSP `media-src`).
- **Every new POST from a web page needs the CSRF token.**
- **Never commit** `.env`, `local_config.h`, the database, `backups/` or the backup zip. The repository is public.

### Docker

`docker-compose.yml` runs Sparky and Ollama together, for a quick restore on another computer
(`scripts\docker_start.bat`). See [docs/NEW_MACHINE.md](docs/NEW_MACHINE.md#with-docker). The
original images are private, so build your own with `scripts\docker_build.bat`.

## Guides and documents

| | |
|---|---|
| **[docs/HANDOVER.md](docs/HANDOVER.md)** | **Taking the project over:** what works, what doesn't, what is kept outside GitHub |
| [docs/QUICK_START.md](docs/QUICK_START.md) | Connecting a Sparky, for a teacher |
| [docs/NEW_MACHINE.md](docs/NEW_MACHINE.md) | Moving Sparky to another laptop, with or without Docker, and backups |
| [firmware/sparky/README.md](firmware/sparky/README.md) | The firmware in detail, and a hardware checklist |
| [docs/sparky_build_guide.pdf](docs/sparky_build_guide.pdf), [docs/sparky_build_sequence.pdf](docs/sparky_build_sequence.pdf) | Building a Sparky |
| [docs/sparky_wiring_guide.pdf](docs/sparky_wiring_guide.pdf), [hardware/circuit/sparky_schematic.pdf](hardware/circuit/sparky_schematic.pdf) | Wiring and the schematic (the guide draws a 38-pin board; the GPIO numbers are right) |
| [docs/sparky_shopping_list.pdf](docs/sparky_shopping_list.pdf) | The parts |
| [docs/sparky_3d_viewer.html](docs/sparky_3d_viewer.html) | A 3D view of Sparky's insides (download and open in a browser) |
| [docs/PROTOCOL.md](docs/PROTOCOL.md) | How Sparky and the laptop talk |
| [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md) | The server's API |
| [docs/report/](docs/report/) | The final EERI474 report: design, tests and results |
| [docs/PROJECT_HANDOFF.md](docs/PROJECT_HANDOFF.md), [CLAUDE.md](CLAUDE.md) | Developer notes: design decisions and the bugs fixed along the way |

## License

MIT, see [LICENSE](LICENSE). Contributions: [CONTRIBUTING.md](CONTRIBUTING.md). Security model and
reporting a problem: [SECURITY.md](SECURITY.md).
