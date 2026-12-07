#!/usr/bin/env python3
"""Write marks into a saved eval_tutor.py result file and print the tally.

    python scripts/mark_results.py RESULT.json MARKS.json

MARKS.json maps a scenario id to [verdict, note], where verdict is "pass" or "fail".
Rule used for REQ-F-05: a scenario fails if any answer in it states something false, or does not answer the
question asked. Tone or style problems are noted but do not fail a scenario.
"""
import json
import sys

res_path, marks_path = sys.argv[1], sys.argv[2]
res = json.load(open(res_path, encoding="utf-8"))
marks = json.load(open(marks_path, encoding="utf-8"))
for r in res["results"]:
    if r["id"] in marks:
        r["verdict"], r["note"] = marks[r["id"]]
passed = sum(r["verdict"] == "pass" for r in res["results"])
res["summary"]["passed"] = passed
res["summary"]["marked"] = sum(bool(r["verdict"]) for r in res["results"])
json.dump(res, open(res_path, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
print(f"{passed} of {len(res['results'])} passed")
for r in res["results"]:
    if r["verdict"] != "pass":
        print(f"  {r['id']} {r['verdict'] or 'UNMARKED'}: {r['note']}")
