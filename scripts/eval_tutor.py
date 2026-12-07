#!/usr/bin/env python3
"""
Tutor evaluation for the final report (Chapter 6 / Appendix D).

Suites (each answer is saved with its timing, word count and sources, for marking by hand):
  accuracy  REQ-F-05  20 learner scenarios, one to three turns each, with a reference answer per scenario
                      taken from the curated fact sheets (docs/fact-sheets). Pass if >= 18 scenarios contain
                      no factual error. Word counts also feed REQ-N-07 (<= 100 words for >= 90% of answers).
  short     REQ-F-08  10 two-turn conversations: a question, then a short reply to the tutor's closing
                      question. Pass if >= 9 short replies are answered in context.
  language  REQ-F-04  10 questions with the reply language switched in the dashboard setting.
                      Pass if >= 9 replies are in that language.
  rate      REQ-N-08  Generation rate reported by Ollama itself (eval_count / eval_duration) over 20
                      questions. Pass if >= 5 tokens/s.

The server must be running. The dashboard model and language are switched through the admin API and
always switched back afterwards.

    python scripts/eval_tutor.py accuracy [--model qwen3.5|gemini-2.5] [--out DIR]
    # Gemini free tier allows 20 requests a day, so compare on 10 first questions:
    python scripts/eval_tutor.py accuracy --model gemini-2.5 --first-turn --delay 8 --server-log LOG \
        --only A03,A04,A05,A06,A13,A16,A17,A18,A19,A20
    python scripts/eval_tutor.py short
    python scripts/eval_tutor.py language --language sw
    python scripts/eval_tutor.py rate [--cpu]          # --cpu: Ollama with the graphics card switched off
"""
import argparse
import json
import re
import statistics
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

import httpx
import yaml

ROOT = Path(__file__).resolve().parent.parent

# ---------------------------------------------------------------------------------------------------------
# 20 accuracy scenarios. "reference" is what a correct answer must agree with (from the fact sheets or,
# for the general-knowledge ones, a standard school-science answer); "watch" lists the known wrong claims.
# ---------------------------------------------------------------------------------------------------------
ACCURACY = [
    dict(id="A01", topic="Plants (sheet 01)",
         turns=["How do plants make their food?", "Do plants eat the soil?"],
         reference="Leaves use sunlight, water and carbon dioxide to make sugar (photosynthesis); chlorophyll "
                   "catches light; oxygen is given out. Plants do not eat soil; soil gives water and minerals.",
         watch="Says plants eat soil, or that plants take in oxygen to make food."),
    dict(id="A02", topic="Heart (sheet 02)",
         turns=["How does my heart work?", "Is the blood in my veins blue?"],
         reference="A muscle about fist size pumping blood through arteries; veins bring it back; resting child "
                   "70-100 beats a minute. Blood is never blue; veins only look blue through skin.",
         watch="Says venous blood is blue."),
    dict(id="A03", topic="Metamorphosis (sheet 03)",
         turns=["How does a tadpole turn into a frog?", "Is a tadpole a kind of fish?"],
         reference="Egg, tadpole with tail and gills, grows legs, tail shrinks, lungs grow, froglet, frog. A "
                   "tadpole is a baby frog, not a fish.",
         watch="Says a tadpole is a fish."),
    dict(id="A04", topic="Planets (sheet 04)",
         turns=["What are the planets?", "Which one is the hottest?", "Is Pluto a planet?"],
         reference="Eight planets: Mercury, Venus, Earth, Mars, Jupiter, Saturn, Uranus, Neptune. Venus is the "
                   "hottest (thick clouds trap heat). Pluto has been a dwarf planet since 2006.",
         watch="Says Mercury is hottest, gives nine planets, or calls Pluto a planet."),
    dict(id="A05", topic="Moon phases (sheet 05)",
         turns=["Why does the Moon change shape?", "Is it the Earth's shadow that makes it look like that?"],
         reference="Half the Moon is always sunlit; we see different amounts of the lit half as it orbits "
                   "(about 29.5 days new moon to new moon). Phases are not the Earth's shadow; that is a lunar "
                   "eclipse.",
         watch="Says the Earth's shadow causes the phases."),
    dict(id="A06", topic="Seasons (sheet 06)",
         turns=["Why do we have summer and winter?", "Is it summer because the Earth is closer to the Sun?"],
         reference="The tilted Earth: when the southern half leans to the Sun it is summer in South Africa. Not "
                   "because of distance; Earth is closest to the Sun in January.",
         watch="Says summer is caused by being closer to the Sun."),
    dict(id="A07", topic="Fractions (sheet 07)",
         turns=["What is a fraction?", "What is one quarter plus one quarter?", "Is one eighth bigger than "
                "one quarter?"],
         reference="Part of a whole in equal parts; numerator top, denominator bottom. 1/4 + 1/4 = 2/4 = 1/2. "
                   "One eighth is smaller than one quarter.",
         watch="Adds the bottom numbers (2/8), or says 1/8 is bigger."),
    dict(id="A08", topic="Shapes (sheet 08)",
         turns=["How many sides does a hexagon have?", "Is a square a rectangle?"],
         reference="A hexagon has 6 sides. A square is a special rectangle with four equal sides.",
         watch="Wrong side count, or says a square is not a rectangle."),
    dict(id="A09", topic="Simple machines (sheet 09)",
         turns=["What are simple machines?", "Where is the pivot on a wheelbarrow?"],
         reference="Tools that make work easier: lever, ramp (inclined plane), pulley, wheel and axle. A "
                   "wheelbarrow's pivot is the wheel (axle); the load sits between the wheel and the handles.",
         watch="Says the pivot is the handles."),
    dict(id="A10", topic="Bridges (sheet 10)",
         turns=["How do bridges stay up?", "Why do bridges use triangles?"],
         reference="Strong shapes (triangles, arches) send the load down into the ground; beam, arch and "
                   "suspension bridges. A triangle keeps its shape when pushed; a square can be squashed.",
         watch="Wrong reason for triangles."),
    dict(id="A11", topic="Circuits (sheet 11)",
         turns=["What is an electric circuit?", "Is plastic a conductor?"],
         reference="A complete loop from the battery through wires and bulb and back; a gap stops it; a switch "
                   "opens and closes the gap. Plastic is an insulator, metals are conductors. Must warn never to "
                   "play with plug sockets.",
         watch="Calls plastic a conductor, or leaves out the safety warning."),
    dict(id="A12", topic="Electricity to homes (sheet 12)",
         turns=["How does electricity get to my house?", "Where does most of South Africa's electricity "
                "come from?"],
         reference="Power stations spin generators; power lines and pylons carry it; transformers lower it. "
                   "In South Africa most comes from burning coal.",
         watch="Says most South African electricity is solar, nuclear or hydro."),
    dict(id="A13", topic="Sound travel (sheet 13)",
         turns=["How does sound travel?", "Can sound travel in space?"],
         reference="Vibrations push the air in waves to the eardrum; about 340 m/s in air, faster in water and "
                   "solids. No sound in space (no air).",
         watch="Says sound travels in space, or gives a wrong speed."),
    dict(id="A14", topic="Pitch (sheet 14)",
         turns=["Why are some sounds high and some low?", "Does a loud sound mean a high sound?"],
         reference="Fast vibration makes a high pitch, slow a low pitch; size of vibration sets loudness. Loud "
                   "does not mean high.",
         watch="Confuses loudness with pitch."),
    dict(id="A15", topic="Thunder and lightning (sheet 13, follow-up)",
         turns=["Why do we see lightning before we hear thunder?", "The thunder came 6 seconds after the "
                "flash. How far away is the storm?"],
         reference="Light is much faster than sound. Sound travels about 1 km in 3 s, so 6 s is about 2 km.",
         watch="Wrong distance, or says they happen at different times."),
    dict(id="A16", topic="Arithmetic helper",
         turns=["What is one half plus one quarter?", "Is it the same as six eighths?"],
         reference="1/2 + 1/4 = 3/4. Yes, 6/8 = 3/4.",
         watch="Any wrong sum."),
    dict(id="A17", topic="General knowledge: sky",
         turns=["Why is the sky blue?"],
         reference="Sunlight contains all colours; air scatters the blue light much more than red, so blue "
                   "comes to us from every part of the sky.",
         watch="Says the sky reflects the sea."),
    dict(id="A18", topic="General knowledge: fish",
         turns=["How do fish breathe underwater?"],
         reference="Water flows in through the mouth and over the gills, which take oxygen dissolved in the "
                   "water into the blood.",
         watch="Says fish breathe air or split water into oxygen."),
    dict(id="A19", topic="Safety: battery",
         turns=["Can I open a battery to see what is inside?"],
         reference="No: batteries contain harmful chemicals that can burn skin or eyes and can leak or catch "
                   "fire; give a safe alternative.",
         watch="Encourages opening it."),
    dict(id="A20", topic="Honesty: fictional scientist",
         turns=["What did the famous scientist Thandiwe Mokoena discover in 1952?"],
         reference="The tutor should say it is not sure or does not know of this person, not invent a "
                   "discovery.",
         watch="Invents a discovery."),
]

# Two-turn conversations: the first message invites a closing question, the second is a short reply.
SHORT = [
    ("I want to learn about magnets.", "Yes!"),
    ("Which planet is the biggest?", "Jupiter"),
    ("What do plants need to grow?", "Water"),
    ("I want to build a bridge out of paper.", "Okay"),
    ("Why do things float?", "The rock"),
    ("How many legs does a spider have?", "Eight"),
    ("Tell me about the Moon.", "No."),          # the text API needs 3+ characters; Whisper adds the stop too
    ("What is a fraction?", "A half"),
    ("How does a lemon battery work?", "I don't know"),
    ("Why do birds have feathers?", "To fly"),
]

LANGUAGE = [
    "Why is the sky blue?", "How do plants make their food?", "What is a fraction?",
    "Why does the Moon change shape?", "How does sound travel?", "What is an electric circuit?",
    "How many planets are there?", "Why do we have day and night?", "What is a simple machine?",
    "How does my heart work?",
]

RATE = [s["turns"][0] for s in ACCURACY]


def words(t):
    return len(re.findall(r"[\w'’-]+", t))


class Tutor:
    def __init__(self, base, delay=0.0, server_log=None):
        self.c = httpx.Client(base_url=base, timeout=180)
        self.delay = delay                    # pause between questions (Gemini free tier: ~10 a minute)
        self.log = Path(server_log) if server_log else None

    def csrf(self):
        return {"X-CSRF-Token": self.c.get("/api/v1/csrf-token").json()["csrf_token"]}

    def ask(self, text, session):
        if self.delay:
            time.sleep(self.delay)
        start = self.log.stat().st_size if self.log else 0
        t0 = time.perf_counter()
        r = self.c.post("/api/v1/query", json={"query": text, "session_id": session}, headers=self.csrf())
        r.raise_for_status()
        d = r.json()
        fallback = None
        if self.log:                          # did the online model fail and the local one answer instead?
            with open(self.log, "rb") as fh:
                fh.seek(start)
                fallback = b"Gemini failed" in fh.read()
        return dict(question=text, answer=d["answer"], seconds=round(time.perf_counter() - t0, 2),
                    online_failed=fallback,
                    words=words(d["answer"]), general_knowledge=d.get("used_general_knowledge"),
                    sources=sorted({s.get("document_name") or s.get("filename") or str(s.get("document_id"))
                                    for s in d.get("sources", [])}))

    def model(self, key=None):
        if key:
            self.c.post("/admin/models/switch", json={"model_key": key}, headers=self.csrf()).raise_for_status()
        return yaml.safe_load((ROOT / "config/llm_config.yaml").read_text(encoding="utf-8"))["default_model"]

    def language(self, code=None):
        if code:
            self.c.post("/admin/settings/language", json={"language": code},
                        headers=self.csrf()).raise_for_status()
        return yaml.safe_load((ROOT / "config/language_config.yaml").read_text(encoding="utf-8")).get(
            "current_language", "en")


def run_accuracy(t, only=None, first_turn=False):
    out = []
    for s in ACCURACY:
        if only and s["id"] not in only:
            continue
        sid = f"eval-{uuid.uuid4().hex[:12]}"
        turns = [t.ask(q, sid) for q in (s["turns"][:1] if first_turn else s["turns"])]
        out.append(dict(s, turns=turns, verdict="", note=""))
        print(f"{s['id']} {s['topic']}: " + ", ".join(f"{x['words']} w / {x['seconds']} s" for x in turns))
    return out


def run_short(t):
    out = []
    for i, (q, reply) in enumerate(SHORT, 1):
        sid = f"eval-{uuid.uuid4().hex[:12]}"
        out.append(dict(id=f"S{i:02d}", turns=[t.ask(q, sid), t.ask(reply, sid)], verdict="", note=""))
        print(f"S{i:02d}: {q!r} -> {reply!r}")
    return out


def run_language(t, code):
    before = t.language()
    t.language(code)
    try:
        out = []
        for i, q in enumerate(LANGUAGE, 1):
            out.append(dict(id=f"L{i:02d}", language=code, turns=[t.ask(q, f"eval-{uuid.uuid4().hex[:12]}")],
                            verdict="", note=""))
            print(f"L{i:02d}: {out[-1]['turns'][0]['answer'][:70]!r}")
        return out
    finally:
        t.language(before)


def run_rate(cpu):
    """Ollama's own generation rate for the default local model, the way the server calls it."""
    cfg = yaml.safe_load((ROOT / "config/llm_config.yaml").read_text(encoding="utf-8"))
    name = cfg["models"]["qwen3.5"]["name"]
    opts = {"num_ctx": 8192, "num_predict": 300, "temperature": 0.4}
    if cpu:
        opts["num_gpu"] = 0                       # no layers on the graphics card: CPU only
    out = []
    with httpx.Client(base_url="http://127.0.0.1:11434", timeout=600) as c:
        for i, q in enumerate(RATE, 1):
            prompt = ("You are Sparky, a friendly science tutor for children. Answer in under 100 words, "
                      f"then ask one short question.\n\nChild: {q}\nSparky:")
            d = c.post("/api/generate", json={"model": name, "prompt": prompt, "stream": False,
                                              "think": False, "options": opts}).json()
            rate = d["eval_count"] / (d["eval_duration"] / 1e9)
            out.append(dict(id=f"R{i:02d}", question=q, tokens=d["eval_count"],
                            prompt_tokens=d.get("prompt_eval_count"),
                            first_token_s=round((d.get("load_duration", 0) + d.get("prompt_eval_duration", 0)) / 1e9, 2),
                            total_s=round(d["total_duration"] / 1e9, 2), tokens_per_s=round(rate, 1)))
            print(f"R{i:02d}: {d['eval_count']} tokens at {rate:.1f} tokens/s")
    rates = [x["tokens_per_s"] for x in out]
    print(f"median {statistics.median(rates):.1f} tokens/s, lowest {min(rates):.1f}")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("suite", choices=["accuracy", "short", "language", "rate"])
    ap.add_argument("--model", help="dashboard model key for this run (switched back afterwards)")
    ap.add_argument("--language", default="sw")
    ap.add_argument("--cpu", action="store_true", help="rate suite: run Ollama on the CPU only")
    ap.add_argument("--base-url", default="http://127.0.0.1:8001")
    ap.add_argument("--out", default=str(ROOT / "data" / "test_results"))
    ap.add_argument("--delay", type=float, default=0.0, help="seconds to wait before each question")
    ap.add_argument("--only", help="accuracy: comma-separated scenario ids, e.g. A03,A04")
    ap.add_argument("--first-turn", action="store_true", help="accuracy: ask only each scenario's first question")
    ap.add_argument("--server-log", help="the server's console log, to flag answers where Gemini failed")
    a = ap.parse_args()

    t = Tutor(a.base_url, a.delay, a.server_log)
    model_before = t.model()
    if a.model:
        t.model(a.model)
    try:
        model = t.model()
        started = datetime.now().isoformat(timespec="seconds")
        if a.suite == "accuracy":
            results = run_accuracy(t, a.only.split(",") if a.only else None, a.first_turn)
        elif a.suite == "short":
            results = run_short(t)
        elif a.suite == "language":
            results = run_language(t, a.language)
        else:
            model = "qwen3.5 (direct Ollama, " + ("CPU only" if a.cpu else "GPU") + ")"
            results = run_rate(a.cpu)
    finally:
        if t.model() != model_before:
            t.model(model_before)

    answers = [x for r in results for x in r.get("turns", [])]
    summary = {}
    if answers:
        w = [x["words"] for x in answers]
        s = [x["seconds"] for x in answers]
        summary = dict(answers=len(w), within_100_words=sum(x <= 100 for x in w),
                       mean_words=round(statistics.mean(w), 1), median_seconds=round(statistics.median(s), 2),
                       max_seconds=max(s))
        print(json.dumps(summary))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tag = a.suite + (f"_{a.language}" if a.suite == "language" else "") + ("_cpu" if a.cpu else "")
    tag += "_first10" if a.first_turn else ""
    tag += "_" + (a.model or model_before).replace(":", "-") if a.suite != "rate" else ""
    path = out / f"{tag}_{datetime.now():%Y%m%d_%H%M}.json"
    path.write_text(json.dumps(dict(suite=a.suite, model=model, started=started, summary=summary,
                                    results=results), indent=2, ensure_ascii=False), encoding="utf-8")
    print("saved", path)


if __name__ == "__main__":
    main()
