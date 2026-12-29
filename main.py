"""The web server.

Run it with:  python -m uvicorn main:app
Then open:    http://localhost:8000
"""
import base64
import json
import uuid
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import examiner
import limits
import notes_file
import sarvam_client
from sarvam_client import SarvamError

STATIC = Path(__file__).parent / "static"
SAMPLE = Path(__file__).parent / "sample" / "viva.json"  # made by make_sample.py
QUESTIONS = 6
PRACTICE_QUESTIONS = 2  # for each weak topic
MAX_NOTES = 60_000  # characters, about 20 full pages
MAX_AUDIO = 5_000_000  # bytes, far more than 28 seconds needs
MAX_TYPED = 1_000  # characters
MAX_SESSIONS = 100
MAX_TRIES = 6  # answers and practice attempts for one question, as each one costs money

DEMO_VIDEO = "https://cdn.jsdelivr.net/gh/sohangudla/VivaMitra@d029d6c/docs/demo.mp4"  # shown when a daily limit is reached
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)  # visitors do not need the API pages
app.mount("/static", StaticFiles(directory=STATIC))  # the style and scripts of the page

# One session is one viva (all lost when the server restarts):
#   notes, topics
#   language: what the student mixes with English, such as "te-IN"
#   current: the question on screen, and its mark once it is answered
#   history: the finished questions, with their topic, action and score
#   total: how many questions this viva has
#   asked_before: questions from an earlier round, so practice does not repeat them
#   finished: every question of a completed viva, kept for the report
#   bill: the estimated cost so far
sessions = {}


@app.exception_handler(SarvamError)
def show_sarvam_error(request, error):
    return JSONResponse({"detail": error.message}, status_code=error.status)


@app.exception_handler(limits.LimitReached)
def show_limit(request, error):
    return JSONResponse({"detail": str(error), "demo": DEMO_VIDEO}, status_code=429)


# ---- Helpers ----

def get_language(language: str = Form("te-IN")):
    if language not in sarvam_client.LANGUAGES:
        raise HTTPException(400, "Please choose one of the languages on the page.")
    return language


def get_visitor(request: Request):
    """Tell visitors apart with a random cookie, set when the page opens.

    People on the same college Wi-Fi share one internet address, so counting by
    address would block a whole class. Without a cookie, the address is used.
    """
    return request.cookies.get("visitor") or request.client.host


def speak_or_none(text, language):
    """Return speech for the page. If only the voice fails, the text still shows."""
    try:
        return base64.b64encode(sarvam_client.speak(text, language)).decode()
    except SarvamError as error:
        print("Could not speak:", error.message)
        return None


def get_session(session_id):
    session = sessions.get(session_id)
    if session is None:
        raise HTTPException(404, "This session has ended. Please start a new viva.")
    limits.pay_with(session["bill"])
    return session


def count_try(session):
    tries = session["current"].get("tries", 0)
    if tries >= MAX_TRIES:
        raise HTTPException(400, "You have used all your tries for this question. Please go to the next one.")
    session["current"]["tries"] = tries + 1


def heard_words(transcript):
    """Return False if the recording had no real answer in it.

    Saaras can turn silence into one lone letter, such as "ఆ." (seen on the live
    site), and that used to be marked 0. English letters and digits still count,
    because "Q" or "1" can be a real answer.
    """
    said = [character for character in transcript if character.isalnum()]
    return len(said) > 1 or (len(said) == 1 and said[0].isascii())


def read_answer(audio, text, session):
    """Return the student's words, from a recording or from the typing box."""
    if audio is None:
        text = text.strip()
        if not any(character.isalnum() for character in text):
            raise HTTPException(400, "Please record or type an answer first.")
        if len(text) > MAX_TYPED:
            raise HTTPException(400, "That answer is too long. Please make it shorter.")
        count_try(session)
        return text

    recording = audio.file.read(MAX_AUDIO + 1)
    if not recording:
        raise HTTPException(400, "The recording was empty. Please record again.")
    if len(recording) > MAX_AUDIO:
        raise HTTPException(400, "The recording is too long. Please keep it under 28 seconds.")
    count_try(session)
    # Browsers send "audio/webm;codecs=opus". Sarvam only needs the first part.
    content_type = (audio.content_type or "audio/webm").split(";")[0]
    transcript = sarvam_client.transcribe(
        recording, content_type, session["current"]["keyterms"], session["language"]
    )
    if not heard_words(transcript):
        raise HTTPException(400, "I could not hear an answer, so it was not marked. Please record again, a little louder.")
    return transcript


def ask_next(notes, topics, history, asked_before):
    """Choose and write the next question."""
    action, topic = examiner.plan_next(history, len(topics))
    question = examiner.make_question(
        notes,
        topics[topic]["lines"],
        action,
        missed=history[-1]["missed_points"] if action == "followup" else (),
        asked=asked_before + [turn["question"] for turn in history],
        used_lines=[turn.get("line") for turn in history],
    )
    return {**question, "topic": topic, "action": action, "mark": None}


def question_for_page(session):
    current = session["current"]
    return {
        "number": len(session["history"]) + 1,
        "total": session["total"],
        "topic": session["topics"][current["topic"]]["name"],
        "action": current["action"],
        "question": current["question"],
        # The sample viva comes with its first question already spoken.
        "audio": current.get("audio") or speak_or_none(current["question"], session["language"]),
    }


def open_session(notes, topics, language, total, asked_before, bill, first=None):
    """Start a viva and return what the page needs to show it.

    first is a ready-made first question. Without it, we ask the AI for one.
    """
    session = {
        "notes": notes,
        "topics": topics,
        "language": language,
        "current": first or ask_next(notes, topics, [], asked_before),
        "history": [],
        "total": total,
        "asked_before": asked_before,
        "finished": None,
        "bill": bill,
    }
    if len(sessions) >= MAX_SESSIONS:
        sessions.pop(next(iter(sessions)))  # forget the oldest session
    session_id = uuid.uuid4().hex
    sessions[session_id] = session
    return {
        "session_id": session_id,
        "notes": notes,
        "topics": [topic["name"] for topic in topics],
        **question_for_page(session),
    }


# ---- What the page can ask for ----

@app.get("/")
def home(request: Request):
    page = FileResponse(STATIC / "index.html")
    if "visitor" not in request.cookies:
        page.set_cookie(
            "visitor", uuid.uuid4().hex, max_age=30 * 24 * 3600,
            httponly=True, samesite="lax", secure=request.url.scheme == "https",
        )
    return page


@app.post("/api/start")
def start_viva(
    notes: str = Form(""), file: UploadFile | None = File(None),
    language: str = Depends(get_language), visitor: str = Depends(get_visitor),
):
    with limits.use("vivas", visitor):
        return open_viva(notes, file, language, visitor)


def open_viva(notes, file, language, visitor):
    bill = limits.new_bill()
    is_file = file is not None and bool(file.filename)
    if is_file:
        notes = notes_file.read_notes(file.filename, file.file.read(notes_file.MAX_FILE + 1), visitor)
    # Windows uses different line endings. Use plain ones everywhere.
    notes = notes.replace("\r\n", "\n").strip()
    if len(notes) < 40:
        if is_file:
            raise HTTPException(422, "I could not find enough text in that file. If it is a photo, try a clearer one. You can also paste your notes or try the sample notes.")
        raise HTTPException(400, "Please paste a few lines of notes or add a file. No notes with you? Tap Try with sample notes.")
    was_cut = is_file and len(notes) > MAX_NOTES
    if was_cut:
        notes = notes[:MAX_NOTES]
    if len(notes) > MAX_NOTES:
        raise HTTPException(400, "These notes are too long. Please paste a shorter part.")

    viva = open_session(notes, examiner.find_topics(notes), language, QUESTIONS, [], bill)
    return {**viva, "was_cut": was_cut}


@app.post("/api/sample")
def start_sample(language: str = Depends(get_language), visitor: str = Depends(get_visitor)):
    """Start a viva on the sample notes. This is all saved, so it costs nothing."""
    sample = json.loads(SAMPLE.read_text(encoding="utf-8"))
    with limits.use("vivas", visitor):  # later questions and marks do cost money
        return open_session(
            sample["notes"], sample["topics"], language, QUESTIONS, [], limits.new_bill(), sample["first"]
        )


@app.post("/api/practise-weak")
def practise_weak_topics(session_id: str = Form(...), visitor: str = Depends(get_visitor)):
    """Start a short new viva on only the weakest topics of a finished one."""
    old = get_session(session_id)
    if old["finished"] is None:
        raise HTTPException(400, "Please finish this viva first.")
    weakest = examiner.make_report(old["topics"], old["finished"])["weakest"]
    if not weakest:
        raise HTTPException(400, "You have no weak topics to practise.")
    topics = [old["topics"][number] for number in weakest]
    asked = old["asked_before"] + [turn["question"] for turn in old["finished"]]
    with limits.use("vivas", visitor):
        return open_session(
            old["notes"], topics, old["language"], PRACTICE_QUESTIONS * len(topics), asked, limits.new_bill()
        )


@app.post("/api/answer")
def answer_question(
    session_id: str = Form(...), audio: UploadFile | None = File(None), text: str = Form("")
):
    """Mark a spoken or typed answer. Answering again replaces the mark."""
    session = get_session(session_id)
    current = session["current"]
    transcript = read_answer(audio, text, session)
    mark = examiner.mark_answer(
        session["notes"], current["question"], current["needed_points"], transcript, session["language"]
    )
    current["mark"] = mark
    return {
        "transcript": transcript,
        **mark,
        "feedback_audio": speak_or_none(mark["spoken_feedback"], session["language"]),
        "last_question": len(session["history"]) + 1 >= session["total"],
    }


@app.post("/api/next")
def next_question(session_id: str = Form(...)):
    session = get_session(session_id)
    current = session["current"]
    if current["mark"] is None:
        raise HTTPException(400, "Please answer this question first.")
    turn = {
        "topic": current["topic"],
        "action": current["action"],
        "question": current["question"],
        "line": current.get("line"),
        "score": current["mark"]["score"],
        "missed_points": [
            point for kind in ("missed_points", "partly_points", "unsure_points") for point in current["mark"][kind]
        ],
    }
    history = session["history"] + [turn]
    limits.print_bill(session_id[:6], session["bill"])
    if len(history) >= session["total"]:
        session["finished"] = history
        return {"done": True, "report": examiner.make_report(session["topics"], history)}

    # Save only after the new question is ready, so a failure loses nothing.
    new_question = ask_next(session["notes"], session["topics"], history, session["asked_before"])
    session["history"], session["current"] = history, new_question
    return {"done": False, **question_for_page(session)}


@app.post("/api/translate-question")
def translate_question(session_id: str = Form(...)):
    """Say the question in the student's language. Only made when they ask for it."""
    session = get_session(session_id)
    current = session["current"]
    if "translated" not in current:
        text = sarvam_client.translate(current["question"], session["language"])
        current["translated"] = {"text": text, "audio": speak_or_none(text, session["language"])}
    return current["translated"]


@app.post("/api/say-english")
def say_english(session_id: str = Form(...)):
    """Speak the clear English answer. Only made when the student asks for it."""
    session = get_session(session_id)
    mark = session["current"]["mark"]
    text = " ".join(part for part in (mark["interview_answer"], mark["added_point"]) if part) if mark else ""
    if not text:
        raise HTTPException(400, "There is no English answer to say yet.")
    if "english_audio" not in mark:
        mark["english_audio"] = base64.b64encode(sarvam_client.speak(text, session["language"])).decode()
    return {"audio": mark["english_audio"]}


@app.post("/api/practice")
def practise(session_id: str = Form(...), audio: UploadFile = File(...)):
    """Check which points a practice attempt covers. It never changes the score."""
    session = get_session(session_id)
    current = session["current"]
    if current["mark"] is None:
        raise HTTPException(400, "Please answer the question first.")
    transcript = read_answer(audio, "", session)
    after = examiner.check_points(current["question"], current["needed_points"], transcript)
    words = {"right": "covered", "partly": "partly covered"}  # anything else is "missed"

    def before(point):
        if point in current["mark"]["correct_points"]:
            return "covered"
        return "partly covered" if point in current["mark"]["partly_points"] else "missed"

    return {
        "transcript": transcript,
        "points": [
            {
                "text": point,
                "before": before(point),
                "after": words.get(result, "missed"),
            }
            for point, result in zip(current["needed_points"], after)
        ],
    }
