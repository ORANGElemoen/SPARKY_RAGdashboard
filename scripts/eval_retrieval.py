#!/usr/bin/env python3
"""
M-09: does retrieval find the right fact sheet, and does it leave unrelated questions alone?

  found     - each fact sheet's own "things to ask" questions (docs/fact-sheets): the matching sheet
              should be ranked first. 28 questions, 2 per sheet.
  unrelated - 10 questions no sheet covers: retrieval should return no sheet (general knowledge).

Run against a server started with the cut-off under test, e.g.
    set RAG_SIMILARITY_THRESHOLD=0.35 && python simple_api.py
    python scripts/eval_retrieval.py --label 0.35
"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from make_fact_sheets import SHEETS  # noqa: E402

UNRELATED = [
    "Why is the sky blue?", "How do fish breathe underwater?", "What is gravity?",
    "Tell me a fun fact about elephants.", "What is three times seven?", "Why do cats purr?",
    "How do volcanoes erupt?", "What are clouds made of?", "Why do leaves fall in autumn?",
    "How do aeroplanes fly?",
]


def ask(c, q):
    tok = c.get("/api/v1/csrf-token").json()["csrf_token"]
    d = c.post("/api/v1/query", json={"query": q}, headers={"X-CSRF-Token": tok}).json()
    src = d.get("sources", [])
    top = (src[0].get("document_name") or src[0].get("filename") or "") if src else ""
    return top, (round(src[0].get("similarity", 0), 3) if src else None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True, help="the cut-off the server was started with")
    ap.add_argument("--base-url", default="http://127.0.0.1:8001")
    a = ap.parse_args()
    c = httpx.Client(base_url=a.base_url, timeout=120)
    rows = []
    for i, s in enumerate(SHEETS, 1):
        for q in s["ask"]:
            top, sim = ask(c, q)
            verdict = "right" if f"Facts {i:02d}" in top else ("wrong sheet" if top else "missed")
            rows.append(dict(kind="found", sheet=i, question=q, top=top, similarity=sim, verdict=verdict))
            print(f"{verdict:11} sheet {i:02d} {q!r:52} {top[12:55]} {sim or ''}")
    for q in UNRELATED:
        top, sim = ask(c, q)
        verdict = "left alone" if not top else "pulled a sheet"
        rows.append(dict(kind="unrelated", question=q, top=top, similarity=sim, verdict=verdict))
        print(f"{verdict:14} {q!r:45} {top[12:55]} {sim or ''}")
    found = [r for r in rows if r["kind"] == "found"]
    unrel = [r for r in rows if r["kind"] == "unrelated"]
    summary = dict(cutoff=a.label,
                   right=sum(r["verdict"] == "right" for r in found), wrong_sheet=sum(r["verdict"] == "wrong sheet" for r in found),
                   missed=sum(r["verdict"] == "missed" for r in found), of=len(found),
                   unrelated_left_alone=sum(r["verdict"] == "left alone" for r in unrel), unrelated_of=len(unrel))
    print(json.dumps(summary))
    out = ROOT / "data" / "test_results" / f"retrieval_cutoff_{a.label}_{datetime.now():%Y%m%d_%H%M}.json"
    out.write_text(json.dumps(dict(summary=summary, results=rows), indent=1), encoding="utf-8")
    print("saved", out)


if __name__ == "__main__":
    main()
