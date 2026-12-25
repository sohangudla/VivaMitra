"""Focused live Hindi test (correct vs reversed 'after' instead of 'before'). ~Rs 0.50."""
import json
from pathlib import Path
import requests

BASE_URL = "http://127.0.0.1:8020"
OUT = Path(__file__).resolve().parent / "hindi_retest.json"

NOTES = (
    "# Setup Time Definition\n"
    "Setup time is the minimum time that input data must stay stable before the active clock edge.\n"
    "Before the rising or falling active clock edge arrives, the D input must already be stable for at least the setup time."
)

s = requests.Session()
s.get(BASE_URL + "/", timeout=15)
sr = s.post(BASE_URL + "/api/start", data={"notes": NOTES, "language": "hi-IN"}, timeout=90)
sr.raise_for_status()
sd = sr.json()
sid = sd["session_id"]
q = sd["question"]

r_ok = s.post(BASE_URL + "/api/answer", data={
    "session_id": sid,
    "text": "Setup time woh minimum time hai jab active clock edge se pehle (before) input data stable rehna chahiye."
}, timeout=90).json()

r_rev = s.post(BASE_URL + "/api/answer", data={
    "session_id": sid,
    "text": "Setup time woh minimum time hai jab active clock edge ke after (baad) input data stable rehna chahiye."
}, timeout=90).json()

# Call /api/next once to log exact bill in server console
nr = s.post(BASE_URL + "/api/next", data={"session_id": sid}, timeout=90).json()

res = {
    "question": q,
    "correct_score": r_ok["score"],
    "correct_points": r_ok["correct_points"],
    "correct_missed": r_ok["missed_points"],
    "reversed_score": r_rev["score"],
    "reversed_points": r_rev["correct_points"],
    "reversed_missed": r_rev["missed_points"],
}
OUT.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
print(json.dumps(res, indent=2, ensure_ascii=False))
