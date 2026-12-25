"""Makes sample/viva.json, so that "Try with sample notes" starts without spending credits.

Run it once, and again only if sample/notes.md changes:  python make_sample.py
It calls Sarvam for the topics, the first question and its voice.
"""
import json
from pathlib import Path

import examiner
import main

FOLDER = Path(__file__).parent / "sample"

notes = (FOLDER / "notes.md").read_text(encoding="utf-8").strip()
topics = examiner.find_topics(notes)
first = main.ask_next(notes, topics, [], [])
first["audio"] = main.speak_or_none(first["question"], "en-IN")
if first["audio"] is None:
    raise SystemExit("The voice failed, so nothing was saved. Please run this again.")

viva = {"notes": notes, "topics": topics, "first": first}
main.SAMPLE.write_text(json.dumps(viva, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print("Topics:", ", ".join(topic["name"] for topic in topics))
print("First question:", first["question"])
print("Needed points:", first["needed_points"])
