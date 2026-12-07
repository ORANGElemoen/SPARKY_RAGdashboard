#!/usr/bin/env python3
"""
Make an experiment on the Experiments page from each uploaded "Sparky Experiment" sheet.

The sheet's own words are read section by section (core/services/experiment_sheets.py), so
nothing is invented. Two things the sheets don't state plainly are added here, both easy to
check and change on the Experiments page: the subject each experiment is grouped under, in
words a child can say, and "what you should see", written from each sheet's steps and its
"Why it works" section.

Running it again updates the experiments it made before (matched by their sheet) and leaves
any the teacher made alone. The server does not need to be running.

    python scripts/seed_experiments.py            # make or update them, switched on
    python scripts/seed_experiments.py --off      # make them switched off, for checking first
"""
import argparse
import asyncio
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.repositories.lesson_repository import LEVELS, LessonRepository  # noqa: E402
from core.services.experiment_sheets import parse_experiment_sheet  # noqa: E402

DB = ROOT / "data" / "rag_database.db"

# Subject (single words, so "I want a forces one" finds it) and what the learner should see
EXTRA = {
    "Beans in a Jar": ("Biology",
        "After 2 to 5 days a little root pushes out of each bean, then a green shoot grows upwards. "
        "When you lay the jar on its side, the root bends to grow downwards again."),
    "Paper Aeroplane": ("Forces",
        "With a paper clip on its nose the plane flies straighter and usually further. With the flaps "
        "bent up the nose lifts and the plane climbs; bent down, it dives."),
    "Lemon Battery": ("Electricity",
        "In a dark room the LED glows faintly. More lemons in the chain make it glow a little brighter."),
    "Bottle Water Filter": ("Chemistry",
        "The water that drips out is much clearer than the muddy water you poured in. It is still not "
        "safe to drink, because germs are too small for the filter to catch."),
    "Bottle Light": ("Energy",
        "The bottle of water lights up the whole box, much more than the empty bottle, which only makes "
        "one small bright spot."),
    "Floating Needle Compass": ("Forces",
        "The needle turns and settles in a north-south line, and if you push it, it swings back to the "
        "same line."),
    "Shadow Clock": ("Astronomy",
        "The shadow gets shorter until about midday and then longer again. It points west in the morning, "
        "east in the afternoon, and at its shortest it points south."),
    "Red Cabbage Colour Test": ("Chemistry",
        "The purple juice turns pink or red with acids like vinegar and lemon juice, stays purple with "
        "plain water, and turns blue or green with bicarbonate of soda or soapy water."),
    "Wet Cloth Cooler": ("Energy",
        "The bottle in the wet cloth feels cooler than the one in the dry cloth, and it cools faster "
        "when there is a breeze."),
    "Bottle Rain Gauge": ("Weather",
        "After it rains, the water rises above the 0 line. The number it reaches is how many millimetres "
        "of rain fell."),
    "Balloon Rocket on a String": ("Forces",
        "When you let go, the balloon zooms along the string as the air rushes out of the back. More air "
        "makes it go further."),
    "Floating Egg": ("Forces",
        "The egg sinks in plain water and floats once you have stirred in enough salt. In the challenge "
        "it floats in the middle, between the salty water and the plain water on top."),
    "Box Solar Oven": ("Energy",
        "After 30 to 60 minutes in the sun the inside of the box is hot, about 65 to 90 degrees on a hot "
        "day, and the food inside warms up or starts to melt."),
}


def sheets():
    con = sqlite3.connect(DB)
    docs = con.execute("SELECT id, COALESCE(original_filename, filename) FROM documents ORDER BY id").fetchall()
    for doc_id, name in docs:
        if not re.match(r"(?i)sparky experiment \d+", name or ""):
            continue
        text = "\n".join(r[0] or "" for r in con.execute(
            "SELECT text_content FROM chunks WHERE document_id = ? ORDER BY chunk_index", (doc_id,)))
        yield doc_id, name, text


async def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--off", action="store_true", help="make them switched off (not offered to learners)")
    args = ap.parse_args()

    repo = LessonRepository(str(DB))
    existing = {x["source_document_id"]: x for x in await repo.list_lessons(kind="experiment")
                if x.get("source_document_id")}
    made = 0
    for doc_id, name, text in sheets():
        experiment = parse_experiment_sheet(text, name)
        if not experiment:
            print(f"skipped (not in the experiment layout): {name}")
            continue
        topic, expect = EXTRA.get(experiment["title"], (experiment["topic"], experiment["content"]["expect"]))
        experiment["topic"] = topic
        experiment["content"]["expect"] = expect
        experiment["content"].pop("troubleshooting", None)   # Sparky answers "it's not working" from the sheet
        old = existing.get(doc_id)
        experiment.update({"id": old["id"] if old else None, "levels": list(LEVELS),
                           "available": not args.off, "source_document_id": doc_id})
        await repo.save_lesson(experiment)
        made += 1
        print(f"{'updated' if old else 'added  '} {experiment['title']} ({topic}): "
              f"{len(experiment['content']['steps'])} steps")
    print(f"\n{made} experiments {'switched off' if args.off else 'on offer'}. "
          "Check them on the dashboard: Experiments.")


if __name__ == "__main__":
    asyncio.run(main())
