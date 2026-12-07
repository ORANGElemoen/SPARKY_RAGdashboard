#!/usr/bin/env python3
"""
Take a guided lesson from start to finish without speaking: this script plays the learner.

Each learner line is spoken with the Piper voice at 16 kHz (what Sparky's microphone sends) and
posted to /api/v1/voice/query with Sparky's own streaming format, so it goes through the whole
pipeline: speech-to-text, the lesson engine, and speech synthesis of the reply. It prints what
was said, what the server heard and what Sparky answered, and the lesson's progress after every
turn, read from the database. Quiz answers come from the lesson's own answer key.

The server must be running (python simple_api.py). Nothing is registered: it uses the same
browser token as the dashboard, so the turns appear in the question log with no device.

    python scripts/test_lesson_voice.py                                  # Lemon Battery Power, right answers
    python scripts/test_lesson_voice.py --lesson "How Sound Travels" --answers wrong
    python scripts/test_lesson_voice.py --answers mixed --ask-mid "Can I use an orange instead?"
    python scripts/test_lesson_voice.py --text                           # skip speech, just the lesson logic
    python scripts/test_lesson_voice.py --save-audio data/test_results/lesson_audio
    python scripts/test_lesson_voice.py --experiment "Lemon Battery" --ask-mid "Why is my LED not lighting up?"
    python scripts/test_lesson_voice.py --experiment "Floating Egg" --go-back
"""
import argparse
import json
import sqlite3
import struct
import sys
import uuid
import wave
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
DB = ROOT / "data" / "rag_database.db"
WRONG_ANSWER = "I think it is a banana"


def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con


def lesson_by_title(title, kind="lesson"):
    with db() as con:
        rows = con.execute("SELECT id, title, topic, content FROM lessons WHERE available = 1 AND kind = ?",
                           (kind,)).fetchall()
    for r in rows:
        if r["title"].lower() == title.lower():
            return r["id"], r["title"], r["topic"], json.loads(r["content"])
    names = ", ".join(r["title"] for r in rows)
    sys.exit(f"No switched-on {kind} called {title!r}. On offer: {names}")


def progress(session):
    with db() as con:
        return con.execute("SELECT * FROM lesson_progress WHERE session_id = ? ORDER BY id DESC LIMIT 1",
                           (session,)).fetchone()


class Learner:
    def __init__(self, base_url, text_mode, save_dir):
        self.http = httpx.Client(base_url=base_url, timeout=180)
        self.session = "lesson-voice-test-" + uuid.uuid4().hex[:8]
        self.text_mode = text_mode
        self.save_dir = Path(save_dir) if save_dir else None
        self.turn = 0
        if self.save_dir:
            self.save_dir.mkdir(parents=True, exist_ok=True)
        if not text_mode:
            from core.services import studio_service
            from core.services.voice_service import VoiceService
            self.voice = VoiceService()
            self.to_mic = studio_service.to_device_wav

    def csrf(self):
        return {"X-CSRF-Token": self.http.get("/api/v1/csrf-token").json()["csrf_token"]}

    def say(self, line):
        self.turn += 1
        if self.text_mode:
            r = self.http.post("/api/v1/query", json={"query": line, "session_id": self.session},
                               headers=self.csrf())
            r.raise_for_status()
            return line, r.json().get("answer", ""), []
        wav = self.to_mic(self.voice.synthesize(line))
        heard, answer, clips, buf = "", "", [], b""
        with self.http.stream("POST", "/api/v1/voice/query",
                              headers={**self.csrf(), "Accept": "application/x-tutor-voice; version=2"},
                              data={"session_id": self.session},
                              files={"audio": ("question.wav", wav, "audio/wav")}) as r:
            r.raise_for_status()
            first = True
            for chunk in r.iter_bytes():
                buf += chunk
                while len(buf) >= 4:                       # [u32 length][block], as Sparky reads it
                    (n,) = struct.unpack(">I", buf[:4])
                    if len(buf) < 4 + n:
                        break
                    block, buf = buf[4:4 + n], buf[4 + n:]
                    if first:
                        heard, first = json.loads(block).get("transcript", ""), False
                    elif block[:4] == b"RIFF":
                        clips.append(block)
                    else:
                        answer = json.loads(block).get("answer_text", answer)
        if self.save_dir and clips:
            self._save(clips)
        return heard, answer, clips

    def _save(self, clips):
        """Join the reply's sentence clips into one WAV per turn, to listen to afterwards."""
        import io
        frames, params = b"", None
        for c in clips:
            with wave.open(io.BytesIO(c)) as w:
                params = params or w.getparams()
                frames += w.readframes(w.getnframes())
        with wave.open(str(self.save_dir / f"turn_{self.turn:02d}.wav"), "wb") as out:
            out.setparams(params)
            out.writeframes(frames)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lesson", default="Lemon Battery Power", help="lesson title, as on the Lessons page")
    ap.add_argument("--experiment", metavar="TITLE", help="do this experiment instead of a lesson")
    ap.add_argument("--go-back", action="store_true",
                    help="experiments: choose it, say 'go back', then choose it again before starting")
    ap.add_argument("--answers", choices=("right", "wrong", "mixed"), default="right",
                    help="quiz answers: from the answer key, deliberately wrong, or alternating")
    ap.add_argument("--ask-mid", metavar="QUESTION", help="a question to ask during the steps")
    ap.add_argument("--text", action="store_true", help="type the lines instead of speaking them")
    ap.add_argument("--save-audio", metavar="DIR", help="save each spoken reply as a WAV file")
    ap.add_argument("--base-url", default="http://127.0.0.1:8001")
    args = ap.parse_args()

    # Start Sparky binds to the hotspot address when the hotspot is on, else to 127.0.0.1
    for url in dict.fromkeys([args.base_url, "http://127.0.0.1:8001", "http://192.168.137.1:8001"]):
        try:
            httpx.get(url + "/health", timeout=3)
            args.base_url = url
            break
        except httpx.HTTPError:
            continue
    else:
        sys.exit("The Sparky server is not running: start it first (Start Sparky, or python simple_api.py).")

    kind = "experiment" if args.experiment else "lesson"
    _, title, topic, content = lesson_by_title(args.experiment or args.lesson, kind)
    quiz = content.get("quiz") or []
    learner = Learner(args.base_url, args.text, args.save_audio)
    print(f"{kind.title()}: {title} | {len(content.get('steps', []))} steps, {len(quiz)} quiz questions | "
          f"answers: {args.answers} | {'text' if args.text else 'voice'} | session {learner.session}\n")

    misheard = 0

    def turn(line):
        nonlocal misheard
        heard, answer, clips = learner.say(line)
        p = progress(learner.session)
        where = f"{p['stage']}, step {p['step_index'] + 1}, quiz {p['quiz_index'] + 1}, score {p['score']}" if p else "no lesson"
        print(f"[{learner.turn:02d}] you said : {line}")
        if not args.text:
            ok = heard.lower().strip(" .!?") == line.lower().strip(" .!?")
            misheard += not ok
            print(f"     heard    : {heard}{'' if ok else '   <-- different'}")
        print(f"     Sparky   : {answer}" + (f"  ({len(clips)} sentences)" if clips else ""))
        print(f"     lesson   : {where}\n", flush=True)
        return p

    if kind == "experiment":
        turn("Hey Sparky, is there an experiment we can do?")
        turn(f"I would like to do one in {topic}")
        p = turn(f"The {title} one please")
        if args.go_back and p and p["stage"] == "ready":
            turn("No, can we go back?")
            p = turn(f"{title}")
        if not p or p["stage"] not in ("ready", "steps"):
            sys.exit("The experiment did not start; see Sparky's last answer above.")
        turn("Okay, we can start the experiment")
    else:
        turn("Sparky, can we do a lesson?")
        p = turn(f"Let's do the lesson {title}")
        if not p or p["stage"] not in ("ready", "steps"):
            sys.exit("The lesson did not start; see Sparky's last answer above.")
        turn("Yes, I'm ready")

    asked = False
    for _ in range(len(content.get("steps", [])) + 3):
        p = progress(learner.session)
        if p["stage"] != "steps":
            break
        if args.ask_mid and not asked and p["step_index"] >= len(content.get("steps", [])) // 2:
            turn(args.ask_mid)
            asked = True
        turn("Next")

    for i, q in enumerate(quiz):
        p = progress(learner.session)
        if p["stage"] != "quiz":
            break
        right = args.answers == "right" or (args.answers == "mixed" and i % 2 == 0)
        turn(q["answer"] if right else WRONG_ANSWER)

    p = progress(learner.session)
    if kind == "experiment" and not p["finished_at"]:
        p = turn("Done")
        turn("Why is the sky blue?")       # after the experiment Sparky is back to normal
    print("=" * 70)
    print(f"Finished: {p['outcome'] or p['stage']} | score {p['score']} of {p['quiz_total']} | "
          f"{learner.turn} turns" + ("" if args.text else f" | misheard {misheard} of {learner.turn}"))
    print("See every turn on the dashboard: Lessons page > results, or the Interaction Log.")


if __name__ == "__main__":
    main()
