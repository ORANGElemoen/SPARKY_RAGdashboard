"""
Turns a "Sparky Experiment" sheet into an experiment, by reading its sections, without the AI.

The activity sheets (scripts/generate_experiment_sheets.py) all share one layout:

    SPARKY'S SCIENCE EXPERIMENTS
    <title>: <subtitle>
    <subject> (<topic>) . Ages 8+ . 45 minutes
    <one-line description>
    Safety first / Sparky always says: <compulsory safety line> / ...
    You need / <one item per line>
    Steps / 1. ... 2. ...
    If it doesn't work, try these in order / 1. ...
    Why it works / <paragraph>
    Did you know? ... / Ask Sparky: ...

Reading it directly keeps every word the teacher's sheet says, which an AI draft would not
guarantee. PDF text extraction sometimes splits words in headings ("Safety fir st"), so
headings are matched with their spaces removed.
"""

import re
from typing import Any, Dict, List, Optional

HEADINGS = {
    "safetyfirst": "safety",
    "youneed": "materials",
    "steps": "steps",
    "ifitdoesntwork,trytheseinorder": "troubleshooting",
    "ifitdoesn'twork,trytheseinorder": "troubleshooting",
    "whyitworks": "why",
}
INLINE = ("didyouknow?", "asksparky:")


def _squash(line: str) -> str:
    return re.sub(r"\s+", "", line).lower().replace("’", "'")


def _numbered(lines: List[str]) -> List[str]:
    """'1. Roll...' items, joining the lines a long item wrapped onto."""
    items: List[str] = []
    for line in lines:
        match = re.match(r"^\s*\d+\.\s*(.*)", line)
        if match:
            items.append(match.group(1).strip())
        elif items:
            items[-1] += " " + line.strip()
    return [re.sub(r"\s+", " ", i) for i in items if i]


def _sentences(text: str) -> List[str]:
    return [x.strip() for x in re.split(r"(?<=[.!?])\s+", text) if x.strip()]


def _spoken(text: str) -> str:
    """Symbols a voice would read badly: (+) and (-) for LED legs, 'c' for cents."""
    text = re.sub(r"\b([B-HJ-Z]) ([a-z]{2,})", r"\1\2", text)   # PDF split capitals: "K eep" -> "Keep"
    text = text.replace("(+)", "(the plus side)").replace("(-)", "(the minus side)")
    text = re.sub(r"\b(\d+)c\b", r"\1 cent", text)
    return re.sub(r"\s+", " ", text).strip()


def parse_experiment_sheet(text: str, file_name: str = "") -> Optional[Dict[str, Any]]:
    """An experiment (title, topic, content) from a sheet's text, or None if it isn't one."""
    lines = [l.rstrip() for l in (text or "").splitlines() if l.strip()]
    sections: Dict[str, List[str]] = {}
    current = "header"
    for line in lines:
        key = _squash(line)
        if key in HEADINGS:
            current = HEADINGS[key]
            continue
        if any(key.startswith(p) for p in INLINE):
            current = "extra"
        sections.setdefault(current, []).append(line.strip())
    steps = _numbered(sections.get("steps", []))
    if not steps or "materials" not in sections:
        return None

    header = sections.get("header", [])
    # Title from the file name ("Sparky Experiment 03 - Lemon Battery.pdf"), which has no PDF spacing glitches
    title = re.sub(r"(?i)^sparky experiment \d+\s*-\s*", "", file_name.rsplit(".", 1)[0])
    title = re.sub(r"(?i)\s*-\s*copy$", "", title).strip()
    if not title and len(header) > 1:
        title = header[1].split(":")[0]
    # Topic: "Physical Science (electricity) . Ages 8+" -> "Electricity"
    topic = ""
    for line in header:
        match = re.search(r"\(([^)]+)\)", line)
        if match and "age" in line.lower():
            topic = match.group(1).split(",")[0].strip().title()
            break
        if "age" in line.lower():
            topic = re.split(r"[^\w\s]", line)[0].strip().title()
            break
    describe = next((l for l in header[2:] if "age" not in l.lower()), "")

    safety_lines = sections.get("safety", [])
    must_say = next((l.split(":", 1)[1].strip() for l in safety_lines if "always says" in l.lower()), "")
    others = [l for l in safety_lines if "always says" not in l.lower()]
    safety = " ".join(x for x in [must_say, *others] if x)

    why = " ".join(sections.get("why", []))
    steps = [_spoken(s) for s in steps]
    # What the learner should see: the step that tells them to look, else the description
    looks = [s for s in steps if re.search(r"(?i)\b(look|watch|see|notice|check)\b.*[:!]", s)]
    expect = ""
    if looks:
        tail = re.split(r"[:]\s*", looks[-1], maxsplit=1)
        expect = f"You should see this: {tail[-1].rstrip('.!')}!" if len(tail) > 1 else ""
    return {
        "title": title[:80],
        "topic": topic[:40],
        "kind": "experiment",
        "content": {
            "hook": _spoken(describe),
            "materials": [_spoken(m) for m in sections["materials"]][:12],
            "steps": steps[:12],
            "expect": _spoken(expect),
            "safety": _spoken(safety)[:400],
            "recap": _spoken(" ".join(_sentences(why)[:3]))[:400],
            "troubleshooting": [_spoken(t) for t in _numbered(sections.get("troubleshooting", []))],
        },
    }
