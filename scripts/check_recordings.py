#!/usr/bin/env python3
"""
Check what Sparky's microphone really sends: is a "didn't quite catch that" recording silent, too quiet,
or thrown away by the silence filter?

1. Switch saving on (the server keeps every recording it receives, newest 30):
       python scripts/check_recordings.py --on
2. Ask Sparky some questions, near and far, loud and soft.
3. Look at them:
       python scripts/check_recordings.py
4. Switch saving off again (they are voices, so don't leave it on in a classroom):
       python scripts/check_recordings.py --off

For each recording it prints the length, how loud it is (peak and average, in dB below full scale: 0 is
the loudest possible, -60 is near silence), how much of it the silence filter counts as speech, what the
server heard, and what it hears with the filter off and with the volume raised. Add --play to save a
louder copy of each next to it (*_louder.wav) to listen to.
"""
import argparse
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.services.voice_service import RECORDINGS_DIR, RECORDINGS_SWITCH  # noqa: E402

DIR = ROOT / RECORDINGS_DIR
SWITCH = ROOT / RECORDINGS_SWITCH
RATE = 16000


def db(x):
    return 20 * np.log10(max(float(x), 1e-9))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--on", action="store_true", help="start keeping recordings")
    ap.add_argument("--off", action="store_true", help="stop keeping recordings")
    ap.add_argument("--last", type=int, default=10, help="how many of the newest to check (default 10)")
    ap.add_argument("--play", action="store_true", help="also save a louder copy of each to listen to")
    args = ap.parse_args()

    if args.on:
        DIR.mkdir(parents=True, exist_ok=True)
        SWITCH.touch()
        print(f"Saving recordings to {DIR} (the server must have been restarted since this feature was added).")
        return
    if args.off:
        SWITCH.unlink(missing_ok=True)
        print("Stopped saving. The saved recordings are still in", DIR, "- delete them when you're done.")
        return

    files = sorted(DIR.glob("*.wav"))[-args.last:] if DIR.exists() else []
    if not files:
        print(f"No recordings in {DIR}. Run with --on, restart the server if needed, and ask Sparky something.")
        return

    from faster_whisper import WhisperModel, decode_audio
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    from core.services.voice_service import _get_active_language, _get_whisper_model

    model: WhisperModel = _get_whisper_model()
    lang = _get_active_language()
    vad = VadOptions(min_silence_duration_ms=500)
    print(f"Saving is {'ON' if SWITCH.exists() else 'off'}. Checking the newest {len(files)}:\n")

    for f in files:
        audio = decode_audio(str(f), sampling_rate=RATE)
        seconds = len(audio) / RATE
        peak = np.abs(audio).max() if len(audio) else 0.0
        rms = np.sqrt(np.mean(audio ** 2)) if len(audio) else 0.0
        speech = sum(s["end"] - s["start"] for s in get_speech_timestamps(audio, vad)) / RATE
        heard = f.with_suffix(".txt").read_text(encoding="utf-8") if f.with_suffix(".txt").exists() else "?"

        def hear(x, filt):
            segs, _ = model.transcribe(x, language=lang, vad_filter=filt,
                                       vad_parameters={"min_silence_duration_ms": 500} if filt else None)
            return " ".join(s.text.strip() for s in segs).strip()

        louder = audio * min(0.5 / peak, 30.0) if peak > 0 else audio      # raise to a peak of -6 dB
        louder_speech = sum(s["end"] - s["start"] for s in get_speech_timestamps(louder, vad)) / RATE
        print(f"{f.name}  {seconds:.1f} s   peak {db(peak):.0f} dB   average {db(rms):.0f} dB   "
              f"speech found {speech:.1f} s (louder: {louder_speech:.1f} s)")
        print(f"   server heard:        {heard!r}")
        print(f"   filter off:          {hear(audio, False)!r}")
        print(f"   louder, filter on:   {hear(louder, True)!r}")
        if args.play:
            import wave
            out = f.with_name(f.stem + "_louder.wav")
            with wave.open(str(out), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(RATE)
                w.writeframes((np.clip(louder, -1, 1) * 32767).astype("<i2").tobytes())
            print(f"   louder copy:         {out.name}")
        print()

    print("How to read this: peak near -60 dB or below = practically silence (check the mic wiring).")
    print("Peak -40 to -25 dB with 'filter off' or 'louder' hearing words = too quiet: the voice is there, the")
    print("filter throws it away (speak closer, or raise the mic gain: MIC_SHIFT in firmware/sparky/config.h).")
    print("A loud peak but nothing heard anywhere = noise or clipping, not speech: listen to the --play copy.")


if __name__ == "__main__":
    main()
